from dataclasses import dataclass
from datetime import date, datetime
from secrets import choice

from dominio.compartido.codigos import Codigo
from dominio.compartido.validacion import (
    LIMA,
    Conflicto,
    validar_entero,
    validar_texto,
    calcular_version_de_registro,
)

# Sin 0/O ni 1/I para que el identificador se pueda dictar y copiar sin confusiones.
ALFABETO_IDENTIFICADOR = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'


def generar_identificador_sistema(anio: int) -> str:
    """Identificador interno del sistema (AUT-01), distinto de la serie del fabricante."""
    return f'SR-{anio}-' + ''.join(choice(ALFABETO_IDENTIFICADOR) for _ in range(6))


class EstadoBien(Codigo):
    DISPONIBLE = 'DISPONIBLE'
    PRESTADO = 'PRESTADO'
    RESERVADO = 'RESERVADO'
    DANADO = 'DANADO'
    MANTENIMIENTO = 'MANTENIMIENTO'
    PERDIDO = 'PERDIDO'


class CondicionBien(Codigo):
    BUENO = 'BUENO'
    DANADO = 'DANADO'


ESTADOS_BIEN = tuple(EstadoBien)
ESTADOS_MANUALES = ('DISPONIBLE', 'DANADO', 'MANTENIMIENTO', 'PERDIDO')
ESTADOS_ENVIO_MANTENIMIENTO = (EstadoBien.DISPONIBLE, EstadoBien.DANADO)
RESULTADOS_MANTENIMIENTO = (EstadoBien.DISPONIBLE, EstadoBien.DANADO)
CAMPOS_DESCRIPTIVOS_BIEN = ('codigo_inventario', 'numero_serie', 'fecha_adquisicion', 'ubicacion', 'descripcion_bien')


@dataclass(kw_only=True)
class BienMaterial:
    id_recurso: int
    codigo_inventario: str
    numero_serie: str = ''
    fecha_adquisicion: date | str | None = None
    ubicacion: str = ''
    descripcion_bien: str | None = None
    id_bien: int | None = None
    estado: EstadoBien = EstadoBien.DISPONIBLE
    identificador_sistema: str | None = None
    fecha_registro: datetime | None = None

    @classmethod
    def desde_diccionario(
        cls, datos: dict, *, id_recurso: int, id_bien: int | None = None
    ) -> 'BienMaterial':
        valores = {
            campo: datos[campo]
            for campo in (*CAMPOS_DESCRIPTIVOS_BIEN, 'estado', 'identificador_sistema', 'fecha_registro')
            if campo in datos
        }
        valores.setdefault('codigo_inventario', None)
        return cls(**valores, id_recurso=id_recurso, id_bien=id_bien)

    def __post_init__(self):
        self.id_recurso = validar_entero(self.id_recurso, 'Recurso')
        self.estado = EstadoBien(self.estado)
        self.codigo_inventario = validar_texto(self.codigo_inventario, 'Código de inventario', 40, True)
        self.numero_serie = validar_texto(self.numero_serie, 'Número de serie', 60)
        self.ubicacion = validar_texto(self.ubicacion, 'Ubicación', 120)
        self.descripcion_bien = validar_texto(self.descripcion_bien, 'Descripción', 255) or None
        if self.fecha_adquisicion in ('', None):
            self.fecha_adquisicion = None
        elif isinstance(self.fecha_adquisicion, str):
            try:
                self.fecha_adquisicion = date.fromisoformat(self.fecha_adquisicion)
            except (ValueError, TypeError):
                raise ValueError('La fecha de adquisición no es válida.') from None
        elif not isinstance(self.fecha_adquisicion, date):
            raise ValueError('La fecha de adquisición no es válida.')
        if isinstance(self.fecha_adquisicion, datetime):
            self.fecha_adquisicion = self.fecha_adquisicion.date()
        if self.fecha_adquisicion and self.fecha_adquisicion > datetime.now(LIMA).date():
            raise ValueError('La fecha de adquisición no puede ser futura.')


def calcular_version_bien_material(datos: dict) -> str:
    """La edición descriptiva no depende del estado ni de los nombres de otras tablas."""
    return calcular_version_de_registro({
        campo: datos[campo] for campo in ('id_bien', 'id_recurso', *CAMPOS_DESCRIPTIVOS_BIEN)
    })


def validar_filtros_inventario(filtros) -> dict:
    estado = filtros.get('estado', '')
    if estado and estado not in ESTADOS_BIEN:
        raise ValueError('Estado de bien inválido.')
    resultado = dict(q=validar_texto(filtros.get('q'), 'Búsqueda', 120), estado=estado)
    for campo in ('id_recurso', 'id_categoria'):
        valor = filtros.get(campo)
        resultado[campo] = validar_entero(valor) if valor not in (None, '') else None
    resultado['solo_disponibles'] = filtros.get('solo_disponibles') is True
    return resultado


def impedimento_para_eliminar_bien(estado: str, relaciones: dict[str, bool] | None = None) -> str | None:
    """Sin relaciones consultadas, comprueba si el estado permite revisar la eliminación."""
    if estado != EstadoBien.DISPONIBLE:
        return 'Solo puedes eliminar un bien disponible.'
    if relaciones is None:
        return None
    if relaciones['prestamos']:
        return 'No puedes eliminar el bien porque tiene préstamos registrados.'
    if relaciones['reservas']:
        return 'No puedes eliminar el bien porque tiene solicitudes o reservas.'
    if relaciones['historial']:
        return 'No puedes eliminar el bien porque tiene historial de estados.'
    return None


def validar_cambio_estado_bien_material(
    actual, nuevo, esperado, *, prestamo_pendiente=False, original_pendiente=False, danio_pendiente=False,
) -> None:
    if actual != esperado:
        raise Conflicto('El estado cambió. Recarga el bien.')
    if actual in ('PRESTADO', 'RESERVADO') or nuevo not in ESTADOS_MANUALES:
        raise Conflicto('Los estados de préstamo y reserva se cambian desde su operación.')
    if actual == nuevo:
        raise ValueError('Selecciona un estado diferente.')
    if nuevo == EstadoBien.MANTENIMIENTO and actual not in ESTADOS_ENVIO_MANTENIMIENTO:
        raise Conflicto('Solo un bien disponible o dañado puede pasar a mantenimiento.')
    if actual == EstadoBien.MANTENIMIENTO and nuevo not in RESULTADOS_MANTENIMIENTO:
        raise Conflicto('Indica si el bien queda disponible o sigue dañado.')
    if prestamo_pendiente:
        raise Conflicto('El bien tiene una entrega pendiente.')
    if actual == EstadoBien.PERDIDO and original_pendiente:
        raise Conflicto('Registra la recuperación del original repuesto en la ficha de la sanción.')
    if nuevo == EstadoBien.DISPONIBLE and danio_pendiente:
        raise Conflicto('Acepta la reparación en la ficha de la sanción.')


def estados_disponibles_para_cambio(
    actual, *, prestamo_pendiente: bool, original_pendiente: bool, danio_pendiente: bool,
) -> list[str]:
    estados = []
    for nuevo in ESTADOS_MANUALES:
        try:
            validar_cambio_estado_bien_material(
                actual, nuevo, actual, prestamo_pendiente=prestamo_pendiente,
                original_pendiente=original_pendiente, danio_pendiente=danio_pendiente,
            )
        except ValueError:
            continue
        estados.append(nuevo)
    return estados
