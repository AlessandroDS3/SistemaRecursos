from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, url_for
from dominio.gestion_personas_usuarios.persona import (
    CAMPOS_TIPO,
    ESTADOS_MATRICULA,
    ESTADOS_PERSONA,
    LONGITUD_CODIGO_INSTITUCIONAL,
    TIPOS_PERSONA,
)
from presentacion.seguridad import requiere_permiso
from presentacion.formularios import recuperar_formulario_tras_error


VISTA_PERSONA = 'personas_usuarios/vista_persona.html'
RUTA_PERSONA = 'personas.consultar_persona'


class ControladorPersona:
    def __init__(self, servicio, cuentas):
        self.servicio = servicio
        self.cuentas = cuentas
        self.blueprint = Blueprint('personas', __name__, url_prefix='/personas')

        # Rutas de personas
        for ruta, nombre, funcion, metodos in (
            ('', 'consultar_personas', self.consultar_personas, ['GET']),
            ('/buscar', 'buscar_personas', self.buscar_personas, ['GET']),
            ('/nueva', 'registrar_persona', self.registrar_persona, ['GET', 'POST']),
            ('/<documento>', 'consultar_persona', self.consultar_persona, ['GET']),
            ('/<documento>/editar', 'editar_persona', self.editar_persona, ['GET', 'POST']),
            ('/<documento>/desactivar', 'desactivar_persona', self.desactivar_persona, ['POST']),
        ):
            self.blueprint.add_url_rule(ruta, nombre, funcion, methods=metodos)

    # Listar personas
    @requiere_permiso('PERSONAS_CONSULTAR')
    def consultar_personas(self):
        resultado = self.servicio.consultar_personas(request.args)

        return render_template(
            VISTA_PERSONA,
            modo='lista',
            resultado=resultado,
            tipos=TIPOS_PERSONA,
            estados=ESTADOS_PERSONA,
        )

    # Buscar personas
    @requiere_permiso('PERSONAS_CONSULTAR', 'PRESTAMOS_GESTIONAR')
    def buscar_personas(self):
        return jsonify(self.servicio.buscar_personas(request.args.get('q', '')))

    # Consultar persona
    @requiere_permiso('PERSONAS_CONSULTAR')
    def consultar_persona(self, documento):
        persona, _ = self.servicio.consultar_persona(documento)

        tiene_cuenta = (
            g.usuario.tiene_permiso('USUARIOS_GESTIONAR')
            and self.cuentas.tiene_cuenta(documento)
        )

        return render_template(
            VISTA_PERSONA,
            modo='detalle',
            persona=persona,
            puede_desactivar=self._puede_desactivar_persona(persona),
            cambios_tipo=(
                self.servicio.consultar_cambios_tipo_persona(documento)
                if g.usuario.rol == 'ADMINISTRADOR' else []
            ),
            tiene_cuenta=tiene_cuenta,
            cuenta=self.cuentas.consultar_cuenta(documento) if tiene_cuenta else None,
        )

    # Registrar persona
    @requiere_permiso('PERSONAS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self: self._mostrar_formulario_persona()
    )
    def registrar_persona(self):
        if request.method == 'POST':
            dni_guardado = self.servicio.registrar_persona(
                request.form.to_dict(),
                g.usuario.id_usuario,
            )
            flash('Persona guardada.')
            return redirect(url_for(RUTA_PERSONA, documento=dni_guardado))

        return self._mostrar_formulario_persona()

    # Editar persona
    @requiere_permiso('PERSONAS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, documento: self._mostrar_formulario_persona(documento),
        recargar=lambda self, documento: url_for('personas.editar_persona', documento=documento),
    )
    def editar_persona(self, documento):
        if request.method == 'POST':
            dni_guardado = self.servicio.editar_persona(
                documento,
                request.form.to_dict(),
                g.usuario.id_usuario,
            )
            flash('Persona guardada.')
            return redirect(url_for(RUTA_PERSONA, documento=dni_guardado))

        return self._mostrar_formulario_persona(documento)

    # Desactivar persona
    @requiere_permiso('PERSONAS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, documento: self.consultar_persona(documento)
    )
    def desactivar_persona(self, documento):
        self.servicio.desactivar_persona(documento, g.usuario.id_usuario)
        flash('Persona desactivada.')
        return redirect(url_for(RUTA_PERSONA, documento=documento))

    # Mostrar formulario
    def _mostrar_formulario_persona(self, documento=None):
        persona, version_actual = (
            self.servicio.consultar_persona(documento) if documento else ({}, '')
        )

        return render_template(
            VISTA_PERSONA,
            modo='formulario',
            persona=persona,
            puede_desactivar=bool(persona) and self._puede_desactivar_persona(persona),
            version=version_actual,
            tipos=TIPOS_PERSONA,
            campos_tipo=CAMPOS_TIPO,
            estados=ESTADOS_PERSONA,
            estados_matricula=ESTADOS_MATRICULA,
            longitud_codigo=LONGITUD_CODIGO_INSTITUCIONAL,
        )

    # Comprobar desactivación
    def _puede_desactivar_persona(self, persona):
        return (
            persona.estado == 'ACTIVA'
            and persona.dni != g.usuario.dni
            and g.usuario.tiene_permiso('PERSONAS_GESTIONAR')
            and (
                g.usuario.rol == 'ADMINISTRADOR'
                or not self.servicio.es_persona_administradora(persona.dni)
            )
        )