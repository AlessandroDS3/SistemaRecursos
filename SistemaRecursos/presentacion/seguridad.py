"""Sesión web, CSRF y permisos HTTP. No contiene consultas ni reglas de préstamo."""

from functools import wraps
from hmac import compare_digest
from secrets import token_urlsafe
from flask import abort, flash, g, redirect, request, session, url_for

POLITICA_CONTENIDO = (
    "default-src 'self'; script-src 'self' 'nonce-{nonce}'; style-src 'self'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
    "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
CABECERAS_SEGURIDAD = {
    'X-Frame-Options': 'DENY',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'same-origin',
    # Los navegadores solo la aplican cuando el sitio se sirve por HTTPS.
    'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
}


def csp_nonce():
    """Nonce de la petición para los <script> en línea permitidos por la CSP."""
    if 'csp_nonce' not in g:
        g.csp_nonce = token_urlsafe(16)
    return g.csp_nonce


def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = token_urlsafe(32)
    return session['csrf']


def establecer_sesion(cuenta_acceso, token_sesion):
    """Guarda la identidad, el token de la sesión del servidor y renueva el token CSRF."""
    session.clear()
    session.permanent = True
    session.update(
        id_usuario=cuenta_acceso.id_usuario,
        credenciales=cuenta_acceso.version_credenciales,
        sid=token_sesion,
        csrf=token_urlsafe(32),
    )


def requiere_permiso(*permisos):
    def decorar_verificacion_de_permisos(funcion):
        @wraps(funcion)
        def ejecutar_con_verificacion_de_permisos(*args, **kwargs):
            if g.usuario is None or not any(g.usuario.tiene_permiso(p) for p in permisos):
                abort(403, description='Tu cuenta no tiene permiso para esta operación.')
            return funcion(*args, **kwargs)

        return ejecutar_con_verificacion_de_permisos

    return decorar_verificacion_de_permisos


def configurar_seguridad(app, acceso):
    """Instala sesión, permisos y validación CSRF global para POST, PUT, PATCH y DELETE."""
    app.jinja_env.globals['csrf_token'] = csrf_token
    app.jinja_env.globals['csp_nonce'] = csp_nonce

    @app.after_request
    def agregar_cabeceras_de_seguridad(respuesta):
        respuesta.headers['Content-Security-Policy'] = POLITICA_CONTENIDO.format(nonce=csp_nonce())
        for nombre, valor in CABECERAS_SEGURIDAD.items():
            respuesta.headers.setdefault(nombre, valor)
        if g.get('usuario') is not None:
            respuesta.headers['Cache-Control'] = 'no-store, private'
        return respuesta

    @app.before_request
    def recuperar_sesion():
        g.usuario = None
        if request.endpoint == 'static':
            return
        acceso_publico = ('auth.iniciar_sesion', 'cuentas.activar_cuenta')
        identificador = session.get('id_usuario')
        if identificador is not None:
            cuenta_acceso = acceso.consultar_cuenta_activa(identificador)
            if (
                cuenta_acceso
                and compare_digest(
                    cuenta_acceso.version_credenciales, session.get('credenciales', '')
                )
                and acceso.validar_sesion(session.get('sid'), identificador)
            ):
                g.usuario = cuenta_acceso
            else:
                session.clear()
                if request.endpoint not in acceso_publico:
                    flash('Tu sesión terminó. Inicia sesión nuevamente.')
        if request.endpoint not in acceso_publico and g.usuario is None:
            return redirect(url_for('auth.iniciar_sesion'))
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            recibido = request.form.get('csrf_token', '')
            esperado = session.get('csrf', '')
            if (
                not recibido
                or not recibido.isascii()
                or not isinstance(esperado, str)
                or not esperado
                or not esperado.isascii()
                or not compare_digest(recibido, esperado)
            ):
                abort(
                    400, description='El formulario caducó. Recarga la página e inténtalo otra vez.'
                )
        if (
            g.usuario is not None
            and g.usuario.debe_cambiar_clave
            and request.endpoint
            not in (
                'cuentas.cambiar_clave_propia',
                'auth.cerrar_sesion',
                'auth.iniciar_sesion',
                'cuentas.activar_cuenta',
            )
        ):
            return redirect(url_for('cuentas.cambiar_clave_propia'))
