"""Solicitudes de ampliación hechas por el usuario y revisadas por el encargado (AMP-01).

La ampliación directa del encargado sigue existiendo; la solicitud solo agrega el paso
de pedirla con un motivo. Al aprobar se aplican las reglas de DetallePrestamo.
"""

from dataclasses import dataclass, replace
from datetime import datetime

from dominio.compartido.codigos import Codigo
from dominio.compartido.validacion import Conflicto, NoEncontrado, validar_entero, validar_texto
from dominio.gestion_control.politica_prestamo import UnidadPlazo
from dominio.gestion_prestamos.prestamo import DetallePrestamo
from dominio.gestion_recursos.bien_material import EstadoBien

class EstadoSolicitudAmpliacion(Codigo):
    PENDIENTE = 'PENDIENTE'
    APROBADA = 'APROBADA'
    RECHAZADA = 'RECHAZADA'


@dataclass(frozen=True, kw_only=True)
class SolicitudAmpliacion:
    cantidad: int
    unidad: UnidadPlazo
    motivo: str
    id_solicitud: int | None = None
    id_prestamo: int | None = None
    id_detalle: int | None = None
    dni_solicitante: str | None = None
    fecha_solicitud: datetime | None = None
    fecha_limite_anterior: datetime | None = None
    estado: EstadoSolicitudAmpliacion = EstadoSolicitudAmpliacion.PENDIENTE
    fecha_resolucion: datetime | None = None
    dni_resolucion: str | None = None
    fecha_limite_nueva: datetime | None = None
    observacion_resolucion: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, 'cantidad', validar_entero(self.cantidad, 'Tiempo adicional', maximo=87600))
        if self.unidad not in tuple(UnidadPlazo):
            raise ValueError('Selecciona horas o días.')
        object.__setattr__(self, 'unidad', UnidadPlazo(self.unidad))
        object.__setattr__(self, 'motivo', validar_texto(self.motivo, 'Motivo de la solicitud', 255, True))
        object.__setattr__(self, 'estado', EstadoSolicitudAmpliacion(self.estado))

    @classmethod
    def desde_diccionario(cls, fila: dict) -> 'SolicitudAmpliacion':
        return cls(**{k: fila[k] for k in cls.__dataclass_fields__ if k in fila})

    def validar_pendiente(self) -> None:
        if self.estado != EstadoSolicitudAmpliacion.PENDIENTE:
            raise Conflicto('La solicitud ya fue resuelta. Recarga la lista.')

    def aprobar(
        self, nueva_fecha: datetime, ahora: datetime, documento: str, observacion: str | None = None,
    ) -> 'SolicitudAmpliacion':
        self.validar_pendiente()
        return replace(self, estado=EstadoSolicitudAmpliacion.APROBADA, fecha_resolucion=ahora,
                       dni_resolucion=documento, fecha_limite_nueva=nueva_fecha, observacion_resolucion=observacion)

    def rechazar(self, ahora: datetime, motivo: str, documento: str | None = None) -> 'SolicitudAmpliacion':
        self.validar_pendiente()
        motivo = validar_texto(motivo, 'Motivo del rechazo', 255, True)
        return replace(self, estado=EstadoSolicitudAmpliacion.RECHAZADA, fecha_resolucion=ahora,
                       dni_resolucion=documento, observacion_resolucion=motivo)

    def causa_de_rechazo(self, detalle: DetallePrestamo, ahora: datetime) -> str | None:
        if self.estado != EstadoSolicitudAmpliacion.PENDIENTE:
            return None
        if detalle.fecha_devolucion is not None:
            return 'El bien ya fue devuelto.'
        if detalle.fecha_regularizacion is not None:
            return 'El detalle fue regularizado.'
        if detalle.estado_bien == EstadoBien.PERDIDO:
            return 'Se confirmó la pérdida del bien.'
        if detalle.ampliado:
            return 'El detalle ya recibió una ampliación directa.'
        if detalle.fecha_limite_devolucion <= ahora:
            return 'Solicitud no aceptada antes del vencimiento.'
        return None


def validar_solicitud_ampliacion_pendiente(fila: dict | None) -> SolicitudAmpliacion:
    if fila is None:
        raise NoEncontrado('Solicitud inexistente.')
    solicitud = SolicitudAmpliacion.desde_diccionario(fila)
    solicitud.validar_pendiente()
    return solicitud


def validar_solicitante_del_prestamo_para_ampliacion(dni_solicitante: str, dni_operador: str) -> None:
    if dni_solicitante != dni_operador:
        raise PermissionError('Solo el solicitante del préstamo puede pedir una ampliación.')
