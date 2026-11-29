"""Cabeceras de seguridad HTTP, gráficos del reporte en pantalla y arranque del servidor web."""

import re
import unittest
from unittest.mock import patch

import app as modulo_app
from app import ManejadorSinVersion, create_app
from servicios.reportes.filtro_reporte import FiltroReporte
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba
from tests.unitarios.test_presentacion_reportes import fila_de_ejemplo


class CabecerasSeguridadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('app.obtener_clave_de_sesion_flask', return_value='pruebas-cabeceras'):
            cls.app = create_app(dict(TESTING=True))

    def test_login_envia_cabeceras_de_seguridad(self):
        respuesta = self.app.test_client().get('/login')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.headers['X-Frame-Options'], 'DENY')
        self.assertEqual(respuesta.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(respuesta.headers['Referrer-Policy'], 'same-origin')
        self.assertIn('max-age=', respuesta.headers['Strict-Transport-Security'])
        politica = respuesta.headers['Content-Security-Policy']
        self.assertIn("frame-ancestors 'none'", politica)
        self.assertNotIn('unsafe-inline', politica)

    def test_nonce_de_la_csp_coincide_con_el_script_y_cambia_en_cada_peticion(self):
        cliente = self.app.test_client()
        primera, segunda = cliente.get('/login'), cliente.get('/login')
        nonce = re.search(r"'nonce-([^']+)'", primera.headers['Content-Security-Policy']).group(1)
        self.assertIn(f'nonce="{nonce}"', primera.get_data(as_text=True))
        self.assertNotEqual(primera.headers['Content-Security-Policy'], segunda.headers['Content-Security-Policy'])

    def test_archivos_estaticos_tambien_llevan_cabeceras(self):
        cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('ADMINISTRADOR'))
        acceso = self.app.extensions['servicios']['acceso']
        respuesta = cliente.get('/static/estilos.css')
        self.assertEqual(respuesta.headers['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('no-store', respuesta.headers['Cache-Control'])
        acceso.consultar_cuenta_activa.assert_not_called()
        acceso.validar_sesion.assert_not_called()
        respuesta.close()

    def test_405_conserva_allow_y_evitar_cache_en_respuesta_privada(self):
        cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('ADMINISTRADOR'))
        respuesta = cliente.get('/logout')
        self.assertEqual(respuesta.status_code, 405)
        self.assertIn('POST', respuesta.headers['Allow'])
        self.assertEqual(respuesta.headers['Cache-Control'], 'no-store, private')
        self.assertEqual(respuesta.mimetype, 'text/html')

    def test_reporte_muestra_graficos_como_imagen_sin_html_del_usuario(self):
        cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('ADMINISTRADOR'))
        filtro = FiltroReporte(tipo='inventario')
        filas = [dict(fila_de_ejemplo('inventario', i), recurso='<script>alert(1)</script>') for i in range(4)]
        servicios = self.app.extensions['servicios']
        resultado = dict(filtro=filtro, reporte=filtro.definicion, parametros=filtro.parametros, filas=filas)
        self.enterContext(patch.object(servicios['reportes'], 'consultar_reporte_filtrado', return_value=resultado))
        self.enterContext(patch.object(servicios['recursos'], 'consultar_categorias', return_value=[]))
        respuesta = cliente.get('/reportes?tipo=inventario')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.get_data(as_text=True)
        self.assertEqual(html.count('<img src="data:image/svg+xml;base64,'), 2)
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertNotIn('style="', html)


class ArranqueServidorTest(unittest.TestCase):
    def setUp(self):
        self.aplicacion = self.enterContext(patch.object(modulo_app, 'create_app')).return_value
        self.detener = self.enterContext(patch.object(modulo_app, 'Event')).return_value
        self.crear_hilo = self.enterContext(patch.object(modulo_app, 'Thread'))
        self.hilo = self.crear_hilo.return_value
        self.enterContext(patch.object(modulo_app.logging, 'basicConfig'))

    def test_manejador_no_revela_versiones(self):
        self.assertEqual(ManejadorSinVersion.version_string(None), 'SistemaRecursos')

    def test_inicia_web_y_procesador_con_el_manejador_sin_version(self):
        mysql = {'database': 'base_configurada', 'port': 3307}
        modulo_app.iniciar_sistema({'MYSQL_CONFIG': mysql})
        modulo_app.create_app.assert_called_once_with({'MYSQL_CONFIG': mysql})
        detener, conexion = self.crear_hilo.call_args.kwargs['args']
        self.assertIs(detener, self.detener)
        self.assertEqual(conexion.configuracion, mysql)
        self.crear_hilo.assert_called_once_with(
            target=modulo_app.ejecutar_procesador, args=(self.detener, conexion), name='vencimientos',
        )
        self.hilo.start.assert_called_once()
        self.aplicacion.run.assert_called_once()
        opciones = self.aplicacion.run.call_args.kwargs
        self.assertIs(opciones['request_handler'], ManejadorSinVersion)
        self.assertEqual(opciones['host'], '127.0.0.1')
        self.assertFalse(opciones['use_reloader'])
        self.detener.set.assert_called_once()
        self.hilo.join.assert_called_once_with()

    def test_cierra_el_procesador_si_falla_la_web(self):
        self.aplicacion.run.side_effect = RuntimeError('Web no disponible')

        with self.assertRaisesRegex(RuntimeError, 'Web no disponible'):
            modulo_app.iniciar_sistema()

        self.detener.set.assert_called_once()
        self.hilo.join.assert_called_once_with()


class ConfiguracionDeSesionTest(unittest.TestCase):
    @patch('app.obtener_clave_de_sesion_flask')
    def test_clave_explicita_evita_leer_el_archivo_local(self, obtener_clave):
        self.assertEqual(create_app({'SECRET_KEY': 'clave-de-prueba'}).secret_key, 'clave-de-prueba')
        with self.assertRaisesRegex(ValueError, 'clave de sesión válida'):
            create_app({'SECRET_KEY': ''})
        obtener_clave.assert_not_called()


if __name__ == '__main__':
    unittest.main()
