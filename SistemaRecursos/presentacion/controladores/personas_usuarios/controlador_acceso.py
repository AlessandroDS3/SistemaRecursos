from flask import Blueprint, g, redirect, render_template, request, session, url_for
from dominio.gestion_personas_usuarios.sesion import AccesoBloqueado
from presentacion.seguridad import establecer_sesion


class ControladorAcceso:
    def __init__(self, servicio):
        self.servicio = servicio
        self.blueprint = Blueprint('auth', __name__)
        # Rutas de acceso
        self.blueprint.add_url_rule(
            '/login', 'iniciar_sesion', self.iniciar_sesion, methods=['GET', 'POST']
        )
        self.blueprint.add_url_rule(
            '/logout', 'cerrar_sesion', self.cerrar_sesion, methods=['POST']
        )

    # Iniciar sesión
    def iniciar_sesion(self):
        # Sesión existente
        if g.usuario:
            destino = 'cuentas.cambiar_clave_propia' if g.usuario.debe_cambiar_clave else 'inicio'
            return redirect(url_for(destino))
        # formulario
        if request.method == 'GET':
            return render_template('personas_usuarios/vista_acceso.html', error=None)
        #credenciales
        try:
            cuenta_acceso = self.servicio.autenticar_cuenta(
                request.form.get('usuario', ''),
                request.form.get('clave', ''),
                request.remote_addr or ''
            )
        except AccesoBloqueado as bloqueo:
            return render_template(
                'personas_usuarios/vista_acceso.html', error=str(bloqueo)
            ), 429
        if not cuenta_acceso:
            return render_template(
                'personas_usuarios/vista_acceso.html',
                error='Credenciales incorrectas o cuenta sin acceso.'
            ), 401
        # Crear sesión
        id_sesion = self.servicio.registrar_sesion(cuenta_acceso.id_usuario)
        establecer_sesion(cuenta_acceso, id_sesion)

        # Redirigir usuario
        destino = 'cuentas.cambiar_clave_propia' if cuenta_acceso.debe_cambiar_clave else 'inicio'
        return redirect(url_for(destino))
    # Cerrar sesión
    def cerrar_sesion(self):
        self.servicio.cerrar_sesion(session.get('sid'))
        session.clear()
        return redirect(url_for('auth.iniciar_sesion'))