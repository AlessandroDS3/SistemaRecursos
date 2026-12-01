import logging
import os
from pathlib import Path
from secrets import token_hex
from threading import Event, Thread

from flask import Flask
from mysql.connector import Error as ErrorMySQL
from werkzeug.serving import WSGIRequestHandler

from repositorio.base_datos.conexion_mysql import MySQLConnection
from repositorio.control.repositorio_politica_prestamo_sql import RepositorioPoliticaPrestamoSQL
from repositorio.control.repositorio_sancion_sql import RepositorioSancionSQL
from repositorio.personas_usuarios.repositorio_acceso_sql import RepositorioAccesoSQL
from repositorio.personas_usuarios.repositorio_cuenta_sql import RepositorioCuentaSQL
from repositorio.personas_usuarios.repositorio_persona_sql import RepositorioPersonaSQL
from repositorio.prestamos.repositorio_ampliacion_prestamo_sql import RepositorioAmpliacionPrestamoSQL
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL
from repositorio.prestamos.repositorio_reserva_sql import RepositorioReservaSQL
from repositorio.recursos.repositorio_bien_material_sql import RepositorioBienMaterialSQL
from repositorio.recursos.repositorio_recurso_sql import RepositorioRecursoSQL
from repositorio.reportes.repositorio_reporte_sql import RepositorioReporteSQL

from servicios.control.servicio_politica_prestamo import ServicioAplicacionPoliticaPrestamo
from servicios.control.servicio_procesador import procesar_revision_de_vencimientos
from servicios.control.servicio_sancion import ServicioAplicacionSancion
from servicios.personas_usuarios.servicio_acceso import ServicioAplicacionAcceso
from servicios.personas_usuarios.servicio_cuenta import ServicioAplicacionCuenta
from servicios.personas_usuarios.servicio_persona import ServicioAplicacionPersona
from servicios.prestamos.servicio_ampliacion_prestamo import ServicioAplicacionAmpliacionPrestamo
from servicios.prestamos.servicio_prestamo import ServicioAplicacionPrestamo
from servicios.prestamos.servicio_reserva import ServicioAplicacionReserva
from servicios.recursos.servicio_bien_material import ServicioAplicacionBienMaterial
from servicios.recursos.servicio_recurso import ServicioAplicacionRecurso
from servicios.reportes.servicio_reporte import ServicioAplicacionReporte

from dominio.gestion_personas_usuarios.sesion import DURACION_MAXIMA

from presentacion.controladores.controlador_inicio import registrar_inicio
from presentacion.errores_http import registrar_manejadores_de_errores_http
from presentacion.filtros_plantillas import registrar_filtros_de_plantillas
from presentacion.seguridad import configurar_seguridad
from presentacion.formularios import error_campo, generar_id_del_campo, valor_formulario
from presentacion.controladores.personas_usuarios.controlador_acceso import ControladorAcceso
from presentacion.controladores.personas_usuarios.controlador_cuenta import ControladorCuenta
from presentacion.controladores.personas_usuarios.controlador_persona import ControladorPersona
from presentacion.controladores.recursos.controlador_recurso import ControladorRecurso
from presentacion.controladores.recursos.controlador_bien_material import ControladorBienMaterial
from presentacion.controladores.control.controlador_politica_prestamo import ControladorPoliticaPrestamo
from presentacion.controladores.prestamos.controlador_prestamo import ControladorPrestamo
from presentacion.controladores.prestamos.controlador_reserva import ControladorReserva
from presentacion.controladores.prestamos.controlador_ampliacion_prestamo import ControladorAmpliacionPrestamo
from presentacion.controladores.control.controlador_sancion import ControladorSancion
from presentacion.controladores.reportes.controlador_reporte import ControladorReporte

def obtener_clave_de_sesion_flask():
    if os.getenv('FLASK_SECRET_KEY'):
        return os.environ['FLASK_SECRET_KEY']
    archivo = Path(__file__).parent / 'clave_sesion.txt'
    if not archivo.exists():
        archivo.write_text(token_hex(32))
    return archivo.read_text().strip()

def obtener_dominios_institucionales(config=None):
    return (config or {}).get(
        'DOMINIOS_CORREO_INSTITUCIONAL', os.getenv('DOMINIOS_CORREO_INSTITUCIONAL')
    )

def crear_servicios_de_vencimientos(conexion):
    return {
        'reservas': ServicioAplicacionReserva(RepositorioReservaSQL(conexion)),
        'sanciones': ServicioAplicacionSancion(RepositorioSancionSQL(conexion)),
        'prestamos': ServicioAplicacionPrestamo(RepositorioPrestamoSQL(conexion)),
        'ampliaciones': ServicioAplicacionAmpliacionPrestamo(RepositorioAmpliacionPrestamoSQL(conexion)),
    }

def crear_servicios(conexion, dominios_institucionales=None):
    return {
        'acceso': ServicioAplicacionAcceso(RepositorioAccesoSQL(conexion)),
        'cuentas': ServicioAplicacionCuenta(RepositorioCuentaSQL(conexion), dominios_institucionales),
        'personas': ServicioAplicacionPersona(RepositorioPersonaSQL(conexion)),
        'recursos': ServicioAplicacionRecurso(RepositorioRecursoSQL(conexion)),
        'bienes': ServicioAplicacionBienMaterial(RepositorioBienMaterialSQL(conexion)),
        'politicas': ServicioAplicacionPoliticaPrestamo(RepositorioPoliticaPrestamoSQL(conexion)),
        'reportes': ServicioAplicacionReporte(RepositorioReporteSQL(conexion)),
        **crear_servicios_de_vencimientos(conexion),
    }

def registrar_controladores(app, servicios):
    prestamos = ControladorPrestamo(
        servicios['prestamos'], servicios['bienes'], servicios['recursos'],
        servicios['politicas'], servicios['ampliaciones'],
    )
    controladores = [
        ControladorAcceso(servicios['acceso']),
        ControladorCuenta(servicios['cuentas']),
        ControladorPersona(servicios['personas'], servicios['cuentas']),
        ControladorRecurso(servicios['recursos'], servicios['bienes'], servicios['politicas'], servicios['personas'],
                           servicios['prestamos']),
        ControladorBienMaterial(servicios['bienes'], servicios['recursos']),
        ControladorPoliticaPrestamo(servicios['politicas'], servicios['recursos']),
        prestamos,
        ControladorReserva(servicios['reservas']),
        ControladorAmpliacionPrestamo(servicios['ampliaciones'], prestamos.mostrar_ficha_del_prestamo),
        ControladorSancion(servicios['sanciones'], prestamos.mostrar_ficha_del_prestamo),
        ControladorReporte(servicios['reportes'], servicios['recursos']),
    ]
    for controlador in controladores:
        app.register_blueprint(controlador.blueprint)

def create_app(config=None):
    app = Flask(__name__, template_folder='presentacion/vistas', static_folder='presentacion/static')
    app.config.update(
        SESSION_COOKIE_NAME='recursos_rehecho',
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        PERMANENT_SESSION_LIFETIME=DURACION_MAXIMA,
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    app.config.update(config or {})
    if 'SECRET_KEY' not in (config or {}):
        app.secret_key = obtener_clave_de_sesion_flask()
    if not isinstance(app.secret_key, (str, bytes)) or not app.secret_key.strip():
        raise ValueError('Configura una clave de sesión válida.')

    conexion = MySQLConnection(app.config.get('MYSQL_CONFIG'))
    servicios = crear_servicios(conexion, obtener_dominios_institucionales(app.config))
    app.extensions['servicios'] = servicios

    configurar_seguridad(app, servicios['acceso'])
    app.jinja_env.globals.update(error_campo=error_campo, generar_id_del_campo=generar_id_del_campo,
        valor_formulario=valor_formulario,
    )
    registrar_controladores(app, servicios)
    registrar_inicio(app, servicios)
    registrar_filtros_de_plantillas(app)
    registrar_manejadores_de_errores_http(app)
    return app


class ManejadorSinVersion(WSGIRequestHandler):
    """La cabecera Server no revela las versiones de Werkzeug ni de Python."""

    def version_string(self):
        return 'SistemaRecursos'


def iniciar_servidor_web(config=None):
    app = create_app(config)
    app.run(host='127.0.0.1', port=int(os.getenv('PORT', '5001')), use_reloader=False,
            request_handler=ManejadorSinVersion)


def procesar_vencimientos(servicios, conexion, detener, intervalo=30):
    operaciones = (
        servicios['prestamos'].procesar_prestamos_vencidos,
        servicios['sanciones'].procesar_sanciones_por_vencimiento,
        servicios['reservas'].procesar_reservas_vencidas,
        servicios['ampliaciones'].rechazar_solicitudes_improcedentes,
    )
    while not detener.is_set():
        try:
            with conexion.abrir_sesion() as cursor:
                cursor.execute("SELECT GET_LOCK(SHA2(CONCAT(DATABASE(), ':vencimientos'), 256), 0) AS obtenido")
                if cursor.fetchone()['obtenido'] == 1:
                    # El bloqueo pertenece a esta conexión y se libera al cerrarla.
                    procesar_revision_de_vencimientos(operaciones)
        except ErrorMySQL:
            logging.exception('No se pudo iniciar la revisión de vencimientos.')
        detener.wait(intervalo)


def ejecutar_procesador(detener, conexion):
    servicios = crear_servicios_de_vencimientos(conexion)
    logging.info('Procesador de vencimientos iniciado.')
    procesar_vencimientos(servicios, conexion, detener)


def iniciar_sistema(config=None):
    logging.basicConfig(level=logging.INFO)
    config = dict(config or {})
    conexion = MySQLConnection(config.get('MYSQL_CONFIG'))
    config['MYSQL_CONFIG'] = conexion.configuracion
    detener = Event()
    hilo_vencimientos = Thread(
        target=ejecutar_procesador, args=(detener, conexion), name='vencimientos',
    )
    hilo_vencimientos.start()
    try:
        iniciar_servidor_web(config)
    finally:
        detener.set()
        hilo_vencimientos.join()


if __name__ == '__main__':
    iniciar_sistema()
