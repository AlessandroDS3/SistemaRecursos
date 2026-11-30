"""Ficha personal y alta de cuenta en dialogo, sin conexion a MySQL."""
import unittest
from unittest.mock import patch

from app import create_app
from dominio.gestion_personas_usuarios.persona import Persona, EstadoPersona
from dominio.gestion_personas_usuarios.cuenta import CuentaCreada
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba


class PersonasCuentasTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(dict(TESTING=True, SECRET_KEY='personas-prueba'))
        self.servicios = self.app.extensions['servicios']
        self.cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('ADMINISTRADOR'))
        self.persona = Persona.desde_diccionario(dict(
            tipo='ESTUDIANTE', dni='99000009', nombres='Renato', apellidos='Arias Lopez',
            correo='renato@example.edu', cui='20260009', ciclo=4))
        self.cuenta = dict(nombre_usuario='20260009', nombres='Renato', apellidos='Arias Lopez',
                           rol='USUARIO', estado_cuenta='ACTIVA', estado_persona='ACTIVA',
                           activacion_pendiente=True, version='vigente')
        self.enterContext(patch.object(self.servicios['personas'], 'consultar_persona', return_value=(self.persona, 'v')))
        self.enterContext(patch.object(self.servicios['personas'], 'consultar_cambios_tipo_persona', return_value=[]))
        self.enterContext(patch.object(self.servicios['cuentas'], 'tiene_cuenta', return_value=False))
        self.enterContext(patch.object(self.servicios['cuentas'], 'consultar_cuenta', return_value=self.cuenta))
        self.enterContext(patch.object(self.servicios['cuentas'], 'proponer_nombre_usuario', return_value=dict(
            nombre_usuario='20260009', nombre_persona='Renato Arias Lopez')))
        self.registrar = self.enterContext(patch.object(self.servicios['cuentas'], 'registrar_cuenta',
            return_value=CuentaCreada(8, '20260009', 'codigo-secreto-de-prueba')))

    def test_ficha_separa_datos_y_cuenta_y_oculta_desactivar_inactiva(self):
        html = self.cliente.get('/personas/99000009').get_data(as_text=True)
        self.assertIn('Datos personales', html)
        self.assertIn('Cuenta de acceso', html)
        self.assertIn('data-crear-cuenta', html)
        self.assertIn('Desactivar persona', html)
        self.persona.estado = EstadoPersona.INACTIVA
        html = self.cliente.get('/personas/99000009').get_data(as_text=True)
        self.assertNotIn('Desactivar persona', html)
        self.assertNotIn('data-crear-cuenta', html)

    def test_alta_en_dialogo_y_codigo_privado_sin_navegacion(self):
        cabeceras = {'X-Cuenta-Dialogo': '1'}
        formulario = self.cliente.get('/cuentas/99000009/nueva', headers=cabeceras)
        self.assertIn('Renato Arias Lopez', formulario.get_data(as_text=True))
        self.assertNotIn('<html', formulario.get_data(as_text=True))
        respuesta = self.cliente.post('/cuentas/99000009/nueva', headers=cabeceras,
            data=dict(nombre_usuario='20260009', csrf_token='token'))
        self.assertEqual(respuesta.status_code, 201)
        self.assertIn('no-store', respuesta.headers['Cache-Control'])
        self.assertEqual(respuesta.headers['Referrer-Policy'], 'no-referrer')
        self.assertIn('codigo-secreto-de-prueba', respuesta.get_data(as_text=True))
        self.assertIn('data-copiar-codigo', respuesta.get_data(as_text=True))
        self.assertNotIn('codigo-secreto-de-prueba', self.cliente.get('/personas/99000009').get_data(as_text=True))
        self.registrar.assert_called_once_with('99000009', '20260009', 1)

    def test_error_del_alta_permanece_en_el_dialogo(self):
        self.registrar.side_effect = ValueError('El nombre de usuario ya existe.')
        respuesta = self.cliente.post('/cuentas/99000009/nueva', headers={'X-Cuenta-Dialogo': '1'},
            data=dict(nombre_usuario='ocupado', csrf_token='token'))
        self.assertEqual(respuesta.status_code, 400)
        html = respuesta.get_data(as_text=True)
        self.assertIn('El nombre de usuario ya existe.', html)
        self.assertIn('value="ocupado"', html)
        self.assertNotIn('<html', html)

    def test_cabecera_modal_no_elude_csrf_ni_permisos(self):
        respuesta = self.cliente.post('/cuentas/99000009/nueva', headers={'X-Cuenta-Dialogo': '1'},
                                      data=dict(nombre_usuario='otro'))
        self.assertEqual(respuesta.status_code, 400)
        usuario = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('USUARIO'))
        self.assertEqual(usuario.get('/cuentas/99000009/nueva', headers={'X-Cuenta-Dialogo': '1'}).status_code, 403)
        self.registrar.assert_not_called()

    def test_gestion_separa_edicion_y_restablecimiento(self):
        html = self.cliente.get('/cuentas/99000009/editar').get_data(as_text=True)
        self.assertIn('Gestionar cuenta', html)
        self.assertIn('Consultar permisos del rol', html)
        self.assertIn('<dialog id="permisos-cuenta"', html)
        self.assertIn('action="/cuentas/99000009/restablecer"', html)
        self.assertIn('action="/cuentas/99000009/editar"', html)

    def test_ficha_con_cuenta_muestra_usuario_rol_y_acceso(self):
        self.servicios['cuentas'].tiene_cuenta.return_value = True
        html = self.cliente.get('/personas/99000009').get_data(as_text=True)
        self.assertIn('Gestionar cuenta', html)
        self.assertIn('20260009', html)
        self.assertIn('Pendiente de activación', html)
        self.assertNotIn('data-crear-cuenta', html)
