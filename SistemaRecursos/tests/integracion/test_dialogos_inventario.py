"""Navegacion, permisos y recuperacion de los dialogos del inventario."""
import re
import unittest
from unittest.mock import patch

from app import create_app
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba
from tests.integracion.test_pantallas_cierre import crear_bien_de_prueba, crear_ficha_de_bien_de_prueba


class DialogosInventarioTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(dict(TESTING=True, SECRET_KEY='pruebas-inventario'))
        self.servicios = self.app.extensions['servicios']
        self.cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('ADMINISTRADOR'))
        self.recurso = dict(id_recurso=1,id_categoria=1,nombre='Ajedrez',marca='Generico',modelo='Estandar',
                            descripcion='Juego completo',version='v',categoria='Juegos',tiene_bienes=True)
        self.categoria = dict(id_categoria=1,nombre='Juegos',descripcion='',version='v',tiene_recursos=True,tiene_politicas=False)
        self.enterContext(patch.object(self.servicios['recursos'],'consultar_recurso',return_value=self.recurso))
        self.enterContext(patch.object(self.servicios['recursos'],'consultar_categorias',return_value=[self.categoria]))
        self.enterContext(patch.object(self.servicios['recursos'],'consultar_administracion_recursos',return_value=dict(
            grupos=[dict(recurso=self.recurso,bienes=[crear_bien_de_prueba()])],categorias=[self.categoria],
            resumen=dict(recursos=1,bienes=1,disponibles=1))))

    def test_listado_enlaza_inventario_y_mantiene_desplegado(self):
        html = self.cliente.get('/recursos/administracion?q=Ajedrez&desplegar=1').get_data(as_text=True)
        self.assertIn('href="/bienes/5"',html)
        self.assertNotIn('Ver bien</a>',html)
        self.assertIn('aria-expanded="true"',html)
        self.assertIn('data-primer-bien',html)
        self.assertRegex(html,r'data-campos-primer-bien\s+hidden disabled')
        self.assertNotIn('Estado inicial:',html)

    def test_categoria_con_relaciones_no_ofrece_borrar(self):
        html = self.cliente.get('/recursos/categorias').get_data(as_text=True)
        self.assertNotIn('action="/recursos/categorias/1/eliminar"',html)
        self.assertIn('No se puede eliminar: tiene recursos registrados.',html)
        self.categoria.update(tiene_recursos=False,tiene_politicas=True)
        html = self.cliente.get('/recursos/categorias').get_data(as_text=True)
        self.assertNotIn('action="/recursos/categorias/1/eliminar"',html)
        self.categoria['tiene_politicas']=False
        self.assertIn('data-confirmar-titulo="Eliminar categoría"', self.cliente.get('/recursos/categorias').get_data(as_text=True))

    def test_edicion_modal_conserva_filtros_y_retorno_seguro(self):
        cabeceras = {'X-Inventario-Dialogo':'1'}
        retorno = '/recursos/administracion?q=Ajedrez&estado=DISPONIBLE&desplegar=1'
        html = self.cliente.get('/recursos/1/editar',query_string=dict(retorno=retorno),headers=cabeceras).get_data(as_text=True)
        self.assertIn('data-fragmento-inventario',html)
        self.assertNotIn('<html',html)
        self.assertNotIn('data-primer-bien',html)
        with patch.object(self.servicios['recursos'],'editar_recurso',return_value=1):
            respuesta = self.cliente.post('/recursos/1/editar',headers=cabeceras,data=dict(csrf_token='token',retorno=retorno))
            self.assertEqual(respuesta.location,retorno)
            respuesta = self.cliente.post('/recursos/1/editar',data=dict(csrf_token='token',retorno='https://otro.example/recursos/administracion'))
            self.assertEqual(respuesta.location,'/recursos/1')

    def test_error_modal_conserva_categoria_y_descripcion(self):
        with patch.object(self.servicios['recursos'],'editar_recurso',side_effect=ValueError('Datos incompletos.')):
            respuesta = self.cliente.post('/recursos/1/editar',headers={'X-Inventario-Dialogo':'1'},data=dict(
                csrf_token='token',id_categoria='1',nombre='Nuevo nombre',descripcion='Texto conservado'))
        self.assertEqual(respuesta.status_code,400)
        html=respuesta.get_data(as_text=True)
        self.assertIn('value="Nuevo nombre"',html)
        self.assertIn('Texto conservado',html)
        self.assertRegex(html,r'value="1"\s+selected')
        self.assertNotIn('<html',html)

    def test_editar_bien_separa_referencia_y_limita_fecha(self):
        with patch.object(self.servicios['bienes'],'consultar_bien_material',return_value=crear_bien_de_prueba()):
            html=self.cliente.get('/bienes/5/editar',headers={'X-Inventario-Dialogo':'1'}).get_data(as_text=True)
        self.assertIn('referencia-bien',html)
        campos=re.search(r'<div class="rejilla campos-inventario">(.*?)</div>',html,re.S)[1]
        self.assertNotIn('SR-2026-7F3K9Q',campos)
        self.assertRegex(campos,r'type="date"[^>]+max="\d{4}-\d{2}-\d{2}"')

    def test_ficha_no_ofrece_operaciones_bloqueadas(self):
        ficha=crear_ficha_de_bien_de_prueba(bien=crear_bien_de_prueba(estado='PRESTADO'),
            prestamo_pendiente=4,estados_cambio_manual=[],permite_mantenimiento=False,permite_prestar=False)
        with patch.object(self.servicios['bienes'],'consultar_detalle_bien_material',return_value=ficha):
            html=self.cliente.get('/bienes/5').get_data(as_text=True)
        self.assertNotIn('data-accion-bien',html)
        self.assertNotIn('id="enviar-mantenimiento"',html)
        self.assertNotIn('Prestar este bien',html)
        self.assertIn('Historial de movimientos',html)
        self.assertIn('Abrir préstamo #4',html)
