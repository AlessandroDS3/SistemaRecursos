"""Reglas de administración de cuentas y protección del último administrador."""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import compare_digest
import secrets
import unicodedata
import re
from dominio.compartido.validacion import validar_texto, calcular_version_de_registro
from dominio.compartido.codigos import Codigo
from dominio.gestion_personas_usuarios.rol import Rol


class EstadoCuenta(Codigo):
    ACTIVA = 'ACTIVA'
    INACTIVA = 'INACTIVA'
    BLOQUEADA = 'BLOQUEADA'


ESTADOS_CUENTA = tuple(estado.value for estado in EstadoCuenta)
PREFIJO_ACTIVACION = 'activacion$'
VIGENCIA_ACTIVACION = timedelta(hours=24)


@dataclass(frozen=True, kw_only=True)
class UsuarioSistema:
    id_usuario: int
    dni_persona: str
    nombre_usuario: str
    rol: Rol
    estado_cuenta: EstadoCuenta
    contrasena_hash: str = field(repr=False)
    debe_cambiar_clave: bool = False
    ultimo_acceso: datetime | None = None

    @staticmethod
    def desde_diccionario(fila: dict) -> 'UsuarioSistema':
        return UsuarioSistema(
            id_usuario=fila['id_usuario'],
            dni_persona=fila['dni_persona'],
            nombre_usuario=fila['nombre_usuario'],
            rol=Rol(fila['rol']),
            estado_cuenta=EstadoCuenta(fila['estado_cuenta']),
            contrasena_hash=fila['contrasena_hash'],
            debe_cambiar_clave=bool(fila['debe_cambiar_clave']),
            ultimo_acceso=fila.get('ultimo_acceso'),
        )

    def cambiar_clave(self, hash_clave: str) -> 'UsuarioSistema':
        return replace(self, contrasena_hash=hash_clave, debe_cambiar_clave=False)

    def restablecer_credenciales(self, huella: str) -> 'UsuarioSistema':
        return replace(self, contrasena_hash=huella, debe_cambiar_clave=True)

    def asignar_rol(self, rol: Rol) -> 'UsuarioSistema':
        if self.rol != Rol.ADMINISTRADOR and rol == Rol.ADMINISTRADOR and self.debe_cambiar_clave:
            raise ValueError('La persona debe establecer su contraseña antes de recibir el rol de administrador.')
        return replace(self, rol=rol)

    def cambiar_estado(self, estado: EstadoCuenta, estado_persona: str) -> 'UsuarioSistema':
        if estado == EstadoCuenta.ACTIVA and estado_persona != 'ACTIVA':
            raise ValueError('La persona debe estar activa para habilitar la cuenta.')
        return replace(self, estado_cuenta=estado)


@dataclass(frozen=True)
class CuentaCreada:
    id_usuario: int
    nombre_usuario: str
    codigo_activacion: str = field(repr=False)


def generar_codigo_de_activacion(ahora: datetime) -> tuple[str, str]:
    codigo = secrets.token_urlsafe(32)
    vence = int((ahora.replace(tzinfo=timezone.utc) + VIGENCIA_ACTIVACION).timestamp())
    return codigo, f'{PREFIJO_ACTIVACION}{vence}${sha256(codigo.encode()).hexdigest()}'


def es_codigo_activacion_valido(registro: str, codigo: str, ahora: datetime) -> bool:
    if not registro.startswith(PREFIJO_ACTIVACION) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', codigo):
        return False
    _, _, resto = registro.partition('$')
    vence, _, huella = resto.partition('$')
    return vence.isascii() and vence.isdecimal() and ahora.replace(tzinfo=timezone.utc).timestamp() < int(vence) and compare_digest(
        huella, sha256(codigo.encode()).hexdigest(),
    )


def obtener_base_del_nombre_usuario(persona: dict, dominios: tuple[str, ...]) -> str:
    correo = (persona.get('correo') or '').strip().casefold()
    local, separador, dominio = correo.partition('@')
    if separador and dominio in dominios:
        local = unicodedata.normalize('NFKD', local).encode('ascii', 'ignore').decode()
        base = re.sub(r'[^a-z0-9._-]', '_', local).strip('._-')[:50]
        if base:
            return base
    if persona.get('cui'):
        return persona['cui']
    raise ValueError('Registra un correo institucional o introduce un nombre de usuario.')


def elegir_nombre_de_usuario_disponible(base: str, ocupados: list[str]) -> str:
    usados = {
        ''.join(
            c
            for c in unicodedata.normalize('NFKD', nombre.casefold())
            if not unicodedata.combining(c)
        )
        for nombre in ocupados
    }
    if base.casefold() not in usados:
        return base
    for numero in range(2, 100000):
        sufijo = str(numero)
        candidato = base[: 50 - len(sufijo)] + sufijo
        if candidato.casefold() not in usados:
            return candidato
    raise ValueError('No se pudo proponer un usuario disponible. Introduce otro nombre.')


def calcular_version_cuenta(cuenta: dict) -> str:
    # El último acceso cambia al iniciar sesión, no al editar la cuenta.
    return calcular_version_de_registro(
        {
            'debe_cambiar_clave': bool(cuenta.get('debe_cambiar_clave', False)),
            **{
                campo: cuenta[campo]
                for campo in (
                    'id_usuario',
                    'dni_persona',
                    'nombre_usuario',
                    'contrasena_hash',
                    'rol',
                    'estado_cuenta',
                    'estado_persona',
                )
            },
        }
    )


def validar_nombre_usuario(nombre: str) -> str:
    return validar_texto(nombre, 'Nombre de usuario', 50, True)


def validar_clave(clave: str) -> str:
    if not isinstance(clave, str) or not 12 <= len(clave) <= 256:
        raise ValueError('La contraseña debe tener entre 12 y 256 caracteres.')
    return clave


def proteger_administradores(cuentas: list[dict], actual: dict, nueva: dict, id_usuario_operador: int) -> None:
    if actual['id_usuario'] == id_usuario_operador and nueva['estado_cuenta'] != 'ACTIVA':
        raise ValueError('No puedes desactivar tu propia cuenta.')

    def es_cuenta_administradora_activa(c):
        return (c['rol'] == 'ADMINISTRADOR' and c['estado_cuenta'] == c['estado_persona'] == 'ACTIVA'
                and not c.get('debe_cambiar_clave', False))

    if (
        es_cuenta_administradora_activa(actual)
        and not es_cuenta_administradora_activa(nueva)
        and not any(es_cuenta_administradora_activa(c) and c['id_usuario'] != actual['id_usuario'] for c in cuentas)
    ):
        raise ValueError('Debe conservarse al menos una cuenta administradora activa.')
