from dataclasses import dataclass
from dominio.compartido.validacion import Conflicto, validar_entero, validar_texto
from dominio.gestion_recursos.bien_material import CondicionBien, EstadoBien

EVENTO_DEVOLUCION = 'DEVOLUCION'

EVALUACIONES_DANIO = {
    'NO_ATRIBUIBLE': 'Daño no atribuible al usuario',
    'SIN_DETERMINAR': 'Responsabilidad por determinar',
    'ATRIBUIBLE': 'Daño atribuible al usuario',
}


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
    def validar_estado_del_bien(estado: EstadoBien):
        if estado not in (EstadoBien.PRESTADO, EstadoBien.PERDIDO):
            raise Conflicto('El inventario no corresponde a una entrega pendiente.')

    @staticmethod
    def validar_codigo_recibido(detalle, valor):
        codigo = validar_texto(valor, 'Código del bien recibido', 40, True)
        if codigo.casefold() != detalle['codigo_inventario'].casefold():
            raise Conflicto('El código del bien recibido no coincide. Verifica el ejemplar o registra una discrepancia.')
