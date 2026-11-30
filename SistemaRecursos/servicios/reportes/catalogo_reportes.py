"""Campos de datos y filtros admitidos por los reportes."""

from dataclasses import dataclass

from dominio.gestion_control.sancion import ESTADOS_SANCION
from dominio.gestion_personas_usuarios.persona import ESTADOS_PERSONA, TIPOS_PERSONA
from dominio.gestion_recursos.bien_material import ESTADOS_BIEN
from dominio.gestion_prestamos.reserva import ESTADOS_RESERVA
from dominio.gestion_prestamos.prestamo import ESTADOS_PRESTAMO


@dataclass(frozen=True)
class CampoReporte:
    nombre: str
    etiqueta: str


@dataclass(frozen=True)
class DefinicionReporte:
    titulo: str
    descripcion: str
    filtros: tuple[str, ...]
    columnas: tuple[CampoReporte, ...]
    fecha: str = ''
    estados: tuple[str, ...] = ()
    etiqueta_estado: str = 'Estado'
    busqueda: str = 'Persona, DNI, participante, recurso o inventario'


FILTROS_BIENES = ('desde', 'hasta', 'id_categoria', 'q')
FILTROS_PRESTAMO = (*FILTROS_BIENES, 'tipo_prestamo', 'tipo_persona')
TIPOS_EVENTO = ('DANADO', 'PERDIDO')
OPCIONES_FILTROS = {
    'tipo_prestamo': ('INDIVIDUAL', 'GRUPAL'),
    'tipo_persona': TIPOS_PERSONA,
    'cumplimiento': ('A_TIEMPO', 'TARDIA'),
}

REPORTES = {
    'prestamos': DefinicionReporte(
        titulo='Préstamos',
        descripcion='Entregas del periodo y situación de cada bien. Cada bien ocupa una fila. El filtro de estado corresponde al préstamo completo.',
        fecha='entrega',
        filtros=(*FILTROS_PRESTAMO, 'estado'),
        estados=tuple(ESTADOS_PRESTAMO),
        etiqueta_estado='Estado del préstamo',
        columnas=(
            CampoReporte('id_prestamo', 'Préstamo'),
            CampoReporte('dni_persona', 'DNI'),
            CampoReporte('solicitante', 'Solicitante y participantes'),
            CampoReporte('tipo_prestamo', 'Tipo de préstamo'),
            CampoReporte('fecha_entrega', 'Fecha de entrega'),
            CampoReporte('codigo_inventario', 'Código de inventario'),
            CampoReporte('recurso', 'Recurso'),
            CampoReporte('categoria', 'Categoría'),
            CampoReporte('fecha_limite_devolucion', 'Fecha límite de devolución'),
            CampoReporte('fecha_devolucion', 'Fecha de devolución'),
            CampoReporte('situacion', 'Situación del bien'),
            CampoReporte('participantes_adicionales', 'Otros participantes'),
        ),
    ),
    'devoluciones': DefinicionReporte(
        titulo='Devoluciones y cumplimiento',
        descripcion='Devoluciones a tiempo y fuera de plazo, según la fecha límite vigente de cada bien.',
        fecha='devolución',
        filtros=(*FILTROS_BIENES, 'cumplimiento'),
        columnas=(
            CampoReporte('id_prestamo', 'Préstamo'),
            CampoReporte('dni_persona', 'DNI'),
            CampoReporte('solicitante', 'Solicitante y participantes'),
            CampoReporte('tipo_prestamo', 'Tipo de préstamo'),
            CampoReporte('codigo_inventario', 'Código de inventario'),
            CampoReporte('recurso', 'Recurso'),
            CampoReporte('categoria', 'Categoría'),
            CampoReporte('fecha_entrega', 'Fecha de entrega'),
            CampoReporte('fecha_limite_devolucion', 'Fecha límite de devolución'),
            CampoReporte('fecha_devolucion', 'Fecha de devolución'),
            CampoReporte('condicion_devolucion', 'Condición de devolución'),
            CampoReporte('evaluacion_danio', 'Evaluación del daño'),
            CampoReporte('observaciones_devolucion', 'Observación de devolución'),
            CampoReporte('cumplimiento', 'Cumplimiento'),
            CampoReporte('retraso_minutos', 'Retraso'),
            CampoReporte('participantes_adicionales', 'Otros participantes'),
        ),
    ),
    'vencidos': DefinicionReporte(
        titulo='Bienes vencidos',
        descripcion='Bienes pendientes de devolución cuyo plazo venció. Retraso en minutos completos al consultar.',
        fecha='vencimiento',
        filtros=FILTROS_BIENES,
        columnas=(
            CampoReporte('id_prestamo', 'Préstamo'),
            CampoReporte('dni_persona', 'DNI'),
            CampoReporte('solicitante', 'Solicitante'),
            CampoReporte('codigo_inventario', 'Código de inventario'),
            CampoReporte('recurso', 'Recurso'),
            CampoReporte('fecha_entrega', 'Fecha de entrega'),
            CampoReporte('fecha_limite_devolucion', 'Fecha límite de devolución'),
            CampoReporte('retraso_minutos', 'Retraso'),
        ),
    ),
    'inventario': DefinicionReporte(
        titulo='Inventario',
        descripcion='Estado actual del inventario al momento de la consulta.',
        filtros=('estado', 'id_categoria', 'ubicacion', 'q'),
        estados=ESTADOS_BIEN,
        etiqueta_estado='Estado actual del bien',
        busqueda='Recurso, inventario, identificador, marca, modelo o serie',
        columnas=(
            CampoReporte('id_bien', 'Identificador'),
            CampoReporte('codigo_inventario', 'Código de inventario'),
            CampoReporte('identificador_sistema', 'Identificador del sistema'),
            CampoReporte('recurso', 'Recurso'),
            CampoReporte('categoria', 'Categoría'),
            CampoReporte('marca', 'Marca'),
            CampoReporte('modelo', 'Modelo'),
            CampoReporte('numero_serie', 'Número de serie'),
            CampoReporte('estado', 'Estado'),
            CampoReporte('ubicacion', 'Ubicación'),
            CampoReporte('fecha_adquisicion', 'Fecha de adquisición'),
            CampoReporte('fecha_registro', 'Fecha de registro'),
        ),
    ),
    'reservas': DefinicionReporte(
        titulo='Reservas',
        descripcion='Cada unidad solicitada ocupa una fila. El tipo de solicitante corresponde al solicitante de la reserva.',
        fecha='solicitud',
        filtros=('desde', 'hasta', 'estado', 'tipo_persona', 'id_categoria', 'q'),
        estados=ESTADOS_RESERVA,
        busqueda='DNI o nombre de solicitante o participante, o recurso',
        columnas=(
            CampoReporte('id_reserva', 'Reserva'),
            CampoReporte('dni_persona', 'DNI'),
            CampoReporte('solicitante', 'Solicitante'),
            CampoReporte('recurso', 'Recurso'),
            CampoReporte('categoria', 'Categoría'),
            CampoReporte('fecha_solicitud', 'Fecha de solicitud'),
            CampoReporte('fecha_requerida', 'Fecha requerida de retiro'),
            CampoReporte('estado', 'Estado actual'),
            CampoReporte('fecha_limite_vencimiento', 'Vencimiento de la reserva'),
        ),
    ),
    'sanciones': DefinicionReporte(
        titulo='Sanciones',
        descripcion='Sanciones aplicadas durante el periodo. Las automáticas se fechan con el vencimiento que las originó.',
        fecha='fecha de sanción',
        filtros=(*FILTROS_BIENES, 'estado'),
        estados=ESTADOS_SANCION,
        columnas=(
            CampoReporte('id_sancion', 'Sanción'),
            CampoReporte('gravedad', 'Gravedad'),
            CampoReporte('fecha_fin', 'Fecha de finalización'),
            CampoReporte('fecha_regularizacion', 'Fecha de regularización'),
            CampoReporte('tipo_regularizacion', 'Tipo de regularización'),
            CampoReporte('id_prestamo', 'Préstamo'),
            CampoReporte('dni_persona', 'DNI'),
            CampoReporte('solicitante', 'Solicitante y participantes'),
            CampoReporte('tipo_prestamo', 'Tipo de préstamo'),
            CampoReporte('codigo_inventario', 'Código de inventario'),
            CampoReporte('recurso', 'Recurso'),
            CampoReporte('categoria', 'Categoría'),
            CampoReporte('fecha', 'Fecha de sanción'),
            CampoReporte('causa', 'Causa'),
            CampoReporte('motivo', 'Motivo'),
            CampoReporte('estado', 'Estado actual'),
            CampoReporte('fecha_cierre', 'Fecha de cierre'),
            CampoReporte('justificacion_cierre', 'Justificación'),
            CampoReporte('participantes_adicionales', 'Otros participantes'),
        ),
    ),
    'danos_perdidas': DefinicionReporte(
        titulo='Daños y pérdidas',
        descripcion='Eventos del historial de bienes, incluidos los recuperados después. Registrado por identifica al operador que anotó el evento, no atribuye responsabilidad por el daño o pérdida.',
        fecha='evento',
        filtros=('desde', 'hasta', 'estado', 'id_categoria', 'q'),
        estados=TIPOS_EVENTO,
        etiqueta_estado='Tipo de evento',
        busqueda='Recurso, código de inventario, operador o descripción',
        columnas=(
            CampoReporte('id_historial_estado', 'Evento'),
            CampoReporte('fecha', 'Fecha del evento'),
            CampoReporte('id_bien', 'Identificador del bien'),
            CampoReporte('codigo_inventario', 'Código de inventario'),
            CampoReporte('recurso', 'Recurso'),
            CampoReporte('categoria', 'Categoría'),
            CampoReporte('tipo_evento', 'Evento'),
            CampoReporte('estado_actual', 'Estado actual del bien'),
            CampoReporte('dni_registrador', 'DNI de quien registró'),
            CampoReporte('registrado_por', 'Registrado por'),
            CampoReporte('observacion', 'Observación'),
        ),
    ),
    'personas': DefinicionReporte(
        titulo='Personas',
        descripcion='Personas registradas, con o sin cuenta. Cada persona ocupa una fila.',
        filtros=('tipo_persona', 'estado', 'q'),
        estados=ESTADOS_PERSONA,
        etiqueta_estado='Estado de la persona',
        busqueda='DNI, nombres, apellidos o correo',
        columnas=(
            CampoReporte('dni', 'DNI'),
            CampoReporte('nombres', 'Nombres'),
            CampoReporte('apellidos', 'Apellidos'),
            CampoReporte('tipo_persona', 'Tipo de persona'),
            CampoReporte('telefono', 'Teléfono'),
            CampoReporte('correo', 'Correo'),
            CampoReporte('estado', 'Estado'),
        ),
    ),
}

# La cronología comparte sus columnas en pantalla, CSV y PDF.
COLUMNAS_HISTORIAL = tuple(CampoReporte(nombre, etiqueta) for nombre, etiqueta in (
    ('fecha', 'Fecha'), ('evento', 'Evento'), ('referencia', 'Referencia'), ('intervencion', 'Intervención'),
    ('id_prestamo', 'Préstamo'), ('dni_persona', 'DNI del solicitante'),
    ('solicitante', 'Solicitante'), ('tipo_prestamo', 'Tipo de préstamo'),
    ('participantes_adicionales', 'Otros participantes'), ('codigo_inventario', 'Código de inventario'),
    ('recurso', 'Recurso'), ('registrado_por', 'Registrado por'),
    ('dni_registrador', 'DNI de quien registró'),
    ('estado_anterior', 'Estado anterior'), ('estado_nuevo', 'Estado nuevo'),
    ('entidad_estado', 'Estado correspondiente a'),
    ('transicion', 'Cambio de estado'), ('estado_prestamo_actual', 'Estado actual del préstamo'),
    ('fecha_entrega', 'Fecha de entrega'), ('fecha_limite_devolucion', 'Fecha límite de devolución'),
    ('fecha_devolucion', 'Fecha de devolución'), ('entregado_por', 'Entregado por'),
    ('recibido_por', 'Recibido por'),
    ('condicion_entrega', 'Condición de entrega'),
    ('condicion_devolucion', 'Condición de devolución'), ('observacion', 'Observación'),
))
REPORTES.update({
    'historial_bien': DefinicionReporte(
        titulo='Historial por bien',
        descripcion='Préstamos y eventos de un bien material.',
        filtros=('codigo_inventario', 'q'), columnas=COLUMNAS_HISTORIAL,
    ),
    'historial_persona': DefinicionReporte(
        titulo='Historial por persona',
        descripcion='Obligaciones personales y actividades administrativas, indicando la intervención en cada evento.',
        filtros=('dni_persona', 'q'), columnas=COLUMNAS_HISTORIAL,
    ),
})
