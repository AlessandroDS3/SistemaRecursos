"""Datos y reglas de las personas y sus tipos institucionales."""

import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, fields
from typing import TypedDict

from dominio.compartido.codigos import Codigo
from dominio.compartido.validacion import validar_dni, validar_entero, validar_texto


class TipoPersona(Codigo):
    ESTUDIANTE = 'ESTUDIANTE'
    DOCENTE = 'DOCENTE'
    ADMINISTRATIVO = 'ADMINISTRATIVO'


class EstadoPersona(Codigo):
    ACTIVA = 'ACTIVA'
    INACTIVA = 'INACTIVA'


class EstadoMatricula(Codigo):
    VIGENTE = 'VIGENTE'
    NO_VIGENTE = 'NO_VIGENTE'


TIPOS_PERSONA = tuple(tipo.value for tipo in TipoPersona)
ESTADOS_PERSONA = tuple(estado.value for estado in EstadoPersona)
ESTADOS_MATRICULA = tuple(EstadoMatricula)
LONGITUD_CODIGO_INSTITUCIONAL = 20
CAMPOS_TIPO = {
    TipoPersona.ESTUDIANTE.value: ('cui', 'ciclo', 'estado_matricula'),
    TipoPersona.DOCENTE.value: ('codigo_docente', 'departamento_academico', 'facultad', 'escuela_profesional'),
    TipoPersona.ADMINISTRATIVO.value: ('codigo_empleado', 'area'),
}


@dataclass(kw_only=True)
class Persona(ABC):
    dni: str
    nombres: str
    apellidos: str
    correo: str = ''
    estado: EstadoPersona = EstadoPersona.ACTIVA
    telefono: str = ''

    @abstractmethod
    def obtener_tipo(self) -> TipoPersona:
        """Devuelve el tipo institucional definido por la clase."""

    @property
    def tipo(self) -> TipoPersona:
        return self.obtener_tipo()

    def __post_init__(self):
        self.dni = validar_dni(self.dni)
        self.nombres = validar_texto(self.nombres, 'Nombres', 100, True)
        self.apellidos = validar_texto(self.apellidos, 'Apellidos', 100, True)
        self.correo = validar_texto(self.correo, 'Correo', 120)
        self.telefono = validar_texto(self.telefono, 'Teléfono', 20)
        if self.correo and not re.fullmatch(r'[^\s@]+@[^.\s@]+(?:\.[^.\s@]+)+', self.correo):
            raise ValueError('Introduce un correo válido.')
        if self.estado not in ESTADOS_PERSONA:
            raise ValueError('Tipo o estado de persona inválido.')
        self.estado = EstadoPersona(self.estado)

    @staticmethod
    def desde_diccionario(datos: dict, *, exigir_correo: bool = True) -> 'Persona':
        tipo = datos.get('tipo')
        if tipo not in TIPOS_PERSONA:
            raise ValueError('Tipo o estado de persona inválido.')
        clase_persona = CLASES_PERSONA[tipo]
        valores = {
            campo.name: datos[campo.name]
            for campo in fields(clase_persona)
            if datos.get(campo.name) is not None
        }
        for campo in ('dni', 'nombres', 'apellidos'):
            valores.setdefault(campo, None)
        persona = clase_persona(**valores)
        if exigir_correo and not persona.correo:
            raise ValueError('Correo: obligatorio.')
        return persona

    def a_diccionario(self) -> dict:
        return dict(asdict(self), tipo=self.tipo.value, estado=self.estado.value)

    @property
    def nombre_completo(self) -> str:
        return self.calcular_nombre_completo()

    def calcular_nombre_completo(self) -> str:
        return f'{self.nombres} {self.apellidos}'

    def validar_elegibilidad(self) -> None:
        matricula = self.estado_matricula if isinstance(self, Estudiante) else None
        _validar_elegibilidad(self.estado, self.tipo, matricula)


@dataclass(kw_only=True)
class Estudiante(Persona):
    cui: str = ''
    ciclo: int | None = None
    estado_matricula: EstadoMatricula = EstadoMatricula.VIGENTE

    def obtener_tipo(self) -> TipoPersona:
        return TipoPersona.ESTUDIANTE

    def __post_init__(self):
        super().__post_init__()
        self.cui = validar_dni(self.cui)
        self.ciclo = validar_entero(self.ciclo, 'Ciclo') if self.ciclo not in (None, '') else None
        if self.estado_matricula not in ESTADOS_MATRICULA:
            raise ValueError('Selecciona una matrícula válida.')
        self.estado_matricula = EstadoMatricula(self.estado_matricula)


@dataclass(kw_only=True)
class Docente(Persona):
    codigo_docente: str = ''
    departamento_academico: str = ''
    facultad: str = ''
    escuela_profesional: str = ''

    def obtener_tipo(self) -> TipoPersona:
        return TipoPersona.DOCENTE

    def __post_init__(self):
        super().__post_init__()
        self.codigo_docente = validar_texto(
            self.codigo_docente, 'Codigo docente', LONGITUD_CODIGO_INSTITUCIONAL, True,
        )
        self.departamento_academico = validar_texto(self.departamento_academico, 'Departamento academico', 100, True)
        self.facultad = validar_texto(self.facultad, 'Facultad', 100, True)
        self.escuela_profesional = validar_texto(self.escuela_profesional, 'Escuela profesional', 100, True)


@dataclass(kw_only=True)
class Administrativo(Persona):
    codigo_empleado: str = ''
    area: str = ''

    def obtener_tipo(self) -> TipoPersona:
        return TipoPersona.ADMINISTRATIVO

    def __post_init__(self):
        super().__post_init__()
        self.codigo_empleado = validar_texto(
            self.codigo_empleado, 'Codigo empleado', LONGITUD_CODIGO_INSTITUCIONAL, True,
        )
        self.area = validar_texto(self.area, 'Area', 100, True)


CLASES_PERSONA = {
    TipoPersona.ESTUDIANTE.value: Estudiante,
    TipoPersona.DOCENTE.value: Docente,
    TipoPersona.ADMINISTRATIVO.value: Administrativo,
}


class PersonaParaPrestamo(TypedDict):
    dni: str
    nombres: str
    apellidos: str
    estado: str
    tipo: str | None
    estado_matricula: str | None


def validar_elegibilidad_del_solicitante(persona: PersonaParaPrestamo | None) -> PersonaParaPrestamo:
    if persona is None:
        raise ValueError('La persona debe estar activa.')
    _validar_elegibilidad(persona['estado'], persona.get('tipo'), persona.get('estado_matricula'))
    return persona


def _validar_elegibilidad(estado: str, tipo: str | None, matricula: str | None) -> None:
    if estado != EstadoPersona.ACTIVA:
        raise ValueError('La persona debe estar activa.')
    if tipo not in TIPOS_PERSONA:
        raise ValueError('La persona no tiene un tipo institucional válido.')
    if tipo == TipoPersona.ESTUDIANTE and matricula != EstadoMatricula.VIGENTE:
        raise ValueError('El estudiante debe tener matrícula vigente.')
