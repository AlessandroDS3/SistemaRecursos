from collections.abc import Iterable

from dominio.compartido.validacion import Conflicto, NoEncontrado, validar_version_vigente
from werkzeug.security import check_password_hash, generate_password_hash
from dominio.compartido.validacion import validar_dni, validar_entero, validar_texto
from dominio.gestion_personas_usuarios.contratos_personas_usuarios import IRepositorioCuenta
from dominio.gestion_personas_usuarios.cuenta import (
    CuentaCreada,
    ESTADOS_CUENTA,
    EstadoCuenta,
    UsuarioSistema,
    es_codigo_activacion_valido,
    obtener_base_del_nombre_usuario,
    generar_codigo_de_activacion,
    elegir_nombre_de_usuario_disponible,
    proteger_administradores,
    validar_clave,
    validar_nombre_usuario,
    calcular_version_cuenta,
)
from dominio.gestion_personas_usuarios.rol import ROLES, Rol
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_personas_usuarios.persona import Persona


DOMINIOS_POR_DEFECTO = ('unsa.edu.pe',)


def normalizar_dominios_institucionales(dominios: str | Iterable[str] | None) -> tuple[str, ...]:
    if dominios is None:
        return DOMINIOS_POR_DEFECTO
    if isinstance(dominios, str):
        dominios = dominios.split(',')
    sin_espacios = (dominio.strip() for dominio in dominios)
    return tuple(dominio.lower().lstrip('@') for dominio in sin_espacios if dominio)


class ServicioAplicacionCuenta:
    def __init__(
        self, repositorio: IRepositorioCuenta, dominios_institucionales: str | Iterable[str] | None = None,
    ):
        self.repositorio = repositorio
        self.dominios_institucionales = normalizar_dominios_institucionales(dominios_institucionales)

    def cambiar_clave_propia(self, id_usuario_operador: int, actual: str, nueva: str, confirmacion: str) -> None:
        id_usuario_operador = validar_entero(id_usuario_operador)
        nueva = validar_clave(nueva)
        if nueva != confirmacion:
            raise ValueError('La nueva contraseña y su confirmación no coinciden.')
        if not isinstance(actual, str) or not 1 <= len(actual) <= 256:
            raise ValueError('Introduce tu contraseña actual.')
        with self.repositorio.transaccion() as operacion:
            fila = operacion.consultar_cuenta_para_cambiar_clave(id_usuario_operador)
            if (
                fila is None
                or fila['estado_cuenta'] != EstadoCuenta.ACTIVA
                or fila['estado_persona'] != 'ACTIVA'
            ):
                raise PermissionError('La cuenta no tiene acceso activo.')
            cuenta = UsuarioSistema.desde_diccionario(fila)
            if not check_password_hash(cuenta.contrasena_hash, actual):
                raise ValueError('La contraseña actual es incorrecta.')
            if check_password_hash(cuenta.contrasena_hash, nueva):
                raise ValueError('La nueva contraseña debe ser diferente de la actual.')
            self._guardar_credenciales(operacion, cuenta.cambiar_clave(generate_password_hash(nueva, method='scrypt')))

    @staticmethod
    def _guardar_credenciales(operacion: IRepositorioCuenta, cuenta: UsuarioSistema) -> None:
        operacion.guardar_cambios_cuenta(cuenta.id_usuario, {
            'contrasena_hash': cuenta.contrasena_hash,
            'debe_cambiar_clave': cuenta.debe_cambiar_clave,
        })
        operacion.cerrar_sesiones_de_cuenta(cuenta.id_usuario)

    def activar_cuenta(self, usuario, codigo, nueva, confirmacion):
        usuario = validar_nombre_usuario(usuario)
        nueva = validar_clave(nueva)
        if nueva != confirmacion:
            raise ValueError('La nueva contraseña y su confirmación no coinciden.')
        if nueva == codigo:
            raise ValueError('Elige una contraseña diferente del código de activación.')
        with self.repositorio.transaccion() as op:
            identificador = op.consultar_id_por_nombre_usuario(usuario)
            fila = op.consultar_cuenta_para_cambiar_clave(identificador) if identificador else None
            if (fila is None or fila['estado_cuenta'] != EstadoCuenta.ACTIVA or fila['estado_persona'] != 'ACTIVA'
                    or not es_codigo_activacion_valido(fila['contrasena_hash'], codigo, op.consultar_fecha_actual())):
                raise ValueError('El usuario o el código es incorrecto, venció o ya fue utilizado.')
            cuenta = UsuarioSistema.desde_diccionario(fila)
            self._guardar_credenciales(op, cuenta.cambiar_clave(generate_password_hash(nueva, method='scrypt')))
            op.registrar_historial_estado('CUENTA', identificador, 'PENDIENTE', 'ACTIVADA',
                                         cuenta.dni_persona, 'Contraseña establecida.')

    def restablecer_clave(self, documento, motivo, version_recibida, id_usuario_operador):
        documento, id_usuario_operador = validar_dni(documento), validar_entero(id_usuario_operador)
        motivo = validar_texto(motivo, 'Motivo del restablecimiento', 255, True)
        with self.repositorio.transaccion() as op:
            cuentas = op.consultar_cuentas_con_bloqueo()
            administrador = validar_permiso(op.consultar_cuenta_con_rol(id_usuario_operador), 'USUARIOS_GESTIONAR')
            cuenta = next((fila for fila in cuentas if fila['dni_persona'] == documento), None)
            if cuenta is None:
                raise NoEncontrado('Cuenta inexistente.')
            if administrador['rol'] != 'ADMINISTRADOR' or cuenta['rol'] == 'ADMINISTRADOR':
                raise PermissionError('El restablecimiento está disponible para cuentas de usuario y encargado.')
            if cuenta['estado_cuenta'] != 'ACTIVA' or cuenta['estado_persona'] != 'ACTIVA':
                raise Conflicto('La cuenta y la persona deben estar activas para restablecer el acceso.')
            validar_version_vigente(version_recibida, calcular_version_cuenta(cuenta))
            usuario = UsuarioSistema.desde_diccionario(cuenta)
            codigo, huella = generar_codigo_de_activacion(op.consultar_fecha_actual())
            self._guardar_credenciales(op, usuario.restablecer_credenciales(huella))
            op.registrar_historial_estado('CUENTA', usuario.id_usuario, None, 'RESTABLECIDA',
                                         administrador['dni_persona'], motivo)
            return CuentaCreada(usuario.id_usuario, usuario.nombre_usuario, codigo)

    def consultar_cuenta(self, documento: str) -> dict:
        cuenta = self.repositorio.consultar_cuenta(validar_dni(documento))
        if cuenta is None:
            raise NoEncontrado('La persona no tiene una cuenta de acceso.')
        cuenta['version'] = calcular_version_cuenta(cuenta)
        cuenta['activacion_pendiente'] = cuenta.pop('contrasena_hash').startswith('activacion$')
        return cuenta

    def tiene_cuenta(self, documento: str) -> bool:
        return self.repositorio.consultar_cuenta(validar_dni(documento)) is not None

    def proponer_nombre_usuario(self, documento: str) -> dict:
        persona = self._validar_persona_sin_cuenta(self.repositorio, validar_dni(documento))
        identidad = dict(nombre_persona=' '.join(filter(None, (persona.get('nombres'), persona.get('apellidos')))))
        try:
            nombre = self._proponer_nombre_usuario_disponible(self.repositorio, persona)
        except ValueError:
            return dict(identidad, nombre_usuario='', requiere_nombre=True)
        return dict(identidad, nombre_usuario=nombre)

    def _proponer_nombre_usuario_disponible(self, repositorio, persona):
        base = obtener_base_del_nombre_usuario(persona, self.dominios_institucionales)
        ocupados = repositorio.buscar_nombres_de_usuario(base[:45])
        return elegir_nombre_de_usuario_disponible(base, ocupados)

    @staticmethod
    def _validar_persona_sin_cuenta(
        repositorio: IRepositorioCuenta, documento: str, bloquear=False
    ) -> dict:
        persona = repositorio.consultar_persona_para_cuenta(documento, bloquear=bloquear)
        if persona is None:
            raise NoEncontrado('Persona inexistente.')
        if persona['estado'] != 'ACTIVA':
            raise ValueError('La persona debe estar activa para crear su cuenta.')
        if repositorio.consultar_cuenta(documento) is not None:
            raise Conflicto('La persona ya tiene una cuenta de acceso.')
        return persona

    def registrar_cuenta(self, documento: str, nombre: str, id_usuario_operador: int) -> CuentaCreada:
        documento = validar_dni(documento)
        id_usuario_operador = validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'USUARIOS_GESTIONAR')
            persona = self._validar_persona_sin_cuenta(operacion, documento, bloquear=True)
            nombre = (
                validar_nombre_usuario(nombre)
                if nombre
                else self._proponer_nombre_usuario_disponible(operacion, persona)
            )
            if operacion.consultar_id_por_nombre_usuario(nombre) is not None:
                raise Conflicto('El nombre de usuario ya está registrado.')
            codigo, huella = generar_codigo_de_activacion(operacion.consultar_fecha_actual())
            identificador = operacion.registrar_cuenta(
                documento,
                nombre,
                huella,
            )
            return CuentaCreada(identificador, nombre, codigo)

    def registrar_cuenta_administradora_inicial(
        self, documento: str, nombre: str, *, datos_persona: dict | None = None,
    ) -> CuentaCreada:
        """Inicialización local de una base que aún no tiene cuentas."""
        documento = validar_dni(documento)
        nombre = validar_nombre_usuario(nombre)
        persona_nueva = None
        if datos_persona is not None:
            persona_nueva = Persona.desde_diccionario(
                dict(datos_persona, dni=documento, estado='ACTIVA'),
            )
        with self.repositorio.transaccion() as operacion:
            codigo, huella = generar_codigo_de_activacion(operacion.consultar_fecha_actual())
            identificador = operacion.registrar_cuenta_administradora_inicial(
                documento, nombre, huella, persona_nueva=persona_nueva,
            )
        return CuentaCreada(identificador, nombre, codigo)

    def _validar_datos_de_edicion_de_cuenta(self, datos: dict) -> dict:
        if datos.get('clave') or {'contrasena_hash', 'debe_cambiar_clave'} & datos.keys():
            raise ValueError('Usa el formulario de restablecimiento para cambiar las credenciales.')
        cambios: dict = {}
        if 'nombre_usuario' in datos:
            cambios['nombre_usuario'] = validar_nombre_usuario(datos['nombre_usuario'])
        if 'estado_cuenta' in datos:
            if datos['estado_cuenta'] not in ESTADOS_CUENTA:
                raise ValueError('Estado de cuenta inválido.')
            cambios['estado_cuenta'] = EstadoCuenta(datos['estado_cuenta'])
        if 'rol' in datos:
            if datos['rol'] not in ROLES:
                raise ValueError('Rol inexistente.')
            cambios['rol'] = Rol(datos['rol'])
        return cambios

    def editar_cuenta(self, documento: str, datos: dict, id_usuario_operador: int) -> None:
        documento, id_usuario_operador = validar_dni(documento), validar_entero(id_usuario_operador)
        cambios = self._validar_datos_de_edicion_de_cuenta(datos)
        with self.repositorio.transaccion() as operacion:
            cuentas = operacion.consultar_cuentas_con_bloqueo()
            cuenta = validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'USUARIOS_GESTIONAR')
            if 'rol' in cambios:
                validar_permiso(cuenta, 'ROLES_GESTIONAR')
            actual = next((c for c in cuentas if c['dni_persona'] == documento), None)
            if actual is None:
                raise NoEncontrado('Cuenta inexistente.')
            if 'nombre_usuario' in cambios:
                ocupado = operacion.consultar_id_por_nombre_usuario(cambios['nombre_usuario'])
                if ocupado is not None and ocupado != actual['id_usuario']:
                    raise Conflicto('El nombre de usuario ya está registrado.')
            validar_version_vigente(datos.get('version'), calcular_version_cuenta(actual))
            cuenta_actor = next((c for c in cuentas if c['id_usuario'] == id_usuario_operador), None)
            administrador = (
                cuenta_actor is not None
                and cuenta_actor['rol'] == 'ADMINISTRADOR'
                and cuenta_actor['estado_cuenta'] == cuenta_actor['estado_persona'] == 'ACTIVA'
            )
            if (
                actual['rol'] == 'ADMINISTRADOR'
                and actual['id_usuario'] != id_usuario_operador
                and not administrador
            ):
                raise PermissionError(
                    'Solo un administrador puede editar otra cuenta administradora.'
                )
            usuario = UsuarioSistema.desde_diccionario(actual)
            if 'rol' in cambios:
                usuario = usuario.asignar_rol(cambios['rol'])
                cambios['rol'] = usuario.rol
            if 'estado_cuenta' in cambios:
                usuario = usuario.cambiar_estado(cambios['estado_cuenta'], actual['estado_persona'])
                cambios['estado_cuenta'] = usuario.estado_cuenta
            nueva = dict(actual, **cambios)
            proteger_administradores(cuentas, actual, nueva, id_usuario_operador)
            operacion.guardar_cambios_cuenta(actual['id_usuario'], cambios)
            if any(actual[campo] != nueva[campo] for campo in ('rol', 'estado_cuenta')):
                operacion.cerrar_sesiones_de_cuenta(actual['id_usuario'])
