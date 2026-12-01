from dataclasses import dataclass

from dominio.gestion_control.politica_prestamo import HorarioAtencion, PoliticaPrestamo
from dominio.gestion_personas_usuarios.persona import PersonaParaPrestamo
from dominio.gestion_prestamos.prestamo import DetallePrestamo, Prestamo

EVENTO_AMPLIACION_PLAZO = 'AMPLIACION_PLAZO'


@dataclass(frozen=True, kw_only=True)
class DatosParaValidarAmpliacion:
    prestamo: Prestamo | None = None
    detalle: DetallePrestamo | None = None
    politica: PoliticaPrestamo | None = None
    horario: HorarioAtencion | None = None


@dataclass(frozen=True, kw_only=True)
class RestriccionesAmpliacion:
    personas: list[PersonaParaPrestamo]
    hay_sancion_activa: bool
    bienes_disponibles: int
    unidades_en_espera: int
