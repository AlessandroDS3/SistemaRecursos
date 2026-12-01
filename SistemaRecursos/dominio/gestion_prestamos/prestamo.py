"""Reglas puras de entrega y cálculo de estado. Los datos se cargan bajo bloqueo."""

from dataclasses import dataclass, field, fields, replace
from datetime import datetime, timedelta
from typing import TypedDict

from dominio.compartido.codigos import Codigo
from dominio.compartido.validacion import (
    Conflicto,
    NoEncontrado,
    normalizar_fecha_hora_utc,
    validar_dni,
    validar_entero,
    validar_identificadores_seleccionados,
    validar_texto,
)
from dominio.gestion_personas_usuarios.persona import (
    PersonaParaPrestamo,
    validar_elegibilidad_del_solicitante,
)
from dominio.gestion_control.politica_prestamo import HorarioAtencion, PoliticaPrestamo, UnidadPlazo
from dominio.gestion_recursos.bien_material import CondicionBien, EstadoBien


class TipoPrestamo(Codigo):
    INDIVIDUAL = 'INDIVIDUAL'
    GRUPAL = 'GRUPAL'


class EstadoPrestamo(Codigo):
    ACTIVO = 'ACTIVO'
    VENCIDO = 'VENCIDO'
    DEVUELTO = 'DEVUELTO'
    REGULARIZADO = 'REGULARIZADO'
    PARCIALMENTE_DEVUELTO = 'PARCIALMENTE_DEVUELTO'

ESTADOS_PRESTAMO: dict[str, str] = {
    EstadoPrestamo.ACTIVO: 'Activos',
    EstadoPrestamo.VENCIDO: 'Vencidos',
    EstadoPrestamo.DEVUELTO: 'Devueltos',
    EstadoPrestamo.REGULARIZADO: 'Regularizados por reposición',
    EstadoPrestamo.PARCIALMENTE_DEVUELTO: 'Parcialmente devueltos',
}
FILTROS_ESTADO_PRESTAMO = {
    **ESTADOS_PRESTAMO,
    'PENDIENTES': 'Con bienes pendientes',
    'PERDIDOS': 'Con bienes perdidos pendientes',
}


@dataclass(frozen=True, kw_only=True)
class ParticipantePrestamo:
    dni_persona: str
    id_prestamo: int | None = None
    id_participante: int | None = None


@dataclass(frozen=True, kw_only=True)
class DetallePrestamo:
    fecha_limite_devolucion: datetime
    id_detalle: int | None = None
    id_prestamo: int | None = None
    id_bien: int | None = None
    id_recurso: int | None = None
    id_politica: int | None = None
    fecha_devolucion: datetime | None = None
    fecha_regularizacion: datetime | None = None
    condicion_entrega: CondicionBien | None = None
    condicion_devolucion: CondicionBien | None = None
    dni_encargado_devolucion: str | None = None
    observaciones_entrega: str | None = None
    observaciones_devolucion: str | None = None
    ampliado: bool = False
    estado_bien: EstadoBien | None = None

    @classmethod
    def desde_diccionario(cls, fila) -> 'DetallePrestamo':
        return cls(**{campo.name: fila[campo.name] for campo in fields(cls) if campo.name in fila})

    def esta_pendiente(self) -> bool:
        return self.fecha_devolucion is None and self.fecha_regularizacion is None

    def esta_prestado_y_pendiente(self) -> bool:
        return self.esta_pendiente() and self.estado_bien == EstadoBien.PRESTADO

    def esta_vencido(self, ahora: datetime) -> bool:
        return self.esta_pendiente() and self.fecha_limite_devolucion < ahora

    def hay_retraso(self, ahora: datetime) -> bool:
        return self.fecha_regularizacion is None and self.fecha_limite_devolucion < (self.fecha_devolucion or ahora)

    def impedimento_para_recibir(self) -> str | None:
        if not self.esta_pendiente():
            return 'El bien ya fue recibido.'
        if self.estado_bien not in (EstadoBien.PRESTADO, EstadoBien.PERDIDO):
            return 'El inventario no corresponde a una entrega pendiente.'
        return None

    def registrar_devolucion(
        self, ahora: datetime, condicion: CondicionBien, encargado: str, observacion: str,
    ) -> 'DetallePrestamo':
        if impedimento := self.impedimento_para_recibir():
            raise Conflicto(impedimento)
        return replace(self, fecha_devolucion=ahora, condicion_devolucion=condicion,
                       dni_encargado_devolucion=encargado, observaciones_devolucion=observacion or None)

    def regularizar_por_reposicion(self, ahora: datetime) -> 'DetallePrestamo':
        if not self.esta_pendiente():
            raise Conflicto('El detalle ya fue recibido o regularizado.')
        return replace(self, fecha_regularizacion=ahora)

    def rectificar_devolucion(self) -> 'DetallePrestamo':
        if self.fecha_devolucion is None:
            raise Conflicto('Solo se rectifican devoluciones registradas.')
        return replace(self, fecha_devolucion=None, condicion_devolucion=None,
                       dni_encargado_devolucion=None, observaciones_devolucion=None)

    def aplicar_ampliacion(self, nueva_fecha: datetime) -> 'DetallePrestamo':
        if not self.esta_pendiente() or self.ampliado or nueva_fecha <= self.fecha_limite_devolucion:
            raise Conflicto('La fecha límite de devolución cambió. Recarga el préstamo.')
        return replace(self, fecha_limite_devolucion=nueva_fecha, ampliado=True)

    def impedimento_para_ampliar(self, ahora: datetime) -> str | None:
        if self.fecha_regularizacion is not None:
            return 'El bien está regularizado.'
        if self.fecha_devolucion is not None:
            return 'El bien ya fue devuelto.'
        if self.estado_bien == EstadoBien.PERDIDO:
            return 'El bien está reportado como perdido.'
        if self.fecha_limite_devolucion <= ahora or not self.esta_prestado_y_pendiente():
            return 'Solo se amplían bienes prestados, no vencidos y pendientes de devolución.'
        if self.ampliado:
            return 'Este bien ya recibió su única ampliación en este préstamo.'
        return None

    def duracion_maxima_de_ampliacion(
        self, politica: PoliticaPrestamo, horario: HorarioAtencion | None,
    ) -> timedelta:
        if politica.unidad_plazo is not UnidadPlazo.HORAS:
            return politica.duracion
        if horario is None:
            raise ValueError('No se encontró el horario de atención.')
        actual = self.fecha_limite_devolucion
        return min(politica.duracion, horario.obtener_cierre_si_hay_atencion(actual) - actual)

    def calcular_nueva_fecha_limite_devolucion(
        self, cantidad, unidad, fecha_anterior, ahora: datetime, politica: PoliticaPrestamo,
        horario: HorarioAtencion | None,
    ) -> datetime:
        cantidad = validar_entero(cantidad, 'Tiempo adicional', maximo=87600)
        if unidad not in tuple(UnidadPlazo):
            raise ValueError('Selecciona horas o días.')
        actual = self.fecha_limite_devolucion
        if actual != normalizar_fecha_hora_utc(fecha_anterior):
            raise Conflicto('La fecha límite de devolución cambió. Recarga antes de volver a ampliar.')
        if impedimento := self.impedimento_para_ampliar(ahora):
            raise Conflicto(impedimento)
        extra = UnidadPlazo(unidad).duracion(cantidad)
        if extra > politica.duracion:
            raise ValueError('La ampliación no puede superar otro plazo de la política.')
        try:
            nueva = actual + extra
        except OverflowError:
            raise ValueError('La ampliación produce una fecha fuera de rango.') from None
        if politica.unidad_plazo is UnidadPlazo.HORAS and (
            horario is None or extra > self.duracion_maxima_de_ampliacion(politica, horario)
        ):
            raise ValueError('La ampliación debe respetar el cierre de atención.')
        return horario.calcular_proximo_dia_de_atencion(nueva) if horario is not None else nueva


@dataclass(frozen=True, kw_only=True)
class Prestamo:
    dni_persona: str
    id_prestamo: int | None = None
    dni_encargado: str | None = None
    tipo_prestamo: TipoPrestamo = TipoPrestamo.INDIVIDUAL
    estado: EstadoPrestamo = EstadoPrestamo.ACTIVO
    fecha_solicitud: datetime | None = None
    fecha_entrega: datetime | None = None
    observaciones: str | None = None
    detalles: tuple[DetallePrestamo, ...] = ()
    participantes: tuple[ParticipantePrestamo, ...] = ()

    @classmethod
    def desde_diccionario(cls, fila: dict) -> 'Prestamo':
        valores = {campo.name: fila[campo.name] for campo in fields(cls)
                   if campo.name in fila and campo.name not in {'detalles', 'participantes'}}
        return cls(**valores, detalles=tuple(DetallePrestamo.desde_diccionario(d) for d in fila.get('detalles', ())),
                   participantes=tuple(ParticipantePrestamo(
                       dni_persona=p['dni_persona'], id_prestamo=fila.get('id_prestamo'),
                       id_participante=p.get('id_participante'),
                   ) for p in fila.get('participantes', ())))

    def es_solicitante_o_participante(self, documento: str) -> bool:
        return self.dni_persona == documento or any(p.dni_persona == documento for p in self.participantes)

    def obtener_detalle(self, identificador: int) -> DetallePrestamo:
        for detalle in self.detalles:
            if detalle.id_detalle == identificador:
                return detalle
        raise NoEncontrado('El bien no pertenece al préstamo.')

    def calcular_estado(self, ahora: datetime) -> EstadoPrestamo:
        pendientes = [detalle for detalle in self.detalles if detalle.esta_pendiente()]
        if not pendientes:
            return (EstadoPrestamo.REGULARIZADO if any(d.fecha_regularizacion for d in self.detalles)
                    else EstadoPrestamo.DEVUELTO)
        if any(detalle.esta_vencido(ahora) for detalle in pendientes):
            return EstadoPrestamo.VENCIDO
        return EstadoPrestamo.PARCIALMENTE_DEVUELTO if len(pendientes) < len(self.detalles) else EstadoPrestamo.ACTIVO


@dataclass(frozen=True)
class CupoArticulos:
    limite: int | None
    pendientes: int
    reservas: int


@dataclass(frozen=True)
class SolicitanteEntrega:
    persona: PersonaParaPrestamo
    cupo: CupoArticulos


@dataclass(frozen=True)
class BienParaEntrega:
    id_bien: int
    estado: EstadoBien
    id_categoria: int
    id_recurso: int


@dataclass(frozen=True)
class DetalleEntregaPlanificado:
    id_bien: int
    id_politica: int
    fecha_limite_devolucion: datetime
    estado_anterior: EstadoBien
    observaciones_entrega: str | None = None


@dataclass(frozen=True, kw_only=True)
class DatosParaValidarPrestamo:
    solicitantes: dict[str, SolicitanteEntrega]
    hay_sancion_activa: bool
    hay_bienes_vencidos: bool
    bienes: list[BienParaEntrega]
    hay_entregas_pendientes: bool
    politicas: dict[int, PoliticaPrestamo]
    horario: HorarioAtencion | None
    ahora: datetime


def hay_reservas_en_espera_sin_bien(
    bienes_disponibles: int, unidades_en_espera: int, cantidad_a_entregar: int = 0,
) -> bool:
    return unidades_en_espera > 0 and bienes_disponibles - cantidad_a_entregar < unidades_en_espera


def validar_cupo_articulos(persona: PersonaParaPrestamo, cupo: CupoArticulos, nuevos: int = 1) -> None:
    if cupo.limite is None:
        tipo = (persona['tipo'] or 'desconocido').lower()
        raise ValueError(f'Configura el límite de bienes para {tipo}.')
    if cupo.pendientes + cupo.reservas + nuevos <= cupo.limite:
        return
    nombre = f'{persona["nombres"]} {persona["apellidos"]}'
    ocupados = f'{cupo.pendientes} bienes pendientes'
    if cupo.reservas:
        ocupados += f' y {cupo.reservas} bienes en reservas activas'
    raise Conflicto(f'{nombre} tiene {ocupados}. Esta operación superaría su límite de {cupo.limite}.')


def validar_comunicacion_de_condiciones(acepta_condiciones: bool) -> None:
    if acepta_condiciones is not True:
        raise ValueError('Confirma que comunicaste el plazo y las condiciones de entrega.')


def validar_participantes_adicionales(
    solicitante: str, participantes: list[str] | tuple[str, ...], tipo: str,
) -> list[str]:
    if not isinstance(participantes, (list, tuple)) or len(participantes) > 100:
        raise ValueError('Participantes inválidos.')
    documentos = [validar_dni(d) for d in participantes]
    if len(set(documentos)) != len(documentos) or solicitante in documentos:
        raise ValueError('No repitas al solicitante ni a los participantes.')
    if tipo not in tuple(TipoPrestamo) or (tipo == TipoPrestamo.GRUPAL) != bool(documentos):
        raise ValueError('Agrega otros participantes para un préstamo o reserva grupal, o elige individual.')
    return documentos


@dataclass(kw_only=True)
class SolicitudPrestamo:
    dni_persona: str
    dni_encargado: str
    bienes: list[int]
    participantes: list[str] = field(default_factory=list)
    tipo_prestamo: TipoPrestamo = TipoPrestamo.INDIVIDUAL
    salida_solicitada: bool = False
    observaciones: str = ''

    def __post_init__(self):
        self.dni_persona, self.dni_encargado = validar_dni(self.dni_persona), validar_dni(self.dni_encargado)
        if not isinstance(self.salida_solicitada, bool):
            raise ValueError('Indica si el bien saldrá de la institución.')
        self.bienes = validar_identificadores_seleccionados(self.bienes)
        self.participantes = validar_participantes_adicionales(self.dni_persona, self.participantes, self.tipo_prestamo)
        self.observaciones = validar_texto(self.observaciones, 'Observaciones', 220)
        self.tipo_prestamo = TipoPrestamo(self.tipo_prestamo)

    @property
    def solicitantes(self) -> list[str]:
        return [self.dni_persona, *self.participantes]

    @property
    def observaciones_registro(self) -> str:
        uso = (
            'Salida externa autorizada. '
            if self.salida_solicitada
            else 'Uso dentro de la institución. '
        )
        return uso + self.observaciones

    def validar_entrega_y_calcular_plazos(
        self, datos: DatosParaValidarPrestamo, bienes_reservados: frozenset[int] = frozenset(),
        *, hay_reservas_con_prioridad: bool,
    ) -> list[DetalleEntregaPlanificado]:
        for documento in self.solicitantes:
            solicitante = datos.solicitantes.get(documento)
            validar_elegibilidad_del_solicitante(solicitante.persona if solicitante else None)
        if datos.hay_sancion_activa:
            raise Conflicto('El solicitante o un participante tiene una sanción activa.')
        if datos.hay_bienes_vencidos:
            raise Conflicto('El solicitante o un participante tiene bienes vencidos pendientes.')
        for documento in self.solicitantes:
            solicitante = datos.solicitantes[documento]
            validar_cupo_articulos(solicitante.persona, solicitante.cupo, len(self.bienes))
        if {bien.id_bien for bien in datos.bienes} != set(self.bienes):
            raise NoEncontrado('Uno de los bienes no existe.')
        if datos.hay_entregas_pendientes:
            raise Conflicto('Uno de los bienes ya tiene una entrega pendiente.')
        if hay_reservas_con_prioridad:
            raise Conflicto('Atiende primero las reservas en espera de este recurso.')
        horario = datos.horario
        if horario is None:
            raise ValueError('Configura el horario de atención.')
        horario.obtener_cierre_si_hay_atencion(datos.ahora)
        return [self._validar_bien_y_calcular_plazo(bien, datos, bienes_reservados, horario) for bien in datos.bienes]

    def _validar_bien_y_calcular_plazo(
        self, bien: BienParaEntrega, datos: DatosParaValidarPrestamo,
        bienes_reservados: frozenset[int], horario: HorarioAtencion,
    ) -> DetalleEntregaPlanificado:
        esperado = EstadoBien.RESERVADO if bien.id_bien in bienes_reservados else EstadoBien.DISPONIBLE
        if bien.estado is not esperado:
            raise Conflicto('Uno de los bienes dejó de estar disponible.')
        politica = datos.politicas.get(bien.id_categoria)
        if politica is None or politica.id_politica is None:
            raise ValueError('Falta una política para una categoría seleccionada.')
        if self.salida_solicitada and not politica.permite_salida:
            raise ValueError('La política de un bien no permite la salida externa.')
        return DetalleEntregaPlanificado(
            bien.id_bien, politica.id_politica, politica.calcular_fecha_limite_devolucion(datos.ahora, horario), bien.estado,
        )


class PlazoDetallePrestamo(TypedDict, total=False):
    fecha_devolucion: datetime | None
    fecha_regularizacion: datetime | None
    fecha_limite_devolucion: datetime
