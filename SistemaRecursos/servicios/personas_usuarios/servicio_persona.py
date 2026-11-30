from dominio.compartido.validacion import (
    NoEncontrado,
    calcular_version_de_registro,
    validar_version_vigente,
    validar_dni,
    validar_entero,
    validar_texto,
)
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_personas_usuarios.contratos_personas_usuarios import IRepositorioPersona
from dominio.gestion_personas_usuarios.cuenta import proteger_administradores
from dominio.gestion_personas_usuarios.persona import (
    ESTADOS_PERSONA,
    TIPOS_PERSONA,
    EstadoPersona,
    Persona,
    validar_elegibilidad_del_solicitante,
)


class ServicioAplicacionPersona:
    def __init__(self, repositorio: IRepositorioPersona):
        self.repositorio = repositorio

    def consultar_personas(self, filtros) -> dict:
        if filtros.get('estado', '') not in ('', *ESTADOS_PERSONA):
            raise ValueError('Estado de persona inválido.')
        if filtros.get('tipo', '') not in ('', *TIPOS_PERSONA):
            raise ValueError('Tipo de persona inválido.')
        if filtros.get('cuenta', '') not in ('', 'CON_CUENTA', 'SIN_CUENTA'):
            raise ValueError('Filtro de cuenta inválido.')
        return self.repositorio.consultar_personas(
            dict(
                q=validar_texto(filtros.get('q'), 'Búsqueda', 120),
                estado=filtros.get('estado', ''),
                tipo=filtros.get('tipo', ''),
                cuenta=filtros.get('cuenta', ''),
                pagina=validar_entero(filtros.get('pagina', 1), 'Página'),
            )
        )

    def consultar_persona(self, documento: str) -> tuple[Persona, str]:
        fila = self.repositorio.consultar_persona(validar_dni(documento))
        if fila is None:
            raise NoEncontrado('Persona inexistente.')
        persona = Persona.desde_diccionario(fila, exigir_correo=False)
        return persona, calcular_version_de_registro(persona.a_diccionario())

    def consultar_cambios_tipo_persona(self, documento: str) -> list[dict]:
        return self.repositorio.consultar_cambios_tipo_persona(validar_dni(documento))

    def es_persona_administradora(self, documento: str) -> bool:
        return self.repositorio.es_persona_administradora(validar_dni(documento))

    def buscar_personas(self, termino: str) -> list[dict]:
        termino = validar_texto(termino, 'Búsqueda', 120)
        personas = self.repositorio.buscar_personas(termino) if len(termino) >= 2 else []
        for persona in personas:
            persona['nombre_completo'] = f'{persona["nombres"]} {persona["apellidos"]}'
            try:
                validar_elegibilidad_del_solicitante(persona)
                persona['elegible'] = True
            except ValueError:
                persona['elegible'] = False
        return personas

    def registrar_persona(self, datos: dict, id_usuario_operador: int) -> str:
        return self._validar_y_guardar_persona(datos, id_usuario_operador)

    def editar_persona(self, documento: str, datos: dict, id_usuario_operador: int) -> str:
        return self._validar_y_guardar_persona(datos, id_usuario_operador, validar_dni(documento))

    def desactivar_persona(self, documento: str, id_usuario_operador: int) -> str:
        persona, version_actual = self.consultar_persona(documento)
        datos = dict(persona.a_diccionario(), estado=EstadoPersona.INACTIVA, version=version_actual)
        return self._validar_y_guardar_persona(datos, id_usuario_operador, persona.dni, exigir_correo=False)

    def _validar_y_guardar_persona(
        self, datos: dict, id_usuario_operador: int, documento_anterior: str | None = None, *, exigir_correo: bool = True,
    ) -> str:
        id_usuario_operador = validar_entero(id_usuario_operador)
        valores = dict(datos)
        if documento_anterior is None:
            valores['estado'] = EstadoPersona.ACTIVA
        persona = Persona.desde_diccionario(valores, exigir_correo=exigir_correo)
        bloquear_cuentas = False
        if documento_anterior is not None:
            # Decide los bloqueos; la versión se vuelve a comprobar dentro de la transacción.
            persona_anterior, version_anterior = self.consultar_persona(documento_anterior)
            validar_version_vigente(datos.get('version'), version_anterior)
            bloquear_cuentas = (
                persona.estado != persona_anterior.estado or persona.dni != documento_anterior
            )
        with self.repositorio.transaccion() as operacion:
            cuentas = operacion.consultar_cuentas_con_bloqueo() if bloquear_cuentas else []
            actor_cuenta = validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'PERSONAS_GESTIONAR')
            if documento_anterior is None:
                operacion.guardar_persona(persona)
                return persona.dni

            # Estado y DNI conservan el orden cuentas -> persona; los demás cambios
            # bloquean únicamente la ficha y sus datos institucionales.
            anterior = operacion.consultar_persona(documento_anterior, bloquear=True)
            if anterior is None:
                raise NoEncontrado('Persona inexistente.')
            ficha_anterior = Persona.desde_diccionario(anterior, exigir_correo=False)
            validar_version_vigente(datos.get('version'), calcular_version_de_registro(ficha_anterior.a_diccionario()))
            motivo_cambio_tipo = None
            if persona.tipo != anterior['tipo']:
                if actor_cuenta['rol'] != 'ADMINISTRADOR':
                    raise PermissionError('Solo el administrador puede cambiar el tipo de persona.')
                if persona.dni != documento_anterior:
                    raise ValueError('Conserva el DNI al cambiar el tipo de persona.')
                motivo_cambio_tipo = validar_texto(
                    datos.get('motivo_cambio_tipo'), 'Motivo del cambio de tipo', 255, True
                )
            cuenta = next((c for c in cuentas if c['dni_persona'] == documento_anterior), None)
            if cuenta:
                if (
                    cuenta['rol'] == 'ADMINISTRADOR' and actor_cuenta['rol'] != 'ADMINISTRADOR'
                    and ficha_anterior.estado == EstadoPersona.ACTIVA and persona.estado == EstadoPersona.INACTIVA
                ):
                    raise PermissionError('Solo un administrador puede desactivar a una persona administradora.')
                proteger_administradores(
                    cuentas, cuenta, dict(cuenta, estado_persona=persona.estado), id_usuario_operador
                )
                if cuenta['id_usuario'] == id_usuario_operador and persona.estado != EstadoPersona.ACTIVA:
                    raise ValueError('No puedes desactivar tu propia persona.')
                operacion.cerrar_sesiones_de_cuenta(cuenta['id_usuario'])
            if motivo_cambio_tipo is None:
                operacion.guardar_persona(persona, documento_anterior)
            else:
                operacion.cambiar_tipo_persona(anterior, persona, motivo_cambio_tipo, actor_cuenta['dni_persona'])
        return persona.dni
