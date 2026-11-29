"""Cuenta mínima para autenticación; no contiene una ficha institucional."""

from dataclasses import dataclass, field
from hashlib import sha256

from dominio.gestion_personas_usuarios.cuenta import EstadoCuenta, UsuarioSistema
from dominio.gestion_personas_usuarios.rol import Rol


@dataclass(frozen=True, kw_only=True)
class CuentaAcceso:
    usuario: UsuarioSistema = field(repr=False)
    nombres: str
    apellidos: str
    estado_persona: str
    permisos: frozenset[str] = frozenset()

    @property
    def id_usuario(self) -> int:
        return self.usuario.id_usuario

    @property
    def dni(self) -> str:
        return self.usuario.dni_persona

    @property
    def nombre_usuario(self) -> str:
        return self.usuario.nombre_usuario

    @property
    def rol(self) -> Rol:
        return self.usuario.rol

    @property
    def estado_cuenta(self) -> EstadoCuenta:
        return self.usuario.estado_cuenta

    @property
    def contrasena_hash(self) -> str:
        return self.usuario.contrasena_hash

    @property
    def debe_cambiar_clave(self) -> bool:
        return self.usuario.debe_cambiar_clave

    @property
    def nombre_completo(self):
        return f'{self.nombres} {self.apellidos}'

    @property
    def version_credenciales(self):
        datos = f'{self.contrasena_hash}:{int(self.debe_cambiar_clave)}:{self.rol}:{self.dni}'
        return sha256(datos.encode()).hexdigest()

    def puede_acceder(self):
        return self.estado_cuenta == EstadoCuenta.ACTIVA and self.estado_persona == 'ACTIVA'

    def tiene_permiso(self, codigo):
        return not self.debe_cambiar_clave and codigo in self.permisos


def validar_permiso(cuenta_actor, permiso):
    """Valida el diccionario de una operación y devuelve el mismo actor autorizado."""
    if (
        cuenta_actor is None
        or cuenta_actor['estado_cuenta'] != 'ACTIVA'
        or cuenta_actor['estado_persona'] != 'ACTIVA'
        or cuenta_actor.get('debe_cambiar_clave', False)
        or permiso not in cuenta_actor['permisos']
    ):
        raise PermissionError('La cuenta no tiene permiso para esta operación.')
    return cuenta_actor
