"""Disponibilidad resumida en las tarjetas del catalogo."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from app import create_app
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba


class CatalogoRecursoTest(unittest.TestCase):
    def mostrar_condiciones(self,rol,*,sin_politica_docente=False):
        app = create_app(dict(TESTING=True,SECRET_KEY='condiciones-prueba'))
        servicios = app.extensions['servicios']
        cliente = crear_cliente_con_sesion_simulada(self,app,crear_cuenta_de_prueba(rol))
        recurso = dict(id_recurso=1,id_categoria=2,nombre='Cable',marca='',modelo='',descripcion='Audiovisual')
        politicas = [dict(id_politica=n,id_categoria=2,tipo_persona=tipo,plazo_maximo=n,
                          unidad_plazo='HORAS',permite_salida=tipo=='DOCENTE')
                     for n,tipo in enumerate(('ESTUDIANTE','DOCENTE','ADMINISTRATIVO'),1)
                     if not (sin_politica_docente and tipo=='DOCENTE')]
        with patch.object(servicios['recursos'],'consultar_recurso',return_value=recurso), \
                patch.object(servicios['recursos'],'consultar_categoria',return_value=dict(nombre='Cables')), \
                patch.object(servicios['bienes'],'consultar_bienes_materiales',return_value=[]), \
                patch.object(servicios['politicas'],'consultar_politicas_prestamo',return_value=politicas), \
                patch.object(servicios['personas'],'consultar_persona',return_value=(
                    SimpleNamespace(tipo=SimpleNamespace(value='DOCENTE')),'v')) as consultar_persona:
            respuesta = cliente.get('/recursos/1')
        self.assertEqual(respuesta.status_code,200)
        return respuesta.get_data(as_text=True),consultar_persona

    def test_usuario_ve_condiciones_de_su_tipo_institucional(self):
        html,consultar = self.mostrar_condiciones('USUARIO')
        consultar.assert_called_once_with('20000001')
        self.assertIn('2 horas',html)
        self.assertIn('Permite salida de la institución',html)
        self.assertNotIn('1 hora',html)
        self.assertNotIn('3 horas',html)
        self.assertNotIn('Condiciones de préstamo</summary>',html)

    def test_gestores_despliegan_las_condiciones_de_los_tres_tipos(self):
        for rol in ('ADMINISTRADOR','ENCARGADO_PRESTAMOS'):
            with self.subTest(rol=rol):
                html,consultar = self.mostrar_condiciones(rol)
                consultar.assert_not_called()
                self.assertIn('<details class="condiciones-recurso">',html)
                self.assertIn('Condiciones de préstamo</summary>',html)
                for tipo in ('Estudiante','Docente','Administrativo'):
                    self.assertIn(tipo,html)

    def test_tipo_sin_politica_muestra_el_aviso(self):
        html,_ = self.mostrar_condiciones('USUARIO',sin_politica_docente=True)
        self.assertIn('Sin política de préstamo configurada',html)

    def test_tarjetas_muestran_una_disponibilidad_y_ver_detalle(self):
        app = create_app(dict(TESTING=True, SECRET_KEY='catalogo-prueba'))
        servicios = app.extensions['servicios']
        cliente = crear_cliente_con_sesion_simulada(self,app,crear_cuenta_de_prueba('USUARIO'))
        recursos = [dict(id_recurso=n,nombre='Ajedrez',categoria='Juegos',marca='',modelo='',
                         total=total,disponibles=disponibles)
                    for n,(disponibles,total) in enumerate(((3,3),(0,1),(0,0)),1)]
        with patch.object(servicios['recursos'],'consultar_recursos',return_value=recursos) as consultar, \
                patch.object(servicios['recursos'],'consultar_categorias',return_value=[]):
            html = cliente.get('/recursos').get_data(as_text=True)
            consultar.assert_called_once_with({'solo_disponibles': False})
            filtrado = cliente.get('/recursos?solo_disponibles=1').get_data(as_text=True)
            consultar.assert_called_with({'solo_disponibles': True})
        self.assertRegex(filtrado, r'value="1"\s+selected>Con bienes disponibles')
        self.assertIn('3/3 disponibles',html)
        self.assertIn('0/1 disponibles',html)
        self.assertIn('Sin bienes registrados',html)
        self.assertEqual(html.count('Ver detalle</a>'),3)
