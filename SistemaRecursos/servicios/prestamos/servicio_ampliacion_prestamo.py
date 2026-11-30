from dataclasses import replace
from datetime import datetime, timedelta
from typing import Mapping

from dominio.compartido.validacion import Conflicto, NoEncontrado, validar_entero, validar_texto
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_personas_usuarios.persona import validar_elegibilidad_del_solicitante
from dominio.gestion_prestamos.ampliacion_prestamo import (
    EVENTO_AMPLIACION_PLAZO, DatosParaValidarAmpliacion,
)
from dominio.gestion_prestamos.contratos_prestamos import IRepositorioAmpliacionPrestamo
from dominio.gestion_prestamos.prestamo import Prestamo
from dominio.gestion_prestamos.solicitud_ampliacion import (
    SolicitudAmpliacion,
    validar_solicitud_ampliacion_pendiente,
    validar_solicitante_del_prestamo_para_ampliacion,
)
from servicios.prestamos.servicio_prestamo import ServicioAplicacionPrestamo


class ServicioAplicacionAmpliacionPrestamo:
    def __init__(self, repositorio: IRepositorioAmpliacionPrestamo):
        self.repositorio = repositorio

    def ampliar_prestamo(self, id_prestamo: int, id_detalle: int, datos: Mapping[str, str], id_usuario_operador: int) -> datetime:
        id_prestamo, id_detalle = validar_entero(id_prestamo), validar_entero(id_detalle)
        motivo = validar_texto(datos.get('motivo'), 'Motivo', 120)
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
            contexto = self._consultar_ampliacion_directa(operacion, id_prestamo, id_detalle, cuenta['dni_persona'])
            prestamo, nueva = self._validar_y_calcular_nueva_fecha_limite(
                operacion, contexto, datos.get('cantidad'), datos.get('unidad'), datos.get('fecha_limite_anterior'),
            )
            anterior = contexto.detalle.fecha_limite_devolucion
            operacion.guardar_ampliacion_detalle(contexto.detalle.aplicar_ampliacion(nueva), anterior)
            self._registrar_historial_ampliacion(operacion, prestamo, id_detalle, anterior, nueva,
                                                 cuenta['dni_persona'], motivo=motivo)
        return nueva

    def previsualizar_ampliacion_prestamo(self, id_prestamo: int, id_detalle: int,
                                     datos: Mapping[str, str], id_usuario_operador: int) -> datetime:
        id_prestamo, id_detalle = validar_entero(id_prestamo), validar_entero(id_detalle)
        validar_texto(datos.get('motivo'), 'Motivo', 120)
        with self.repositorio.transaccion() as operacion:
            contexto = self._contexto_de_previsualizacion(operacion, id_prestamo, id_detalle, datos, id_usuario_operador)
            _, nueva = self._validar_y_calcular_nueva_fecha_limite(
                operacion, contexto, datos.get('cantidad'), datos.get('unidad'), datos.get('fecha_limite_anterior'),
            )
        return nueva

    def _contexto_de_previsualizacion(self, operacion, id_prestamo, id_detalle, datos, id_usuario_operador):
        cuenta = operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador))
        propia = datos.get('solicitud') == '1' or not cuenta or 'PRESTAMOS_GESTIONAR' not in cuenta['permisos']
        if not propia:
            validar_permiso(cuenta, 'PRESTAMOS_GESTIONAR')
            return self._consultar_ampliacion_directa(operacion, id_prestamo, id_detalle, cuenta['dni_persona'])
        validar_permiso(cuenta, 'PRESTAMOS_PROPIOS_CONSULTAR')
        contexto = operacion.consultar_datos_para_ampliar(id_prestamo, id_detalle)
        if contexto.prestamo is None or contexto.detalle is None:
            raise NoEncontrado('Préstamo inexistente.')
        validar_solicitante_del_prestamo_para_ampliacion(contexto.prestamo.dni_persona, cuenta['dni_persona'])
        if operacion.consultar_solicitud_pendiente_del_detalle(id_detalle) is not None:
            raise Conflicto('Primero debe resolverse la solicitud de ampliación pendiente.')
        return contexto

    def consultar_condiciones_ampliacion(self, id_prestamo, id_detalle, datos, id_usuario_operador):
        id_prestamo, id_detalle = validar_entero(id_prestamo), validar_entero(id_detalle)
        with self.repositorio.transaccion() as operacion:
            contexto = self._contexto_de_previsualizacion(operacion, id_prestamo, id_detalle, datos, id_usuario_operador)
            if contexto.politica is None:
                raise ValueError('No se encontró la política aplicada al bien.')
            duracion = contexto.politica.duracion
            unidad = contexto.politica.unidad_plazo.value
            if unidad == 'HORAS':
                if contexto.horario is None:
                    raise ValueError('No se encontró el horario de atención.')
                duracion = min(duracion, contexto.horario.obtener_cierre_si_hay_atencion(
                    contexto.detalle.fecha_limite_devolucion) - contexto.detalle.fecha_limite_devolucion)
            cantidad = int(duracion // (timedelta(hours=1) if unidad == 'HORAS' else timedelta(days=1)))
            if cantidad < 1:
                raise Conflicto('No queda tiempo adicional disponible antes del cierre de atención.')
            self._validar_y_calcular_nueva_fecha_limite(operacion, contexto, cantidad, unidad,
                                               contexto.detalle.fecha_limite_devolucion)
            return dict(cantidad_maxima=cantidad, unidad=unidad)

    @staticmethod
    def _consultar_contexto_para_operador(operacion, id_prestamo, id_detalle, dni_operador):
        contexto = operacion.consultar_datos_para_ampliar(id_prestamo, id_detalle)
        if contexto.prestamo is None:
            raise NoEncontrado('Préstamo inexistente.')
        if contexto.detalle is None:
            raise NoEncontrado('El detalle no pertenece a este préstamo.')
        ServicioAplicacionPrestamo.validar_operador_no_participante_en_prestamo(
            operacion, {'id_prestamo': id_prestamo, 'dni_persona': contexto.prestamo.dni_persona}, dni_operador,
        )
        return contexto

    def _consultar_ampliacion_directa(self, operacion, id_prestamo, id_detalle, dni_operador):
        contexto = self._consultar_contexto_para_operador(operacion, id_prestamo, id_detalle, dni_operador)
        if operacion.consultar_solicitud_pendiente_del_detalle(id_detalle) is not None:
            raise Conflicto('Primero debe resolverse la solicitud de ampliación pendiente.')
        return contexto

    # Solicitudes del usuario (AMP-01)

    def solicitar_ampliacion(self, id_prestamo: int, id_detalle: int, datos: Mapping[str, str], id_usuario_operador: int) -> int:
        id_prestamo, id_detalle = validar_entero(id_prestamo), validar_entero(id_detalle)
        solicitud = SolicitudAmpliacion(
            cantidad=datos.get('cantidad'), unidad=datos.get('unidad'), motivo=datos.get('motivo')
        )
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_PROPIOS_CONSULTAR'
            )
            contexto = operacion.consultar_datos_para_ampliar(id_prestamo, id_detalle)
            if contexto.prestamo is None or contexto.detalle is None:
                raise NoEncontrado('Préstamo inexistente.')
            validar_solicitante_del_prestamo_para_ampliacion(contexto.prestamo.dni_persona, cuenta['dni_persona'])
            if operacion.consultar_solicitud_pendiente_del_detalle(id_detalle) is not None:
                raise Conflicto('Primero debe resolverse la solicitud de ampliación pendiente.')
            fecha_anterior = contexto.detalle.fecha_limite_devolucion
            # Se revisa ahora contra la política para no registrar pedidos imposibles.
            prestamo, _ = self._validar_y_calcular_nueva_fecha_limite(
                operacion,
                contexto,
                solicitud.cantidad, solicitud.unidad, fecha_anterior,
            )
            solicitud = replace(solicitud, id_prestamo=id_prestamo, id_detalle=id_detalle,
                                dni_solicitante=cuenta['dni_persona'],
                                fecha_solicitud=operacion.consultar_fecha_actual(),
                                fecha_limite_anterior=fecha_anterior)
            identificador = operacion.registrar_solicitud_ampliacion(solicitud)
            operacion.registrar_historial_estado(
                'PRESTAMO', id_prestamo, prestamo.estado, prestamo.estado,
                cuenta['dni_persona'],
                f'Solicitud de ampliación #{identificador} para el detalle #{id_detalle}: '
                f'{solicitud.motivo}'[:255],
            )
        return identificador

    def aprobar_solicitud_ampliacion(self, identificador: int, datos: Mapping[str, str], id_usuario_operador: int) -> datetime:
        identificador = validar_entero(identificador)
        observacion = validar_texto(datos.get('observacion'), 'Observación', 255)
        nueva = None
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
            solicitud, contexto = self._consultar_solicitud_para_resolver(
                operacion, identificador, cuenta['dni_persona'],
            )
            if not operacion.rechazar_pendiente_del_detalle(solicitud.id_detalle):
                prestamo, nueva = self._validar_y_calcular_nueva_fecha_limite(
                    operacion, contexto, solicitud.cantidad, solicitud.unidad, solicitud.fecha_limite_anterior,
                )
                operacion.guardar_ampliacion_detalle(
                    contexto.detalle.aplicar_ampliacion(nueva), solicitud.fecha_limite_anterior,
                )
                operacion.resolver_solicitud_ampliacion(
                    solicitud.aprobar(nueva, operacion.consultar_fecha_actual(), cuenta['dni_persona'], observacion or None),
                )
                self._registrar_historial_ampliacion(
                    operacion, prestamo, solicitud.id_detalle, solicitud.fecha_limite_anterior,
                    nueva, cuenta['dni_persona'], id_solicitud=identificador,
                )
        if nueva is None:
            raise Conflicto('La solicitud fue rechazada automáticamente. Recarga la lista.')
        return nueva

    @staticmethod
    def _registrar_historial_ampliacion(
        operacion: IRepositorioAmpliacionPrestamo, prestamo: Prestamo,
        id_detalle: int, anterior: datetime, nueva_fecha: datetime, dni_operador: str,
        *, id_solicitud: int | None = None, motivo: str = '',
    ) -> None:
        observacion = f'Detalle #{id_detalle}: {anterior} UTC → {nueva_fecha} UTC'
        datos: dict[str, object] = dict(evento=EVENTO_AMPLIACION_PLAZO, id_detalle=id_detalle,
                                       fecha_limite_anterior=anterior.isoformat(), fecha_limite_nueva=nueva_fecha.isoformat())
        if id_solicitud is not None:
            observacion = f'Solicitud de ampliación #{id_solicitud} aprobada. {observacion}'
            datos['id_solicitud'] = id_solicitud
        else:
            observacion = f'{observacion}. {motivo}'
        operacion.registrar_historial_estado(
            'PRESTAMO', prestamo.id_prestamo, prestamo.estado, prestamo.estado, dni_operador, observacion, datos=datos,
        )

    def rechazar_solicitud_ampliacion(self, identificador: int, datos: Mapping[str, str], id_usuario_operador: int) -> None:
        identificador = validar_entero(identificador)
        observacion = validar_texto(datos.get('observacion'), 'Motivo del rechazo', 255, True)
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'PRESTAMOS_GESTIONAR'
            )
            solicitud, _ = self._consultar_solicitud_para_resolver(
                operacion, identificador, cuenta['dni_persona'],
            )
            operacion.resolver_solicitud_ampliacion(
                solicitud.rechazar(operacion.consultar_fecha_actual(), observacion, cuenta['dni_persona'])
            )
            operacion.registrar_historial_estado(
                'PRESTAMO', solicitud.id_prestamo, None, 'SOLICITUD_RECHAZADA',
                cuenta['dni_persona'], f'Solicitud de ampliación #{identificador} rechazada: {observacion}'[:255],
                datos=dict(id_solicitud=identificador, id_detalle=solicitud.id_detalle),
            )

    def _consultar_solicitud_para_resolver(self, operacion, identificador, dni_operador):
        solicitud = validar_solicitud_ampliacion_pendiente(operacion.consultar_solicitud_ampliacion(identificador))
        contexto = self._consultar_contexto_para_operador(
            operacion, solicitud.id_prestamo, solicitud.id_detalle, dni_operador,
        )
        solicitud = validar_solicitud_ampliacion_pendiente(
            operacion.consultar_solicitud_ampliacion(identificador, bloquear=True),
        )
        return solicitud, contexto

    def consultar_solicitudes_ampliacion(self, estado='PENDIENTE', *, prestamo=None, dni_operador=None):
        if prestamo is not None:
            prestamo = validar_entero(prestamo)
        solicitudes = self.repositorio.consultar_solicitudes_ampliacion(
            estado=estado or None, prestamo=prestamo, dni_operador=dni_operador,
        )
        for solicitud in solicitudes:
            if solicitud['estado'] != 'PENDIENTE':
                continue
            try:
                with self.repositorio.transaccion() as operacion:
                    contexto = operacion.consultar_datos_para_ampliar(solicitud['id_prestamo'], solicitud['id_detalle'])
                    _, nueva = self._validar_y_calcular_nueva_fecha_limite(
                        operacion, contexto, solicitud['cantidad'], solicitud['unidad'], solicitud['fecha_limite_anterior'])
                    solicitud['fecha_limite_estimada'] = nueva
            except ValueError as error:
                solicitud['impedimento'] = str(error)
        return solicitudes

    def contar_solicitudes_ampliacion_pendientes(self) -> int:
        return self.repositorio.contar_solicitudes_ampliacion_pendientes()

    def rechazar_solicitudes_improcedentes(self, prestamo: int | None = None) -> int:
        rechazadas = 0
        for detalle in self.repositorio.consultar_detalles_con_solicitudes_improcedentes(prestamo):
            with self.repositorio.transaccion() as operacion:
                rechazadas += operacion.rechazar_pendiente_del_detalle(detalle)
        return rechazadas

    @staticmethod
    def _validar_y_calcular_nueva_fecha_limite(operacion: IRepositorioAmpliacionPrestamo, contexto: DatosParaValidarAmpliacion,
                            cantidad, unidad, fecha_anterior) -> tuple[Prestamo, datetime]:
        prestamo, detalle = contexto.prestamo, contexto.detalle
        if prestamo is None:
            raise NoEncontrado('Préstamo inexistente.')
        if detalle is None:
            raise NoEncontrado('El detalle no pertenece a este préstamo.')
        if contexto.politica is None:
            raise ValueError('No se encontró la política aplicada al bien.')
        nueva = detalle.calcular_nueva_fecha_limite_devolucion(
            cantidad, unidad, fecha_anterior,
            operacion.consultar_fecha_actual(),
            contexto.politica,
            contexto.horario,
        )
        restricciones = operacion.consultar_restricciones_ampliacion(prestamo, detalle.id_recurso)
        for persona in restricciones.personas:
            validar_elegibilidad_del_solicitante(persona)
        if restricciones.sancion:
            raise Conflicto('El solicitante o un participante tiene una sanción activa.')
        if restricciones.reservas_sin_bien:
            raise Conflicto('Hay reservas vigentes de este recurso sin otro bien disponible.')
        return prestamo, nueva
