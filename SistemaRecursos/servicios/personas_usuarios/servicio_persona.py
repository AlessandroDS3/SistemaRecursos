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
        id_usuario_operador = validar_entero(id_usuario_operador)
        persona = Persona.desde_diccionario(dict(datos, estado=EstadoPersona.ACTIVA))
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'PERSONAS_GESTIONAR')
            operacion.registrar_persona(persona)
        return persona.dni

    def editar_persona(self, documento: str, datos: dict, id_usuario_operador: int) -> str:
        documento = validar_dni(documento)
        id_usuario_operador = validar_entero(id_usuario_operador)
        persona = Persona.desde_diccionario(datos)
        return self._aplicar_edicion_persona(
            documento, persona, datos.get('version'), datos.get('motivo_cambio_tipo'), id_usuario_operador,
        )

    def desactivar_persona(self, documento: str, id_usuario_operador: int) -> str:
        persona, version_actual = self.consultar_persona(documento)
        id_usuario_operador = validar_entero(id_usuario_operador)
        persona_inactiva = Persona.desde_diccionario(
            dict(persona.a_diccionario(), estado=EstadoPersona.INACTIVA), exigir_correo=False,
        )
        return self._aplicar_edicion_persona(persona.dni, persona_inactiva, version_actual, None, id_usuario_operador)

    def _aplicar_edicion_persona(
        self, documento_anterior: str, persona: Persona, version: str | None,
        motivo_cambio_tipo: str | None, id_usuario_operador: int,
    ) -> str:
        # La lectura previa determina los bloqueos. La versión se comprueba de nuevo bajo bloqueo.
        persona_anterior, version_anterior = self.consultar_persona(documento_anterior)
        validar_version_vigente(version, version_anterior)
        bloquear_cuentas = persona.estado != persona_anterior.estado or persona.dni != documento_anterior
        with self.repositorio.transaccion() as operacion:
            cuentas = operacion.consultar_cuentas_con_bloqueo() if bloquear_cuentas else []
            actor_cuenta = validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'PERSONAS_GESTIONAR')

            # Estado y DNI conservan el orden cuentas -> persona; los demás cambios
            # bloquean únicamente la ficha y sus datos institucionales.
            anterior = operacion.consultar_persona(documento_anterior, bloquear=True)
            if anterior is None:
                raise NoEncontrado('Persona inexistente.')
            ficha_anterior = Persona.desde_diccionario(anterior, exigir_correo=False)
            validar_version_vigente(version, calcular_version_de_registro(ficha_anterior.a_diccionario()))
            cambio_de_tipo = persona.tipo != ficha_anterior.tipo
            if cambio_de_tipo:
                if actor_cuenta['rol'] != 'ADMINISTRADOR':
                    raise PermissionError('Solo el administrador puede cambiar el tipo de persona.')
                if persona.dni != documento_anterior:
                    raise ValueError('Conserva el DNI al cambiar el tipo de persona.')
                motivo_cambio_tipo = validar_texto(
                    motivo_cambio_tipo, 'Motivo del cambio de tipo', 255, True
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
            if cambio_de_tipo:
                operacion.cambiar_tipo_persona(anterior, persona, motivo_cambio_tipo, actor_cuenta['dni_persona'])
            else:
                operacion.editar_persona(documento_anterior, persona)
            if ficha_anterior.estado != persona.estado:
                operacion.registrar_historial_estado(
                    'PERSONA', None, ficha_anterior.estado, persona.estado, actor_cuenta['dni_persona'],
                    '', dni_objetivo=persona.dni,
                )
        return persona.dni
