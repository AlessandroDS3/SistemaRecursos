from dataclasses import replace
import json
from typing import Mapping

from dominio.compartido.validacion import NoEncontrado
from dominio.compartido.validacion import (
    Conflicto,
    validar_dni,
    validar_entero,
    validar_identificadores_seleccionados,
    validar_texto,
)
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_personas_usuarios.persona import validar_elegibilidad_del_solicitante
from dominio.gestion_prestamos.contratos_prestamos import IRepositorioPrestamo
from dominio.gestion_prestamos.prestamo import (
    SolicitudPrestamo,
    FILTROS_ESTADO_PRESTAMO,
    Prestamo, DetallePrestamo, ParticipantePrestamo,
)
from dominio.gestion_recursos.bien_material import CondicionBien
from dominio.gestion_prestamos.devolucion import Devolucion, EVENTO_DEVOLUCION
from servicios.control.operaciones_sancion import (
    registrar_sancion_por_danio_en_devolucion, aplicar_o_reevaluar_sancion, registrar_sancion_por_retraso,
    regularizar_sancion_tras_devolucion,
)

LIMITE_PRESTAMOS_RECIENTES = 5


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
                prestamo = op.consultar_prestamo_operativo_con_bloqueo(id_prestamo)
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
        if gestionar and not caso_propio:
            for detalle in prestamo['detalles']:
                detalle['causas_evaluables'] = self._obtener_causas_evaluables(modelo, detalle)
        for detalle in prestamo['detalles']:
            movimiento = dict(
                estado_anterior=detalle.pop('movimiento_anterior', None),
                estado_nuevo=detalle.pop('movimiento_nuevo', None),
                fecha=detalle.pop('movimiento_fecha', None), datos=detalle.pop('movimiento_datos', None),
            )
            existe_movimiento = detalle.pop('movimiento_id', None) is not None
            detalle['puede_rectificar'] = bool(
                gestionar and not caso_propio and detalle.get('fecha_devolucion')
                and not detalle.get('fecha_regularizacion') and not detalle.get('id_sancion')
                and existe_movimiento and movimiento['estado_anterior'] in ('PRESTADO', 'PERDIDO')
                and movimiento['estado_nuevo'] == detalle['estado_bien']
                and movimiento['fecha'] >= detalle['fecha_devolucion']
                and self._movimiento_corresponde_a_devolucion(movimiento, detalle)
            )
        prestamo['historial'] = self.repositorio.consultar_historial_estado(
            'PRESTAMO', prestamo['id_prestamo']
        )
        return prestamo

    @staticmethod
    def _obtener_causas_evaluables(prestamo: Prestamo, detalle: dict) -> list[str]:
        if detalle['fecha_regularizacion'] or detalle['estado_sancion'] == 'ACTIVA':
            return []
        causas = []
        if (detalle['condicion_devolucion'] == 'DANADO' and detalle['causa_sancion'] != 'DANIO'
                and (detalle['evaluacion_danio'] != 'NO_ATRIBUIBLE'
                     or prestamo.es_solicitante_o_participante(detalle['dni_encargado_devolucion']))):
            causas.append('DANIO')
        if not detalle['id_sancion'] and not detalle['permite_salida']:
            causas.extend(('SALIDA_NO_AUTORIZADA', 'CUSTODIA'))
        return causas

    def registrar_prestamo(self, datos, id_usuario_operador):
        id_usuario_operador = validar_entero(id_usuario_operador)
        cuenta = validar_permiso(self.repositorio.consultar_cuenta_con_rol(id_usuario_operador), 'PRESTAMOS_GESTIONAR')
        if datos.get('acepta_condiciones') != '1':
            raise ValueError('Confirma que comunicaste el plazo y las condiciones de entrega.')
        solicitud = SolicitudPrestamo(
            dni_persona=datos.get('dni_persona'),
            dni_encargado=cuenta['dni_persona'],
            bienes=datos.get('bienes', []),
            participantes=datos.get('participantes', []),
            tipo_prestamo=datos.get('tipo_prestamo', 'INDIVIDUAL'),
            salida_solicitada=datos.get('salida_solicitada') == '1',
            observaciones=datos.get('observaciones', ''),
        )
        with self.repositorio.transaccion() as operacion:
            return self.registrar_entrega_prestamo_en_transaccion(
                operacion, solicitud, codigo=datos.get('autorizacion'), id_usuario_operador=id_usuario_operador, datos_formulario=datos,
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
        datos_formulario: Mapping | None = None,
    ) -> int:
        """Entrega directa o desde reserva; devuelve el identificador del préstamo.

        Recibe una operación dentro de una transacción ya abierta. Quien la llama
        confirma o revierte todas las escrituras, incluido el cierre de la reserva.
        Revalida elegibilidad, sanciones, cupo, inventario y política en ambos caminos.
        """
        datos_prestamo = operacion.consultar_datos_para_validar_prestamo(solicitud, reserva_origen)
        if id_usuario_operador is not None:
            cuenta = validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'PRESTAMOS_GESTIONAR')
            if cuenta['dni_persona'] != solicitud.dni_encargado:
                raise Conflicto('La cuenta cambió. Vuelve a iniciar sesión.')
        plan = solicitud.validar_entrega_y_calcular_plazos(datos_prestamo, bienes_reservados)
        formulario = datos_formulario or {}
        plan = [
            replace(detalle, observaciones_entrega=validar_texto(
                formulario.get(f'observacion_entrega_{detalle.id_bien}'), 'Observación de entrega', 255,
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
            fecha_entrega=datos_prestamo.ahora, observaciones=(
                'Salida de la institución según la política de cada bien. ' + solicitud.observaciones
                if reserva_origen is not None else solicitud.observaciones_registro),
            detalles=tuple(DetallePrestamo(
                id_bien=d.id_bien, id_politica=d.id_politica,
                fecha_limite_devolucion=d.fecha_limite_devolucion,
                condicion_entrega=CondicionBien.BUENO, estado_bien=d.estado_anterior,
                observaciones_entrega=d.observaciones_entrega,
            ) for d in plan),
            participantes=tuple(ParticipantePrestamo(dni_persona=d) for d in solicitud.participantes),
        )
        prestamo = operacion.guardar_entrega_prestamo(entidad)
        if autorizacion:
            ServicioAplicacionPrestamo.registrar_uso_autorizacion(operacion, autorizacion, prestamo, 'ACTIVO')
        return prestamo

    def registrar_devolucion(self, identificador, datos, id_usuario_operador):
        detalles = validar_identificadores_seleccionados(datos.get('detalles', []))
        devoluciones = [
            Devolucion(
                id_detalle=d,
                condicion=datos.get(f'condicion_{d}'),
                observacion=datos.get(f'observacion_{d}', ''),
                evaluacion_danio=datos.get(f'evaluacion_danio_{d}'),
            )
            for d in detalles
        ]
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
            prestamo = operacion.consultar_prestamo_operativo_con_bloqueo(validar_entero(identificador))
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            autorizacion = self.validar_autorizacion_de_recepcion_propia(operacion, prestamo, cuenta['dni_persona'],
                                                           datos.get('autorizacion'))
            ahora = operacion.consultar_fecha_actual()
            entidad = Prestamo.desde_diccionario(prestamo)
            recibidos = []
            for devolucion in devoluciones:
                detalle = entidad.obtener_detalle(devolucion.id_detalle)
                recibido = detalle.registrar_devolucion(
                    ahora, devolucion.condicion, cuenta['dni_persona'], devolucion.observacion,
                )
                devolucion.validar_estado_del_bien(detalle.estado_bien)
                recibidos.append((recibido, devolucion))
            for recibido, devolucion in recibidos:
                detalle = entidad.obtener_detalle(recibido.id_detalle)
                evaluacion = devolucion.evaluacion_danio
                if autorizacion and evaluacion is not None:
                    evaluacion = 'SIN_DETERMINAR'
                registrar_sancion_por_retraso(
                    operacion.sanciones, detalle, ahora
                )
                operacion.guardar_devolucion(recibido, devolucion.estado_bien, evaluacion)
                entidad = replace(entidad, detalles=tuple(
                    recibido if d.id_detalle == recibido.id_detalle else d for d in entidad.detalles
                ))
                detalle = recibido
                if evaluacion == 'ATRIBUIBLE':
                    registrar_sancion_por_danio_en_devolucion(
                        operacion.sanciones, detalle, devolucion.observacion, cuenta, ahora,
                    )
                else:
                    regularizar_sancion_tras_devolucion(
                        operacion.sanciones, detalle, devolucion.condicion, cuenta['dni_persona'], ahora,
                    )
            nuevo = entidad.calcular_estado(ahora)
            operacion.guardar_estado_prestamo(
                prestamo, nuevo, cuenta['dni_persona'], f'Recepción de {len(detalles)} bien(es).'
            )
            if autorizacion:
                self.registrar_uso_autorizacion(operacion, autorizacion, prestamo['id_prestamo'], nuevo)

    def registrar_discrepancia_devolucion(self, identificador, id_detalle, motivo, id_usuario_operador):
        nota = validar_texto(motivo, 'Discrepancia observada', 200, True)
        with self.repositorio.transaccion() as op:
            cuenta = validar_permiso(op.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR')
            prestamo = op.consultar_prestamo_operativo_con_bloqueo(validar_entero(identificador))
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
            prestamo = op.consultar_prestamo_operativo_con_bloqueo(identificador)
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            rectificado = Prestamo.desde_diccionario(prestamo).obtener_detalle(id_detalle).rectificar_devolucion()
            detalle = next(fila for fila in prestamo['detalles'] if fila['id_detalle'] == id_detalle)
            self.validar_operador_no_participante_en_prestamo(op, prestamo, cuenta['dni_persona'])
            if op.sanciones.consultar_sancion_por_detalle_prestamo(id_detalle):
                raise Conflicto('La devolución está vinculada a una sanción y requiere revisión del caso.')
            movimiento = op.consultar_ultimo_movimiento_bien(detalle['id_bien'])
            if (not movimiento or movimiento['estado_anterior'] not in ('PRESTADO', 'PERDIDO')
                    or movimiento['estado_nuevo'] != detalle['estado_bien']
                    or movimiento['fecha'] < detalle['fecha_devolucion']
                    or not self._movimiento_corresponde_a_devolucion(movimiento, detalle)):
                raise Conflicto('El bien tiene movimientos posteriores o falta el registro de recepción. Revisa el caso antes de rectificar.')
            op.rectificar_devolucion(detalle, movimiento, nota, cuenta['dni_persona'])
            detalle['fecha_devolucion'] = rectificado.fecha_devolucion
            estado = Prestamo.desde_diccionario(prestamo).calcular_estado(op.consultar_fecha_actual())
            op.guardar_estado_prestamo(prestamo, estado, cuenta['dni_persona'],
                                         f'Rectificación de devolución del detalle #{id_detalle}. {nota}'[:255])

    @staticmethod
    def _movimiento_corresponde_a_devolucion(movimiento, detalle):
        datos = movimiento.get('datos')
        if isinstance(datos, str):
            try:
                datos = json.loads(datos)
            except (TypeError, ValueError):
                return False
        if datos is None:
            datos = {}
        if not isinstance(datos, dict):
            return False
        prestamo = detalle['id_prestamo']
        fecha = detalle['fecha_devolucion'].isoformat()
        if 'evento' in datos:
            return (
                datos['evento'] == EVENTO_DEVOLUCION and datos.get('id_prestamo') == prestamo
                and datos.get('id_detalle') == detalle['id_detalle'] and datos.get('fecha_devolucion') == fecha
            )
        return False

    def registrar_perdida_bien_material(self, identificador, id_detalle, motivo, id_usuario_operador, *, gravedad='GRAVE'):
        motivo = validar_texto(motivo, 'Motivo de pérdida', 255, True)
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
            prestamo = operacion.consultar_prestamo_operativo_con_bloqueo(validar_entero(identificador))
            if prestamo is None:
                raise NoEncontrado('Préstamo inexistente.')
            self.validar_operador_no_participante_en_prestamo(operacion, prestamo, cuenta['dni_persona'])
            detalle = next(
                (d for d in prestamo['detalles'] if d['id_detalle'] == validar_entero(id_detalle)), None
            )
            if detalle is None:
                raise NoEncontrado('El bien no pertenece al préstamo.')
            if (detalle['fecha_devolucion'] is not None or detalle['fecha_regularizacion'] is not None
                    or detalle['estado_bien'] != 'PRESTADO'):
                raise Conflicto('El bien debe estar prestado y pendiente para reportar su pérdida.')
            aplicar_o_reevaluar_sancion(
                operacion.sanciones, detalle, 'PERDIDA', gravedad, motivo,
                cuenta, operacion.consultar_fecha_actual(),
            )
            operacion.registrar_perdida_bien_material(
                prestamo, detalle, cuenta['dni_persona'], motivo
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
                prestamo = operacion.consultar_prestamo_operativo_con_bloqueo(identificador)
                if not prestamo or prestamo['estado'] == 'VENCIDO':
                    continue
                estado = Prestamo.desde_diccionario(prestamo).calcular_estado(operacion.consultar_fecha_actual())
                if estado == 'VENCIDO':
                    operacion.guardar_estado_prestamo(prestamo, estado, documento, 'Vencimiento registrado.')
