from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from typing import Mapping

from dominio.compartido.validacion import NoEncontrado
from dominio.compartido.validacion import (
    Conflicto,
    validar_dni,
    validar_entero,
    validar_identificadores_seleccionados,
    validar_texto,
)
from dominio.gestion_control.sancion import causas_evaluables_para_detalle
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_personas_usuarios.persona import validar_elegibilidad_del_solicitante
from dominio.gestion_prestamos.contratos_prestamos import IRepositorioAmpliacionPrestamo, IRepositorioPrestamo
from dominio.gestion_prestamos.prestamo import (
    SolicitudPrestamo,
    FILTROS_ESTADO_PRESTAMO,
    Prestamo, DetallePrestamo, ParticipantePrestamo,
    hay_reservas_en_espera_sin_bien,
    validar_comunicacion_de_condiciones,
)
from dominio.gestion_recursos.bien_material import CondicionBien
from dominio.gestion_prestamos.devolucion import Devolucion, movimiento_confirma_devolucion
from dominio.gestion_prestamos.solicitud_ampliacion import SolicitudAmpliacion
from servicios.control.operaciones_sancion import (
    registrar_sancion_por_danio_en_devolucion, aplicar_o_reevaluar_sancion, registrar_sancion_por_retraso,
    regularizar_sancion_tras_devolucion,
)

LIMITE_PRESTAMOS_RECIENTES = 5


def rechazar_ampliacion_pendiente_si_improcede(
    ampliaciones: IRepositorioAmpliacionPrestamo, id_detalle: int, dni_operador: str | None = None,
) -> bool:
    """Resuelve la solicitud dentro de la transacción abierta por el llamador."""
    detalle = ampliaciones.consultar_detalle_bloqueado(id_detalle)
    if detalle is None:
        return False
    fila = ampliaciones.consultar_solicitud_pendiente_del_detalle(id_detalle)
    if fila is None:
        return False
    solicitud = SolicitudAmpliacion.desde_diccionario(fila)
    ahora = ampliaciones.consultar_fecha_actual()
    motivo = solicitud.causa_de_rechazo(detalle, ahora)
    if motivo is None:
        return False
    ampliaciones.resolver_solicitud_ampliacion(solicitud.rechazar(ahora, motivo, dni_operador))
    ampliaciones.registrar_historial_estado(
        'PRESTAMO', solicitud.id_prestamo, None, 'SOLICITUD_RECHAZADA', dni_operador,
        f'Solicitud de ampliación #{solicitud.id_solicitud} rechazada automáticamente. {motivo}',
        datos=dict(evento='RECHAZO_AUTOMATICO_AMPLIACION', id_solicitud=solicitud.id_solicitud,
                   id_detalle=id_detalle, motivo=motivo),
    )
    return True


class ServicioAplicacionPrestamo:
    def __init__(self, repositorio: IRepositorioPrestamo):
        self.repositorio = repositorio

    def consultar_prestamos_recientes_del_recurso(self, id_recurso: int) -> list[dict]:
        return self.repositorio.consultar_prestamos_recientes_del_recurso(
            validar_entero(id_recurso), LIMITE_PRESTAMOS_RECIENTES
        )

    def autorizar_operacion_propia(self, datos, id_usuario_operador):
        operador = validar_dni(datos.get('dni_operador'))
        accion = datos.get('accion')
        if accion not in ('ENTREGA', 'DEVOLUCION'):
            raise ValueError('Selecciona entrega o devolución.')
        id_prestamo = validar_entero(datos.get('id_prestamo'), 'Préstamo') if accion == 'DEVOLUCION' else None
        motivo = validar_texto(datos.get('motivo'), 'Motivo de autorización', 255, True)
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'USUARIOS_GESTIONAR')
            if cuenta['rol'] != 'ADMINISTRADOR' or cuenta['dni_persona'] == operador:
                raise PermissionError('La autorización debe emitirla otro administrador.')
            if not op.es_operador_autorizable(operador):
                raise ValueError('El DNI debe corresponder a un encargado o administrador activo.')
            if id_prestamo is not None:
                prestamo = op.consultar_prestamo_con_bloqueo(id_prestamo)
                if prestamo is None:
                    raise NoEncontrado('Préstamo inexistente.')
                if prestamo['dni_persona'] != operador and not op.es_participante(id_prestamo, operador):
                    raise ValueError('La persona autorizada debe participar en ese préstamo.')
            return op.guardar_autorizacion_propia(dict(
                dni_operador=operador, dni_administrador=cuenta['dni_persona'], accion=accion,
                id_prestamo_objetivo=id_prestamo, motivo=motivo,
            ))

    @staticmethod
    def validar_autorizacion_propia(op, documento, accion, codigo, prestamo=None):
        if not codigo:
            raise Conflicto('Para registrar tu propia operación, pide autorización a otro administrador.')
        identificador = validar_entero(codigo, 'Número de autorización')
        autorizacion = op.consultar_autorizacion_propia(identificador, documento, accion, prestamo)
        if autorizacion is None:
            raise Conflicto('La autorización no corresponde a esta operación, ya se usó o venció.')
        return dict(autorizacion, codigo=identificador)

    @staticmethod
    def registrar_uso_autorizacion(op, autorizacion, prestamo, estado):
        op.consumir_autorizacion_propia(autorizacion['id_registro'], prestamo)
        op.registrar_historial_estado('PRESTAMO', prestamo, estado, estado, autorizacion['dni_operador'],
                                     f'Operación propia con autorización #{autorizacion["codigo"]} del DNI '
                                     f'{autorizacion["dni_administrador"]}. {autorizacion["motivo"]}'[:255])

    @staticmethod
    def es_solicitante_o_participante_del_prestamo(op, prestamo, documento):
        return prestamo['dni_persona'] == documento or op.es_participante(prestamo['id_prestamo'], documento)

    @staticmethod
    def validar_operador_no_participante_en_prestamo(op, prestamo, documento):
        if ServicioAplicacionPrestamo.es_solicitante_o_participante_del_prestamo(op, prestamo, documento):
            raise PermissionError('Otro operador autorizado debe revisar este caso.')

    @staticmethod
    def validar_autorizacion_de_recepcion_propia(op, prestamo, documento, codigo):
        if ServicioAplicacionPrestamo.es_solicitante_o_participante_del_prestamo(op, prestamo, documento):
            return ServicioAplicacionPrestamo.validar_autorizacion_propia(
                op, documento, 'DEVOLUCION', codigo, prestamo['id_prestamo']
            )
        return None

    def consultar_cupo_persona(self, documento):
        persona = self.repositorio.consultar_persona_para_prestamo(validar_dni(documento))
        validar_elegibilidad_del_solicitante(persona)
        return self.repositorio.consultar_cupo_persona(persona)

    def consultar_prestamos(self, filtros, documento=None):
        estado = filtros.get('estado', '')
        if estado and estado not in FILTROS_ESTADO_PRESTAMO:
            raise ValueError('Estado de préstamo inválido.')
        return self.repositorio.consultar_prestamos(
            dict(q=validar_texto(filtros.get('q'), 'Búsqueda', 120), estado=estado), documento
        )

    def consultar_resumen_prestamos(self, documento=None):
        return self.repositorio.consultar_resumen_prestamos(
            validar_dni(documento) if documento is not None else None
        )

    def consultar_prestamo(self, identificador, documento, gestionar=False):
        prestamo = self.repositorio.consultar_prestamo(validar_entero(identificador))
        if prestamo is None:
            raise NoEncontrado('Préstamo inexistente.')
        modelo = Prestamo.desde_diccionario(prestamo)
        caso_propio = modelo.es_solicitante_o_participante(documento if gestionar else validar_dni(documento))
        if not gestionar and not caso_propio:
            raise PermissionError('Solo puedes consultar los préstamos en los que participas.')
        for detalle, detalle_modelo in zip(prestamo['detalles'], modelo.detalles):
            if gestionar and not caso_propio:
                detalle['causas_evaluables'] = causas_evaluables_para_detalle(modelo, detalle)
            movimiento = dict(
                estado_anterior=detalle.pop('movimiento_anterior', None),
                estado_nuevo=detalle.pop('movimiento_nuevo', None),
                fecha=detalle.pop('movimiento_fecha', None), datos=detalle.pop('movimiento_datos', None),
            )
            existe_movimiento = detalle.pop('movimiento_id', None) is not None
            detalle['puede_rectificar'] = bool(
                gestionar and not caso_propio and not detalle.get('id_sancion') and existe_movimiento
                and movimiento_confirma_devolucion(detalle_modelo, movimiento)
            )
        prestamo['historial'] = self.repositorio.consultar_historial_estado(
            'PRESTAMO', prestamo['id_prestamo']
        )
        return prestamo

    @staticmethod
    def operaciones_disponibles_del_prestamo(prestamo, solicitudes, operador, *, gestionar: bool):
        modelo = Prestamo.desde_diccionario(prestamo)
        recepcion_propia = modelo.es_solicitante_o_participante(operador.dni)
        gestiona_prestamo_ajeno = gestionar and not recepcion_propia
        puede_solicitar_ampliacion = (modelo.dni_persona == operador.dni
                                      and operador.tiene_permiso('PRESTAMOS_PROPIOS_CONSULTAR'))
        puede_rectificar = (gestiona_prestamo_ajeno and operador.rol == 'ADMINISTRADOR'
                             and operador.tiene_permiso('USUARIOS_GESTIONAR'))
        detalles_con_solicitud = {s['id_detalle'] for s in solicitudes if s['estado'] == 'PENDIENTE'}
        solicitudes = [dict(s, puede_resolver=s['estado'] == 'PENDIENTE' and gestiona_prestamo_ajeno)
                        for s in solicitudes]
        ahora = datetime.now(timezone.utc).replace(tzinfo=None)
        detalles = []
        for fila, detalle in zip(prestamo['detalles'], modelo.detalles):
            impedimento = detalle.impedimento_para_ampliar(ahora)
            if impedimento is None and detalle.id_detalle in detalles_con_solicitud:
                impedimento = 'Primero debe resolverse la solicitud pendiente.'
            puede_solicitar = impedimento is None and puede_solicitar_ampliacion
            puede_ampliar = impedimento is None and gestiona_prestamo_ajeno
            if not impedimento and not (puede_solicitar or puede_ampliar):
                impedimento = ('Debe ampliar o resolver otro operador.' if recepcion_propia and gestionar
                               else 'Solo el solicitante puede solicitar una ampliación.')
            puede_anotar_discrepancia = gestionar and detalle.esta_pendiente()
            impedimento_recepcion = detalle.impedimento_para_recibir() if puede_anotar_discrepancia else None
            detalles.append(dict(
                fila, impedimento_ampliacion=impedimento, impedimento_recepcion=impedimento_recepcion,
                puede_recibir=puede_anotar_discrepancia and impedimento_recepcion is None,
                puede_anotar_discrepancia=puede_anotar_discrepancia,
                puede_solicitar=puede_solicitar, puede_ampliar=puede_ampliar,
                puede_reportar_perdida=gestiona_prestamo_ajeno and detalle.esta_prestado_y_pendiente(),
                puede_evaluar=gestiona_prestamo_ajeno and bool(fila.get('causas_evaluables')),
                puede_rectificar=puede_rectificar and bool(fila.get('puede_rectificar')),
                puede_gestionar_sancion=gestionar and bool(fila.get('id_sancion')),
            ))
        return dict(prestamo=dict(prestamo, detalles=detalles), solicitudes=solicitudes,
                    recepcion_propia=recepcion_propia, recibir=any(detalle['puede_recibir'] for detalle in detalles))

    def registrar_prestamo(self, datos, id_usuario_operador):
        id_usuario_operador = validar_entero(id_usuario_operador)
        cuenta = validar_permiso(self.repositorio.consultar_cuenta_con_rol(id_usuario_operador), 'PRESTAMOS_GESTIONAR')
        validar_comunicacion_de_condiciones(datos.get('acepta_condiciones', False))
        solicitud = SolicitudPrestamo(
            dni_persona=datos.get('dni_persona'),
            dni_encargado=cuenta['dni_persona'],
            bienes=datos.get('bienes', []),
            participantes=datos.get('participantes', []),
            tipo_prestamo=datos.get('tipo_prestamo', 'INDIVIDUAL'),
            salida_solicitada=datos.get('salida_solicitada', False),
            observaciones=datos.get('observaciones', ''),
        )
        with self.repositorio.transaccion() as operacion:
            return self.registrar_entrega_prestamo_en_transaccion(
                operacion, solicitud, codigo=datos.get('autorizacion'), id_usuario_operador=id_usuario_operador,
                observaciones_por_bien=datos.get('observaciones_por_bien'),
            )

    @staticmethod
    def registrar_entrega_prestamo_en_transaccion(
        operacion: IRepositorioPrestamo,
        solicitud: SolicitudPrestamo,
        bienes_reservados: frozenset[int] = frozenset(),
        reserva_origen: int | None = None,
        codigo=None,
        *,
        id_usuario_operador: int | None = None,
        observaciones_por_bien: Mapping[int, str] | None = None,
    ) -> int:
        """Entrega directa o desde reserva; devuelve el identificador del préstamo.

        Recibe una operación dentro de una transacción ya abierta. Quien la llama
        confirma o revierte todas las escrituras, incluido el cierre de la reserva.
        Revalida elegibilidad, sanciones, cupo, inventario y política en ambos caminos.
        """
        bienes, solicitantes, hay_bienes_vencidos = operacion.consultar_bienes_y_cupos_para_entrega(solicitud, reserva_origen)
        hay_reservas_con_prioridad = False
        if reserva_origen is None:
            cantidades_por_recurso = Counter(bien.id_recurso for bien in bienes)
            for recurso, cantidad in sorted(cantidades_por_recurso.items()):
                disponibles, en_espera = operacion.contar_bienes_disponibles_y_unidades_en_espera(
                    recurso, solo_en_turno=True,
                )
                if hay_reservas_en_espera_sin_bien(disponibles, en_espera, cantidad):
                    hay_reservas_con_prioridad = True
                    break
        datos_prestamo = operacion.consultar_datos_para_validar_prestamo(
            solicitud, bienes, solicitantes, hay_bienes_vencidos,
        )
        if id_usuario_operador is not None:
            cuenta = validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'PRESTAMOS_GESTIONAR')
            if cuenta['dni_persona'] != solicitud.dni_encargado:
                raise Conflicto('La cuenta cambió. Vuelve a iniciar sesión.')
        plan = solicitud.validar_entrega_y_calcular_plazos(
            datos_prestamo, bienes_reservados, hay_reservas_con_prioridad=hay_reservas_con_prioridad,
        )
        observaciones_por_bien = observaciones_por_bien or {}
        plan = [
            replace(detalle, observaciones_entrega=validar_texto(
                observaciones_por_bien.get(detalle.id_bien), 'Observación de entrega', 255,
            ) or None)
            for detalle in plan
        ]
        autorizacion = None
        if solicitud.dni_encargado in solicitud.solicitantes:
            autorizacion = ServicioAplicacionPrestamo.validar_autorizacion_propia(
                operacion, solicitud.dni_encargado, 'ENTREGA', codigo,
            )
        entidad = Prestamo(
            dni_persona=solicitud.dni_persona, dni_encargado=solicitud.dni_encargado,
            tipo_prestamo=solicitud.tipo_prestamo, fecha_solicitud=datos_prestamo.ahora,
            fecha_entrega=datos_prestamo.ahora,
            observaciones=solicitud.observaciones if reserva_origen is not None else solicitud.observaciones_registro,
            detalles=tuple(DetallePrestamo(
                id_bien=d.id_bien, id_politica=d.id_politica,
                fecha_limite_devolucion=d.fecha_limite_devolucion,
                condicion_entrega=CondicionBien.BUENO, estado_bien=d.estado_anterior,
                observaciones_entrega=d.observaciones_entrega,
            ) for d in plan),
            participantes=tuple(ParticipantePrestamo(dni_persona=d) for d in solicitud.participantes),
        )
        prestamo = operacion.registrar_entrega_prestamo(entidad)
        if autorizacion:
            ServicioAplicacionPrestamo.registrar_uso_autorizacion(operacion, autorizacion, prestamo, 'ACTIVO')
        return prestamo

    def registrar_devolucion(
        self, identificador, devoluciones: list[Devolucion], id_usuario_operador, *, autorizacion=None,
    ):
        validar_identificadores_seleccionados([devolucion.id_detalle for devolucion in devoluciones])
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
            prestamo = operacion.consultar_prestamo_con_bloqueo(validar_entero(identificador))
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            autorizacion = self.validar_autorizacion_de_recepcion_propia(
                operacion, prestamo, cuenta['dni_persona'], autorizacion,
            )
            ahora = operacion.consultar_fecha_actual()
            entidad = Prestamo.desde_diccionario(prestamo)
            devoluciones_validadas = []
            for devolucion in devoluciones:
                detalle = entidad.obtener_detalle(devolucion.id_detalle)
                recibido = detalle.registrar_devolucion(
                    ahora, devolucion.condicion, cuenta['dni_persona'], devolucion.observacion,
                )
                devoluciones_validadas.append((detalle, recibido, devolucion))
            for detalle_anterior, recibido, devolucion in devoluciones_validadas:
                evaluacion = devolucion.evaluacion_danio
                if autorizacion and evaluacion is not None:
                    evaluacion = 'SIN_DETERMINAR'
                registrar_sancion_por_retraso(operacion.sanciones, detalle_anterior, ahora)
                operacion.guardar_devolucion(recibido, devolucion.estado_bien, evaluacion)
                rechazar_ampliacion_pendiente_si_improcede(
                    operacion.ampliaciones, recibido.id_detalle, recibido.dni_encargado_devolucion,
                )
                entidad = replace(entidad, detalles=tuple(
                    recibido if d.id_detalle == recibido.id_detalle else d for d in entidad.detalles
                ))
                if evaluacion == 'ATRIBUIBLE':
                    registrar_sancion_por_danio_en_devolucion(
                        operacion.sanciones, recibido, devolucion.observacion, cuenta, ahora,
                    )
                else:
                    regularizar_sancion_tras_devolucion(
                        operacion.sanciones, recibido, devolucion.condicion, cuenta['dni_persona'], ahora,
                    )
            nuevo = entidad.calcular_estado(ahora)
            operacion.guardar_estado_prestamo(
                prestamo, nuevo, cuenta['dni_persona'], f'Recepción de {len(devoluciones)} bien(es).'
            )
            if autorizacion:
                self.registrar_uso_autorizacion(operacion, autorizacion, prestamo['id_prestamo'], nuevo)

    def registrar_discrepancia_devolucion(self, identificador, id_detalle, motivo, id_usuario_operador):
        nota = validar_texto(motivo, 'Discrepancia observada', 200, True)
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            prestamo = op.consultar_prestamo_con_bloqueo(validar_entero(identificador))
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            id_detalle = validar_entero(id_detalle)
            detalle = Prestamo.desde_diccionario(prestamo).obtener_detalle(id_detalle)
            if not detalle.esta_pendiente():
                raise Conflicto('El bien ya se recibió o regularizó.')
            op.registrar_historial_estado('PRESTAMO', prestamo['id_prestamo'], prestamo['estado'],
                                         prestamo['estado'], cuenta['dni_persona'],
                                         f'Discrepancia en detalle #{id_detalle}: {nota}'[:255],
                                         datos=dict(evento='DISCREPANCIA_DEVOLUCION', id_detalle=id_detalle))

    def rectificar_devolucion(self, identificador, id_detalle, motivo, id_usuario_operador):
        nota = validar_texto(motivo, 'Motivo de rectificación', 255, True)
        identificador, id_detalle = validar_entero(identificador), validar_entero(id_detalle)
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'USUARIOS_GESTIONAR')
            if cuenta['rol'] != 'ADMINISTRADOR':
                raise PermissionError('Solo el administrador puede rectificar devoluciones.')
            prestamo = op.consultar_prestamo_con_bloqueo(identificador)
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            detalle_recibido = Prestamo.desde_diccionario(prestamo).obtener_detalle(id_detalle)
            rectificado = detalle_recibido.rectificar_devolucion()
            detalle = next(fila for fila in prestamo['detalles'] if fila['id_detalle'] == id_detalle)
            self.validar_operador_no_participante_en_prestamo(op, prestamo, cuenta['dni_persona'])
            if op.sanciones.consultar_sancion_por_detalle_prestamo(id_detalle):
                raise Conflicto('La devolución está vinculada a una sanción y requiere revisión del caso.')
            movimiento = op.consultar_ultimo_movimiento_bien(detalle['id_bien'])
            if not movimiento_confirma_devolucion(detalle_recibido, movimiento):
                raise Conflicto('El bien tiene movimientos posteriores o falta el registro de recepción. Revisa el caso antes de rectificar.')
            op.rectificar_devolucion(detalle, movimiento, nota, cuenta['dni_persona'])
            detalle['fecha_devolucion'] = rectificado.fecha_devolucion
            estado = Prestamo.desde_diccionario(prestamo).calcular_estado(op.consultar_fecha_actual())
            op.guardar_estado_prestamo(prestamo, estado, cuenta['dni_persona'],
                                         f'Rectificación de devolución del detalle #{id_detalle}. {nota}'[:255])

    def registrar_perdida_bien_material(self, identificador, id_detalle, motivo, id_usuario_operador, *, gravedad='GRAVE'):
        motivo = validar_texto(motivo, 'Motivo de pérdida', 255, True)
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
            prestamo = operacion.consultar_prestamo_con_bloqueo(validar_entero(identificador))
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            self.validar_operador_no_participante_en_prestamo(operacion, prestamo, cuenta['dni_persona'])
            detalle = next(
                (d for d in prestamo['detalles'] if d['id_detalle'] == validar_entero(id_detalle)), None
            )
            if detalle is None:
                raise NoEncontrado('El bien no pertenece al préstamo.')
            if not DetallePrestamo.desde_diccionario(detalle).esta_prestado_y_pendiente():
                raise Conflicto('El bien debe estar prestado y pendiente para reportar su pérdida.')
            aplicar_o_reevaluar_sancion(
                operacion.sanciones, detalle, 'PERDIDA', gravedad, motivo,
                cuenta, operacion.consultar_fecha_actual(),
            )
            operacion.registrar_perdida_bien_material(
                prestamo, detalle, cuenta['dni_persona'], motivo
            )
            rechazar_ampliacion_pendiente_si_improcede(
                operacion.ampliaciones, detalle['id_detalle'], cuenta['dni_persona'],
            )

    def registrar_vencimientos_de_prestamos(self, id_usuario_operador):
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
        self.procesar_prestamos_vencidos(cuenta['dni_persona'])

    def procesar_prestamos_vencidos(self, documento: str | None = None):
        for identificador in self.repositorio.consultar_prestamos_por_marcar_vencidos():
            with self.repositorio.transaccion() as operacion:
                prestamo = operacion.consultar_prestamo_con_bloqueo(identificador)
                if not prestamo or prestamo['estado'] == 'VENCIDO':
                    continue
                estado = Prestamo.desde_diccionario(prestamo).calcular_estado(operacion.consultar_fecha_actual())
                if estado == 'VENCIDO':
                    operacion.guardar_estado_prestamo(prestamo, estado, documento, 'Vencimiento registrado.')
