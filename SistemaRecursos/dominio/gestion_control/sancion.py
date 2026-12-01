"""Reglas de sanciones; no conocen HTTP, SQL ni el reloj del sistema."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Literal, TypedDict

from dominio.compartido.codigos import Codigo
from dominio.compartido.validacion import Conflicto, LIMA, validar_entero, validar_texto
from dominio.gestion_prestamos.prestamo import DetallePrestamo
from dominio.gestion_recursos.bien_material import CondicionBien, EstadoBien

if TYPE_CHECKING:
    from dominio.gestion_prestamos.prestamo import PlazoDetallePrestamo, Prestamo

class CausaSancion(Codigo):
    RETRASO = 'RETRASO'
    DANIO = 'DANIO'
    PERDIDA = 'PERDIDA'
    SALIDA_NO_AUTORIZADA = 'SALIDA_NO_AUTORIZADA'
    CUSTODIA = 'CUSTODIA'


class GravedadSancion(Codigo):
    LEVE = 'LEVE'
    GRAVE = 'GRAVE'
    MUY_GRAVE = 'MUY_GRAVE'


class TipoRegularizacionSancion(Codigo):
    DEVOLUCION = 'DEVOLUCION'
    RECUPERACION = 'RECUPERACION'
    REPARACION = 'REPARACION'
    REPOSICION = 'REPOSICION'
    VERIFICACION = 'VERIFICACION'


GRAVEDADES = tuple(GravedadSancion)
GRAVEDADES_DE_EVALUACION = (GravedadSancion.GRAVE, GravedadSancion.MUY_GRAVE)
CAUSAS_GRAVES = ('DANIO', 'PERDIDA', 'SALIDA_NO_AUTORIZADA', 'CUSTODIA')
REGULARIZACIONES_POR_RECEPCION = ('RECUPERACION', 'REPOSICION')
_FORMAS_DE_REGULARIZACION = {
    'PERDIDA': ('RECUPERACION', 'REPOSICION'),
    'DANIO': ('REPARACION', 'REPOSICION'),
    'SALIDA_NO_AUTORIZADA': ('VERIFICACION',),
    'CUSTODIA': ('VERIFICACION',),
    'RETRASO': ('DEVOLUCION',),
}


class EstadoSancion(Codigo):
    ACTIVA = 'ACTIVA'
    CUMPLIDA = 'CUMPLIDA'
    LEVANTADA = 'LEVANTADA'
    ANULADA = 'ANULADA'


ESTADOS_SANCION = tuple(EstadoSancion)


class VigenciaSancion(TypedDict, total=False):
    estado: str
    gravedad: str
    fecha_fin: datetime | None
    fecha_regularizacion: datetime | None


@dataclass(frozen=True)
class FaltaAutomatica:
    causa: CausaSancion
    gravedad: Literal['LEVE', 'GRAVE']
    motivo: str
    inicio: datetime


def calcular_falta_por_retraso(detalle: PlazoDetallePrestamo, ahora: datetime) -> FaltaAutomatica | None:
    if not DetallePrestamo.desde_diccionario(detalle).hay_retraso(ahora):
        return None
    return FaltaAutomatica(CausaSancion.RETRASO, 'LEVE', 'Devolución fuera de plazo', detalle['fecha_limite_devolucion'])


def evaluar_danio_nuevo(
    sancion: Sancion | None, observacion: str, ahora: datetime,
) -> FaltaAutomatica | Literal['CONSERVAR_GRAVEDAD_Y_PLAZO'] | None:
    if sancion is not None:
        if sancion.estado != EstadoSancion.ACTIVA and sancion.causa == CausaSancion.DANIO:
            return None
        if sancion.estado == EstadoSancion.ACTIVA and sancion.gravedad != GravedadSancion.LEVE:
            return 'CONSERVAR_GRAVEDAD_Y_PLAZO'
    return FaltaAutomatica(CausaSancion.DANIO, 'GRAVE', observacion, ahora)


def calcular_regularizacion_por_devolucion(
    sancion: Sancion, condicion: str,
) -> Literal['DEVOLUCION', 'RECUPERACION'] | None:
    if sancion.estado != EstadoSancion.ACTIVA or sancion.esta_regularizada():
        return None
    if sancion.causa == CausaSancion.RETRASO:
        return 'DEVOLUCION'
    if sancion.causa == CausaSancion.PERDIDA and condicion == CondicionBien.BUENO:
        return 'RECUPERACION'
    return None


@dataclass(frozen=True, kw_only=True)
class ConfiguracionSanciones:
    dias_leve: int = 14
    dias_grave: int = 180
    dias_espera_perdida: int = 7

    def __post_init__(self):
        for campo, maximo, minimo in (
            ('dias_leve', 3650, 1), ('dias_grave', 3650, 1),
            ('dias_espera_perdida', 365, 1),
        ):
            object.__setattr__(self, campo, validar_entero(
                getattr(self, campo), campo.replace('_', ' ').capitalize(),
                minimo=minimo, maximo=maximo,
            ))

    @classmethod
    def desde_diccionario(cls, datos):
        return cls(**{k: datos[k] for k in cls.__dataclass_fields__ if k in datos})

    def a_diccionario(self):
        return asdict(self)

    def calcular_periodo_por_gravedad(self, gravedad, inicio):
        if gravedad not in GRAVEDADES:
            raise ValueError('Gravedad de sanción inválida.')
        dias = self.dias_leve if gravedad == 'LEVE' else self.dias_grave
        return dict(
            gravedad=gravedad, fecha_inicio_nivel=inicio,
            fecha_fin=None if gravedad == 'MUY_GRAVE' else inicio + timedelta(days=dias),
        )

    def calcular_fecha_revision_por_perdida(self, inicio):
        return inicio + timedelta(days=self.dias_leve + self.dias_espera_perdida)


@dataclass(frozen=True, kw_only=True)
class Sancion:
    id_detalle: int
    causa: CausaSancion
    gravedad: GravedadSancion
    motivo: str
    fecha: datetime
    configuracion: ConfiguracionSanciones
    id_sancion: int | None = None
    estado: EstadoSancion = EstadoSancion.ACTIVA
    fecha_inicio_nivel: datetime | None = None
    fecha_fin: datetime | None = None
    fecha_revision: datetime | None = None
    fecha_regularizacion: datetime | None = None
    tipo_regularizacion: TipoRegularizacionSancion | None = None
    dni_regularizacion: str | None = None
    observacion_regularizacion: str | None = None
    id_bien_reposicion: int | None = None
    fecha_recuperacion_original: datetime | None = None
    fecha_cierre: datetime | None = None
    dni_cierre: str | None = None
    justificacion_cierre: str | None = None

    @classmethod
    def desde_diccionario(cls, fila: dict) -> Sancion:
        valores = {campo.name: fila[campo.name] for campo in fields(cls)
                   if campo.name in fila and campo.name != 'configuracion'}
        valores.update(causa=CausaSancion(fila['causa']), gravedad=GravedadSancion(fila['gravedad']),
                       estado=EstadoSancion(fila['estado']))
        if fila.get('tipo_regularizacion'):
            valores['tipo_regularizacion'] = TipoRegularizacionSancion(fila['tipo_regularizacion'])
        return cls(**valores, configuracion=ConfiguracionSanciones.desde_diccionario(fila))

    @classmethod
    def crear(cls, detalle, causa, gravedad, motivo, inicio, configuracion) -> Sancion:
        gravedad = GravedadSancion(gravedad)
        return cls(id_detalle=detalle, causa=CausaSancion(causa), motivo=motivo, fecha=inicio,
                   configuracion=configuracion, fecha_revision=configuracion.calcular_fecha_revision_por_perdida(inicio),
                   **configuracion.calcular_periodo_por_gravedad(gravedad, inicio))

    def esta_regularizada(self) -> bool:
        return self.fecha_regularizacion is not None

    def esta_activa(self) -> bool:
        return self.estado == EstadoSancion.ACTIVA

    def puede_cumplirse(self, ahora: datetime) -> bool:
        return (self.esta_activa() and self.gravedad != GravedadSancion.MUY_GRAVE
                and self.fecha_fin is not None and self.fecha_fin <= ahora and self.esta_regularizada())

    def validar_sancion_activa_para_reevaluar(self) -> None:
        if not self.esta_activa():
            raise Conflicto('La sanción ya está cerrada y no puede volver a evaluarse.')

    def impedimento_para_reevaluar(self, gravedad, causa, *, por_recepcion=False) -> str | None:
        if GRAVEDADES.index(gravedad) < GRAVEDADES.index(self.gravedad):
            return 'No se puede reducir la gravedad de una sanción.'
        if self.gravedad == gravedad and self.causa == causa and not por_recepcion:
            return 'Este hecho ya está sancionado; no se reinicia su plazo.'
        if (causa != self.causa or por_recepcion) and self.tipo_regularizacion == TipoRegularizacionSancion.REPOSICION:
            return 'La reevaluación no puede invalidar una reposición ya aceptada.'
        return None

    def evaluar(self, gravedad, causa, motivo, ahora, *, por_recepcion=False) -> Sancion:
        gravedad, causa = GravedadSancion(gravedad), CausaSancion(causa)
        self.validar_sancion_activa_para_reevaluar()
        if impedimento := self.impedimento_para_reevaluar(gravedad, causa, por_recepcion=por_recepcion):
            raise Conflicto(impedimento)
        cambios = dict(causa=causa, motivo=motivo)
        if causa != self.causa or por_recepcion:
            cambios.update(fecha_regularizacion=None, tipo_regularizacion=None, dni_regularizacion=None,
                           observacion_regularizacion=None, id_bien_reposicion=None)
        if gravedad != self.gravedad:
            cambios.update(self.configuracion.calcular_periodo_por_gravedad(gravedad, ahora))
        return replace(self, **cambios)

    def formas_de_regularizacion(self, *, manual=False) -> tuple[str, ...]:
        if not self.esta_activa() or self.esta_regularizada() or (manual and self.causa == CausaSancion.RETRASO):
            return ()
        return _FORMAS_DE_REGULARIZACION[self.causa]

    def validar_regularizacion(self, tipo, *, manual=False) -> None:
        if not self.esta_activa() or self.esta_regularizada():
            raise Conflicto('El incidente ya fue regularizado o la sanción ya no está activa.')
        if tipo not in self.formas_de_regularizacion(manual=manual):
            raise ValueError('La forma de regularización no corresponde a la causa del incidente.')

    def regularizar(self, tipo, observacion, dni_operador, ahora, id_bien_reposicion=None) -> Sancion:
        self.validar_regularizacion(tipo)
        return replace(self, tipo_regularizacion=TipoRegularizacionSancion(tipo), fecha_regularizacion=ahora,
                       dni_regularizacion=dni_operador, observacion_regularizacion=observacion,
                       id_bien_reposicion=id_bien_reposicion)

    def impedimento_para_levantar(self) -> str | None:
        if not self.esta_activa():
            return 'La sanción ya no está activa.'
        if not self.esta_regularizada():
            return 'Primero debe aceptarse la devolución, reparación o reposición.'
        return None

    def levantamiento_requiere_administrador(self) -> bool:
        return self.gravedad != GravedadSancion.LEVE

    def puede_anularse(self) -> bool:
        return self.estado != EstadoSancion.ANULADA

    def permite_recuperar_original_repuesto(self, estado_bien: str) -> bool:
        return (self.causa == CausaSancion.PERDIDA and bool(self.id_bien_reposicion)
                and estado_bien == EstadoBien.PERDIDO and self.fecha_recuperacion_original is None)

    def cerrar(self, estado, justificacion, dni_operador, ahora) -> Sancion:
        if estado not in (EstadoSancion.CUMPLIDA, EstadoSancion.LEVANTADA, EstadoSancion.ANULADA):
            raise ValueError('Estado de cierre inválido.')
        if estado == EstadoSancion.CUMPLIDA and not self.puede_cumplirse(ahora):
            raise Conflicto('La sanción todavía no puede cumplirse.')
        if estado == EstadoSancion.LEVANTADA:
            impedimento = self.impedimento_para_levantar()
            if impedimento:
                raise Conflicto(impedimento)
        if estado == EstadoSancion.ANULADA and not self.puede_anularse():
            raise Conflicto('La sanción ya fue anulada.')
        return replace(self, estado=EstadoSancion(estado), fecha_cierre=ahora,
                       dni_cierre=dni_operador, justificacion_cierre=justificacion)


def sancion_tiene_regularizacion(sancion: VigenciaSancion) -> bool:
    return sancion.get('fecha_regularizacion') is not None


def validar_gravedad_y_motivo_de_sancion(gravedad, causa, motivo):
    if gravedad not in GRAVEDADES_DE_EVALUACION or causa not in CAUSAS_GRAVES:
        raise ValueError('Selecciona una gravedad y una causa válidas.')
    return validar_texto(motivo, 'Motivo de evaluación', 255, True)


def evaluacion_requiere_administrador(gravedad, sancion: Sancion | None = None) -> bool:
    return gravedad == GravedadSancion.MUY_GRAVE or (
        sancion is not None and sancion.gravedad == GravedadSancion.MUY_GRAVE
    )


def impedimento_para_evaluar_falta(detalle, causa, sancion=None, politica=None) -> str | None:
    if causa == CausaSancion.DANIO and (
        not detalle.get('fecha_devolucion') or detalle.get('condicion_devolucion') != CondicionBien.DANADO
    ):
        return 'Registra primero la recepción del bien dañado.'
    if causa == 'PERDIDA' and not (sancion and sancion.causa == CausaSancion.PERDIDA):
        if detalle.get('fecha_devolucion') or detalle.get('fecha_regularizacion'):
            return 'No puede confirmarse la pérdida de un bien ya devuelto o repuesto.'
    if causa in ('SALIDA_NO_AUTORIZADA', 'CUSTODIA') and (politica is None or politica['permite_salida']):
        return 'La política aplicada al bien permite su salida; revisa la causa.'
    return None


def evaluacion_danio_excluye_falta(evaluacion: str | None, recepcion_propia: bool) -> bool:
    return evaluacion == 'NO_ATRIBUIBLE' and not recepcion_propia


def causas_evaluables_para_detalle(prestamo: Prestamo, detalle: dict) -> list[CausaSancion]:
    if detalle['fecha_regularizacion'] or detalle['estado_sancion'] == EstadoSancion.ACTIVA:
        return []
    causas = []
    if (detalle['causa_sancion'] != CausaSancion.DANIO
            and impedimento_para_evaluar_falta(detalle, CausaSancion.DANIO) is None
            and not evaluacion_danio_excluye_falta(
                detalle['evaluacion_danio'],
                prestamo.es_solicitante_o_participante(detalle['dni_encargado_devolucion']),
            )):
        causas.append(CausaSancion.DANIO)
    if not detalle['id_sancion']:
        for causa in (CausaSancion.SALIDA_NO_AUTORIZADA, CausaSancion.CUSTODIA):
            if impedimento_para_evaluar_falta(detalle, causa, politica=detalle) is None:
                causas.append(causa)
    return causas


def validar_condiciones_fisicas_de_regularizacion(tipo, detalle, estado_bien):
    if tipo == 'RECUPERACION':
        if impedimento := DetallePrestamo.desde_diccionario(detalle).impedimento_para_recibir():
            raise Conflicto(impedimento)
    if tipo == 'REPARACION':
        if not detalle['fecha_devolucion']:
            raise Conflicto('Registra primero la recepción física del bien.')
        if estado_bien not in ('DANADO', 'MANTENIMIENTO', 'DISPONIBLE'):
            raise Conflicto('El estado actual del bien impide aceptar su reparación.')
    if tipo == 'VERIFICACION' and (not detalle['fecha_devolucion'] or detalle['condicion_devolucion'] != 'BUENO'):
        raise Conflicto('Registra la devolución en buen estado antes de aceptar la verificación.')


def calcular_alertas_de_sancion(sancion, ahora):
    pendiente = not sancion.get('fecha_devolucion') and not sancion.get('fecha_cierre_regularizacion')
    fecha_revision = sancion.get('fecha_revision')
    fecha_fin = sancion.get('fecha_fin')
    limite_local = sancion['fecha_limite_devolucion'].replace(tzinfo=timezone.utc).astimezone(LIMA)
    recepcion_o_ahora = sancion.get('fecha_devolucion') or ahora
    revision_local = recepcion_o_ahora.replace(tzinfo=timezone.utc).astimezone(LIMA)
    return dict(
        posible_perdida=(sancion['estado'] == 'ACTIVA' and sancion['gravedad'] == 'LEVE'
                         and pendiente and fecha_revision is not None and fecha_revision <= ahora),
        revisar_custodia=(sancion['estado'] == 'ACTIVA' and not sancion.get('fecha_cierre_regularizacion')
                         and not sancion.get('permite_salida', True)
                         and sancion.get('causa') not in ('CUSTODIA', 'SALIDA_NO_AUTORIZADA')
                         and limite_local.date() < revision_local.date()),
        revision_administrador=(sancion['estado'] == 'ACTIVA' and sancion['gravedad'] == 'GRAVE'
                               and not sancion_tiene_regularizacion(sancion)
                               and fecha_fin is not None and fecha_fin <= ahora),
    )
