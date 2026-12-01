from dataclasses import dataclass
import json

from dominio.compartido.etiquetas import EVALUACIONES_DANIO
from dominio.compartido.validacion import Conflicto, validar_entero, validar_texto
from dominio.gestion_prestamos.prestamo import DetallePrestamo
from dominio.gestion_recursos.bien_material import CondicionBien, EstadoBien

EVENTO_DEVOLUCION = 'DEVOLUCION'


def movimiento_confirma_devolucion(detalle: DetallePrestamo, movimiento: dict | None) -> bool:
    if (not movimiento or detalle.fecha_devolucion is None or detalle.fecha_regularizacion is not None
            or movimiento['estado_anterior'] not in (EstadoBien.PRESTADO, EstadoBien.PERDIDO)
            or movimiento['estado_nuevo'] != detalle.estado_bien
            or movimiento['fecha'] < detalle.fecha_devolucion):
        return False
    datos = movimiento.get('datos')
    if isinstance(datos, str):
        try:
            datos = json.loads(datos)
        except ValueError:
            return False
    return (
        isinstance(datos, dict) and datos.get('evento') == EVENTO_DEVOLUCION
        and datos.get('id_prestamo') == detalle.id_prestamo
        and datos.get('id_detalle') == detalle.id_detalle
        and datos.get('fecha_devolucion') == detalle.fecha_devolucion.isoformat()
    )


@dataclass(kw_only=True)
class Devolucion:
    id_detalle: int
    condicion: CondicionBien
    observacion: str = ''
    evaluacion_danio: str | None = None

    def __post_init__(self):
        self.id_detalle = validar_entero(self.id_detalle, 'Detalle')
        if self.condicion not in tuple(CondicionBien):
            raise ValueError('La recepción física debe indicar BUENO o DANADO.')
        self.condicion = CondicionBien(self.condicion)
        self.observacion = validar_texto(self.observacion, 'Observación', 255, self.condicion == 'DANADO')
        if self.condicion is CondicionBien.DANADO:
            self.evaluacion_danio = self.evaluacion_danio or 'SIN_DETERMINAR'
            if self.evaluacion_danio not in tuple(EVALUACIONES_DANIO):
                raise ValueError('Selecciona una evaluación de daño válida.')
        elif self.evaluacion_danio:
            raise ValueError('Solo se evalúa el daño al recibir un bien dañado.')
        else:
            self.evaluacion_danio = None

    @property
    def estado_bien(self) -> EstadoBien:
        return EstadoBien.DISPONIBLE if self.condicion is CondicionBien.BUENO else EstadoBien.DANADO

    @staticmethod
    def validar_codigo_recibido(detalle, valor):
        codigo = validar_texto(valor, 'Código del bien recibido', 40, True)
        if codigo.casefold() != detalle['codigo_inventario'].casefold():
            raise Conflicto('El código del bien recibido no coincide. Verifica el bien o registra una discrepancia.')
