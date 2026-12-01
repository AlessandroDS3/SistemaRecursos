"""Casos de uso de sanciones; coordina dominio y repositorios en una transacción."""

from datetime import datetime
from typing import Mapping

from dominio.compartido.validacion import (
    Conflicto,
    NoEncontrado,
    validar_version_vigente,
    validar_entero,
    validar_texto,
    calcular_version_de_registro,
)
from dominio.gestion_control.contratos_control import IRepositorioSancion
from dominio.gestion_personas_usuarios.acceso import CuentaAcceso, validar_permiso
from dominio.gestion_recursos.bien_material import BienMaterial, CondicionBien
from dominio.gestion_prestamos.contratos_prestamos import IRepositorioPrestamo
from dominio.gestion_prestamos.devolucion import Devolucion
from dominio.gestion_prestamos.prestamo import DetallePrestamo, Prestamo
from dominio.gestion_control.sancion import (
    CAUSAS_GRAVES, GRAVEDADES_DE_EVALUACION, CausaSancion, ConfiguracionSanciones, ESTADOS_SANCION,
    EstadoSancion, REGULARIZACIONES_POR_RECEPCION, Sancion, calcular_alertas_de_sancion,
    evaluacion_danio_excluye_falta, evaluacion_requiere_administrador, impedimento_para_evaluar_falta,
    validar_condiciones_fisicas_de_regularizacion,
)

from servicios.control.operaciones_sancion import (
    registrar_regularizacion_sancion, registrar_cierre_sancion, marcar_sancion_cumplida_si_corresponde, aplicar_o_reevaluar_sancion,
    validar_administrador, registrar_sancion_por_retraso,
)
from servicios.prestamos.servicio_prestamo import (
    ServicioAplicacionPrestamo, rechazar_ampliacion_pendiente_si_improcede,
)


class ServicioAplicacionSancion:
    def __init__(self, repositorio: IRepositorioSancion):
        self.repositorio = repositorio

    def consultar_configuracion_sanciones(self):
        datos = ConfiguracionSanciones.desde_diccionario(self.repositorio.consultar_configuracion_sanciones() or {}).a_diccionario()
        return datos, calcular_version_de_registro(datos)

    def guardar_configuracion_sanciones(self, datos, version_recibida, id_usuario_operador):
        campos = ConfiguracionSanciones.__dataclass_fields__
        if any(k not in datos for k in campos):
            raise ValueError('Completa los tres plazos de sanciones.')
        nuevos = ConfiguracionSanciones.desde_diccionario(datos).a_diccionario()
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            validar_administrador(cuenta)
            actual = op.consultar_configuracion_sanciones(bloquear=True)
            if actual is None:
                raise Conflicto('Configura primero el horario general en Políticas.')
            validar_version_vigente(version_recibida, calcular_version_de_registro(ConfiguracionSanciones.desde_diccionario(actual).a_diccionario()))
            op.guardar_configuracion_sanciones(nuevos)
            op.registrar_historial_estado(
                'CONFIGURACION_SANCIONES', 1, None, 'ACTUALIZADA', cuenta['dni_persona'],
                f'Leve: {nuevos["dias_leve"]} días; grave: {nuevos["dias_grave"]} días; '
                f'espera adicional: {nuevos["dias_espera_perdida"]} días.',
            )

    def procesar_sanciones_por_vencimiento(self):
        creadas = 0
        for fila in self.repositorio.consultar_detalles_de_prestamo_vencidos():
            with self.repositorio.transaccion() as op:
                prestamo = op.prestamos.consultar_prestamo_con_bloqueo(fila['id_prestamo'])
                if prestamo is None:
                    continue
                detalle = next(
                    (d for d in prestamo['detalles'] if d['id_detalle'] == fila['id_detalle']), None,
                )
                if detalle and not detalle['fecha_devolucion'] and not detalle['fecha_regularizacion']:
                    creadas += registrar_sancion_por_retraso(op, detalle, op.consultar_fecha_actual())
        for fila in self.repositorio.consultar_sanciones_para_registrar_cumplimiento():
            with self.repositorio.transaccion() as op:
                prestamo = op.prestamos.consultar_prestamo_con_bloqueo(fila['id_prestamo'])
                if prestamo is not None:
                    sancion = op.consultar_sancion(fila['id_sancion'], bloquear=True)
                    marcar_sancion_cumplida_si_corresponde(op, sancion, op.consultar_fecha_actual())
        return creadas

    def consultar_sanciones(self, filtros=None):
        filtros = filtros or {}
        estado = filtros.get('estado', '')
        if estado not in ('', *ESTADOS_SANCION):
            raise ValueError('Estado de sanción inválido.')
        ahora = self.repositorio.consultar_fecha_actual()
        return [dict(s, **calcular_alertas_de_sancion(s, ahora)) for s in self.repositorio.consultar_sanciones(
            dict(estado=estado, q=validar_texto(filtros.get('q'), 'Búsqueda', 120))
        )]

    def consultar_sancion(self, identificador, operador: CuentaAcceso | None = None):
        sancion = self.repositorio.consultar_detalle_sancion(validar_entero(identificador))
        if sancion is None:
            raise NoEncontrado('Sanción inexistente.')
        ahora = self.repositorio.consultar_fecha_actual()
        sancion.update(calcular_alertas_de_sancion(sancion, ahora))
        actual = Sancion.desde_diccionario(sancion)
        sancion['pendiente_de_cumplimiento'] = actual.puede_cumplirse(ahora)
        sancion['historial'] = self.repositorio.consultar_historial_estado('SANCION', sancion['id_sancion'])
        if operador is not None:
            prestamo = Prestamo.desde_diccionario({
                'dni_persona': sancion['dni_persona'], 'participantes': sancion['participantes'],
            })
            caso_propio = prestamo.es_solicitante_o_participante(operador.dni)
            administrador = operador.rol == 'ADMINISTRADOR'
            puede_corregir = not caso_propio and administrador and operador.tiene_permiso('USUARIOS_GESTIONAR')
            detalle = dict(sancion, fecha_regularizacion=sancion.get('fecha_cierre_regularizacion'))
            formas = []
            for tipo in actual.formas_de_regularizacion(manual=True):
                if caso_propio and tipo not in REGULARIZACIONES_POR_RECEPCION:
                    continue
                try:
                    validar_condiciones_fisicas_de_regularizacion(tipo, detalle, sancion['estado_bien'])
                except Conflicto:
                    continue
                formas.append(tipo)
            opciones_reevaluacion = (
                self._consultar_opciones_de_reevaluacion(actual, detalle, prestamo, administrador)
                if actual.esta_activa() and not caso_propio else {}
            )
            puede_recuperar = (
                puede_corregir and actual.permite_recuperar_original_repuesto(sancion['estado_bien'])
                and not self.repositorio.bienes.consultar_prestamo_pendiente(sancion['id_bien'], bloquear=False)
            )
            sancion.update(
                caso_propio=caso_propio, formas_de_regularizacion=formas,
                puede_levantar=not caso_propio and actual.impedimento_para_levantar() is None
                and (administrador or not actual.levantamiento_requiere_administrador()),
                opciones_reevaluacion=opciones_reevaluacion,
                puede_anular=puede_corregir and actual.puede_anularse(),
                puede_recuperar=puede_recuperar,
                requiere_devolucion=actual.esta_activa() and not actual.esta_regularizada()
                and actual.causa == CausaSancion.RETRASO,
            )
        return sancion

    def _consultar_opciones_de_reevaluacion(self, sancion: Sancion, detalle: dict, prestamo: Prestamo, administrador: bool):
        gravedades = [
            gravedad for gravedad in GRAVEDADES_DE_EVALUACION
            if administrador or not evaluacion_requiere_administrador(gravedad, sancion)
        ]
        opciones = {}
        for causa in CAUSAS_GRAVES:
            admitidas = [g for g in gravedades if sancion.impedimento_para_reevaluar(g, causa) is None]
            if not admitidas or impedimento_para_evaluar_falta(detalle, causa, sancion, politica=detalle):
                continue
            if causa == CausaSancion.DANIO:
                evaluacion = self.repositorio.prestamos.consultar_evaluacion_danio(detalle, bloquear=False)
                receptor = detalle.get('dni_encargado_devolucion')
                if evaluacion_danio_excluye_falta(evaluacion, prestamo.es_solicitante_o_participante(receptor)):
                    continue
            opciones[causa] = admitidas
        return opciones

    @staticmethod
    def _bloquear_prestamo_y_sancion(op, identificador):
        inicial = op.consultar_detalle_sancion(identificador)
        if inicial is None:
            raise NoEncontrado('Sanción inexistente.')
        prestamo = op.prestamos.consultar_prestamo_con_bloqueo(inicial['id_prestamo'])
        return op.consultar_detalle_sancion(identificador, bloquear=True), prestamo

    def levantar_sancion(self, identificador, justificacion, id_usuario_operador):
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            sancion, prestamo = self._bloquear_prestamo_y_sancion(op, validar_entero(identificador))
            ServicioAplicacionPrestamo.validar_operador_no_participante_en_prestamo(op.prestamos, prestamo, cuenta['dni_persona'])
            ahora = op.consultar_fecha_actual()
            actual = Sancion.desde_diccionario(sancion)
            if actual.levantamiento_requiere_administrador():
                validar_administrador(cuenta)
            nota = validar_texto(justificacion, 'Justificación', 255, True)
            registrar_cierre_sancion(op, actual, EstadoSancion.LEVANTADA,
                                    nota, cuenta['dni_persona'], ahora)

    def anular_sancion(self, identificador, motivo, id_usuario_operador):
        motivo = validar_texto(motivo, 'Motivo de anulación', 255, True)
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            validar_administrador(cuenta)
            sancion, prestamo = self._bloquear_prestamo_y_sancion(op, validar_entero(identificador))
            ServicioAplicacionPrestamo.validar_operador_no_participante_en_prestamo(op.prestamos, prestamo, cuenta['dni_persona'])
            registrar_cierre_sancion(op, Sancion.desde_diccionario(sancion), EstadoSancion.ANULADA,
                                    motivo, cuenta['dni_persona'], op.consultar_fecha_actual())

    def registrar_recuperacion_del_bien_original(self, identificador, motivo, id_usuario_operador, *, entregado_a):
        motivo = validar_texto(motivo, 'Motivo del mantenimiento', 255, True)
        entregado_a = validar_texto(entregado_a, 'Entregado a', 120, True)
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            validar_administrador(cuenta)
            sancion, prestamo = self._bloquear_prestamo_y_sancion(op, validar_entero(identificador))
            ServicioAplicacionPrestamo.validar_operador_no_participante_en_prestamo(op.prestamos, prestamo, cuenta['dni_persona'])
            if not Sancion.desde_diccionario(sancion).permite_recuperar_original_repuesto(sancion['estado_bien']):
                raise Conflicto('Solo se registra aquí la recuperación de un bien perdido que ya fue repuesto.')
            bien = sancion['id_bien']
            if op.bienes.consultar_prestamo_pendiente(bien):
                raise Conflicto('Resuelve primero los pendientes abiertos del bien original.')
            dni_actor = cuenta['dni_persona']
            op.bienes.cambiar_estado_bien_material(
                bien, 'PERDIDO', 'MANTENIMIENTO', motivo, dni_actor, datos={'entregado_a': entregado_a},
            )
            op.guardar_cambios_sancion(sancion['id_sancion'], dict(fecha_recuperacion_original=op.consultar_fecha_actual()))
            op.registrar_historial_estado('SANCION', sancion['id_sancion'], sancion['estado'], sancion['estado'],
                                         dni_actor, f'Original recuperado. {motivo}'[:255])

    @staticmethod
    def _registrar_evaluacion_del_detalle(op: IRepositorioSancion, prestamo, detalle, datos, cuenta):
        prestamos: IRepositorioPrestamo = op.prestamos
        ServicioAplicacionPrestamo.validar_operador_no_participante_en_prestamo(prestamos, prestamo, cuenta['dni_persona'])
        causa = datos.get('causa')
        if causa == 'DANIO':
            if datos.get('confirma_danio_atribuible') is not True:
                raise ValueError('Confirma qué daño es atribuible al usuario y justifícalo.')
            if detalle.get('fecha_devolucion'):
                evaluacion = prestamos.consultar_evaluacion_danio(detalle)
                # Las autoevaluaciones antiguas quedan disponibles para revisión independiente.
                receptor = detalle.get('dni_encargado_devolucion')
                recepcion_propia = (
                    evaluacion == 'NO_ATRIBUIBLE' and bool(receptor)
                    and ServicioAplicacionPrestamo.es_solicitante_o_participante_del_prestamo(prestamos, prestamo, receptor)
                )
                if evaluacion_danio_excluye_falta(evaluacion, recepcion_propia):
                    raise Conflicto('La devolución registra un daño no atribuible al usuario.')
        politica = None
        if causa in ('SALIDA_NO_AUTORIZADA', 'CUSTODIA'):
            politica = prestamos.consultar_politica_aplicada(detalle['id_politica'])
        sancion = aplicar_o_reevaluar_sancion(
            op, detalle, causa, datos.get('gravedad'), datos.get('motivo'),
            cuenta, op.consultar_fecha_actual(), politica=politica,
        )
        if causa == 'PERDIDA' and DetallePrestamo.desde_diccionario(detalle).esta_prestado_y_pendiente():
            prestamos.registrar_perdida_bien_material(
                prestamo, detalle, cuenta['dni_persona'], datos['motivo'],
            )
            rechazar_ampliacion_pendiente_si_improcede(
                prestamos.ampliaciones, detalle['id_detalle'], cuenta['dni_persona'],
            )
        return sancion.id_sancion

    def reevaluar_sancion(self, identificador, datos, id_usuario_operador):
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            sancion, prestamo = self._bloquear_prestamo_y_sancion(op, validar_entero(identificador))
            Sancion.desde_diccionario(sancion).validar_sancion_activa_para_reevaluar()
            detalle = next(d for d in prestamo['detalles'] if d['id_detalle'] == sancion['id_detalle'])
            self._registrar_evaluacion_del_detalle(op, prestamo, detalle, datos, cuenta)

    def evaluar_falta_en_detalle_prestamo(self, id_prestamo, id_detalle, datos, id_usuario_operador):
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            prestamo = op.prestamos.consultar_prestamo_con_bloqueo(validar_entero(id_prestamo))
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            id_detalle = validar_entero(id_detalle)
            detalle = next((d for d in prestamo['detalles'] if d['id_detalle'] == id_detalle), None)
            if detalle is None:
                raise NoEncontrado('El bien no pertenece al préstamo.')
            return self._registrar_evaluacion_del_detalle(op, prestamo, detalle, datos, cuenta)

    def regularizar_sancion(self, identificador: int, datos: Mapping, id_usuario_operador: int) -> None:
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            sancion, prestamo = self._bloquear_prestamo_y_sancion(op, validar_entero(identificador))
            documento = cuenta['dni_persona']
            tipo = datos.get('tipo_regularizacion')
            es_recepcion = tipo in REGULARIZACIONES_POR_RECEPCION
            if not es_recepcion:
                ServicioAplicacionPrestamo.validar_operador_no_participante_en_prestamo(op.prestamos, prestamo, documento)
            actual = Sancion.desde_diccionario(sancion)
            actual.validar_regularizacion(tipo, manual=True)
            nota = validar_texto(datos.get('observacion'), 'Observación de regularización', 255, True)
            detalle = next(d for d in prestamo['detalles'] if d['id_detalle'] == sancion['id_detalle'])
            ahora = op.consultar_fecha_actual()
            autorizacion = (
                ServicioAplicacionPrestamo.validar_autorizacion_de_recepcion_propia(
                    op.prestamos, prestamo, documento, datos.get('autorizacion'),
                ) if es_recepcion else None
            )
            reposicion = None
            if tipo == 'REPOSICION':
                reposicion = self._regularizar_por_reposicion(op, sancion, detalle, datos, documento, nota, ahora)
            elif tipo == 'RECUPERACION':
                self._regularizar_por_recuperacion(op.prestamos, detalle, datos.get('codigo_recibido'), documento, nota, ahora)
            elif tipo == 'REPARACION':
                self._regularizar_por_reparacion(op, sancion['id_bien'], detalle, documento, nota)
            else:
                validar_condiciones_fisicas_de_regularizacion(tipo, detalle, sancion['estado_bien'])
            registrar_regularizacion_sancion(op, actual, tipo, nota, documento, ahora, reposicion)
            estado = Prestamo.desde_diccionario(prestamo).calcular_estado(ahora)
            op.prestamos.guardar_estado_prestamo(
                prestamo, estado, documento,
                f'Regularización {tipo} del detalle #{detalle["id_detalle"]}.',
            )
            if autorizacion:
                ServicioAplicacionPrestamo.registrar_uso_autorizacion(op.prestamos, autorizacion,
                                                                   prestamo['id_prestamo'], estado)

    @staticmethod
    def _regularizar_por_reposicion(
        op: IRepositorioSancion, sancion: dict, detalle: dict, datos: Mapping,
        documento: str, nota: str, ahora: datetime,
    ) -> int:
        if datos.get('acepta_equivalencia') is not True:
            raise ValueError('Confirma que verificaste la equivalencia y el buen estado de la reposición.')
        bien = BienMaterial.desde_diccionario(datos, id_recurso=sancion['id_recurso'])
        nuevo = op.bienes.guardar_bien_material(bien)
        op.registrar_historial_estado(
            'BIEN_MATERIAL', nuevo, None, 'DISPONIBLE', documento,
            f'Reposición por sanción #{sancion["id_sancion"]}: {nota}'[:255],
        )
        op.registrar_historial_estado(
            'BIEN_MATERIAL', sancion['id_bien'], sancion['estado_bien'], sancion['estado_bien'],
            documento, f'Repuesto por bien #{nuevo}. {nota}'[:255],
        )
        pendiente = DetallePrestamo.desde_diccionario(detalle)
        if pendiente.esta_pendiente():
            regularizado = pendiente.regularizar_por_reposicion(ahora)
            prestamos = op.prestamos
            prestamos.cerrar_detalle_por_reposicion(regularizado.id_detalle, regularizado.fecha_regularizacion)
            rechazar_ampliacion_pendiente_si_improcede(prestamos.ampliaciones, regularizado.id_detalle, documento)
            detalle['fecha_regularizacion'] = regularizado.fecha_regularizacion
        return nuevo

    @staticmethod
    def _regularizar_por_recuperacion(
        prestamos: IRepositorioPrestamo, detalle: dict, codigo: str | None,
        documento: str, nota: str, ahora: datetime,
    ) -> None:
        devolucion = Devolucion(id_detalle=detalle['id_detalle'], condicion=CondicionBien.BUENO, observacion=nota)
        pendiente = DetallePrestamo.desde_diccionario(detalle)
        recibido = pendiente.registrar_devolucion(ahora, devolucion.condicion, documento, nota)
        devolucion.validar_codigo_recibido(detalle, codigo)
        prestamos.guardar_devolucion(recibido, devolucion.estado_bien)
        rechazar_ampliacion_pendiente_si_improcede(prestamos.ampliaciones, recibido.id_detalle, documento)
        detalle['fecha_devolucion'] = recibido.fecha_devolucion

    @staticmethod
    def _regularizar_por_reparacion(
        op: IRepositorioSancion, id_bien: int, detalle: dict, documento: str, nota: str,
    ) -> None:
        bienes = op.bienes
        bien = bienes.consultar_bien_material(id_bien, bloquear=True)
        validar_condiciones_fisicas_de_regularizacion('REPARACION', detalle, bien['estado'])
        # El inventario puede haber liberado el bien al registrar su reparación.
        if bien['estado'] != 'DISPONIBLE':
            bienes.cambiar_estado_bien_material(id_bien, bien['estado'], 'DISPONIBLE', nota, documento)
