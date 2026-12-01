"""Recepcion por seleccion y operaciones por bien, sin modificar datos reales."""
from datetime import datetime
from html.parser import HTMLParser
import re
import unittest
from unittest.mock import patch

from app import create_app
from dominio.compartido.validacion import Conflicto
from tests.integracion.test_pantallas_cierre import crear_prestamo_de_prueba, AHORA
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba


class FormulariosHTML(HTMLParser):
    def __init__(self,html):
        super().__init__()
        self.profundidad=0
        self.maxima=0
        self.feed(html)

    def handle_starttag(self,tag,atributos):
        if tag=='form':
            self.profundidad+=1
            self.maxima=max(self.maxima,self.profundidad)

    def handle_endtag(self,tag):
        if tag=='form':
            self.profundidad-=1


class InterfazPrestamosTest(unittest.TestCase):
    def test_vista_previa_de_entrega_usa_horario_y_plazos_del_servidor(self):
        repositorio = self.servicios['politicas'].repositorio
        viernes = datetime(2026, 11, 27, 20)
        politicas = [
            dict(tipo_persona='ESTUDIANTE', id_categoria=1, plazo_maximo=2, unidad_plazo='HORAS', permite_salida=0),
            dict(tipo_persona='ESTUDIANTE', id_categoria=2, plazo_maximo=1, unidad_plazo='DIAS', permite_salida=1),
        ]
        with patch.object(repositorio, 'consultar_horario_y_plazos_de_reserva', return_value=dict(
            hora_apertura='08:00', hora_cierre='16:00', dias_atencion=31,
        )), patch.object(repositorio, 'consultar_politicas_prestamo', return_value=politicas), \
                patch.object(repositorio, 'consultar_fecha_actual', side_effect=[viernes, viernes.replace(hour=21)]):
            respuesta = self.cliente.get('/prestamos/condiciones-entrega')
            cerrada = self.cliente.get('/prestamos/condiciones-entrega')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.cache_control.no_store)
        previa = respuesta.get_json()
        self.assertIsNone(previa['impedimento'])
        self.assertEqual([p['fecha_limite'] for p in previa['politicas']],
                         ['2026-11-27T21:00:00+00:00', '2026-11-30T20:00:00+00:00'])
        self.assertEqual(cerrada.status_code, 200)
        self.assertIn('08:00 a 16:00', cerrada.get_json()['impedimento'])
        self.assertTrue(all(p['fecha_limite'] is None for p in cerrada.get_json()['politicas']))

    def test_registro_de_prestamo_envia_observaciones_por_bien_y_confirmaciones_booleanas(self):
        with patch.object(self.servicios['prestamos'], 'registrar_prestamo', return_value=4) as registrar:
            respuesta = self.cliente.post('/prestamos/nuevo', data=dict(
                csrf_token='token', dni_persona='20000002', bienes=['5', '8'], acepta_condiciones='1',
                salida_solicitada='0', observacion_entrega_5='Etiqueta rayada',
            ))
        self.assertEqual(respuesta.status_code, 302)
        datos = registrar.call_args.args[0]
        self.assertEqual(datos['bienes'], [5, 8])
        self.assertEqual(datos['observaciones_por_bien'], {5: 'Etiqueta rayada'})
        self.assertIs(datos['acepta_condiciones'], True)
        self.assertIs(datos['salida_solicitada'], False)

    def setUp(self):
        self.app=create_app(dict(TESTING=True,SECRET_KEY='prestamos-interfaz'))
        self.servicios=self.app.extensions['servicios']
        self.cliente=crear_cliente_con_sesion_simulada(self,self.app,crear_cuenta_de_prueba('ADMINISTRADOR'))
        self.prestamo=crear_prestamo_de_prueba()
        self.prestamo['dni_persona']='20000002'
        self.detalle=self.prestamo['detalles'][0]
        self.detalle['causas_evaluables']=['CUSTODIA']
        self.enterContext(patch.object(self.servicios['prestamos'],'consultar_prestamo',return_value=self.prestamo))
        self.enterContext(patch.object(self.servicios['ampliaciones'],'consultar_solicitudes_ampliacion',return_value=[]))

    def html(self):
        respuesta=self.cliente.get('/prestamos/4?volver=/prestamos?estado=PENDIENTES')
        self.assertEqual(respuesta.status_code,200)
        return respuesta.get_data(as_text=True)

    def test_recepcion_multiple_sin_condicion_preseleccionada_y_sin_formularios_anidados(self):
        self.prestamo['detalles'].append(dict(self.detalle,id_detalle=8,codigo_inventario='LAP-8'))
        html=self.html()
        self.assertEqual(html.count('data-registrar-recepcion'),1)
        self.assertEqual(len(re.findall(r'name="detalles"',html)),2)
        self.assertIn('<option value="">Seleccionar condición</option>',html)
        self.assertNotRegex(html,r'<option value="BUENO"[^>]*selected')
        self.assertEqual(html.count('data-campos-recepcion hidden'),4)
        self.assertIn('href="/bienes/5"',html)
        self.assertEqual(html.count('class="recepcion-condicion"'),2)
        self.assertNotIn('Acciones por bien',html)
        self.assertIn('data-abrir-dialogo="perdida-bien-7"',html)
        formularios=FormulariosHTML(html)
        self.assertEqual((formularios.maxima,formularios.profundidad),(1,0))

    def test_regularizado_no_ofrece_recepcion_ni_operaciones_vacias(self):
        self.detalle.update(fecha_regularizacion=AHORA,estado_bien='PERDIDO',situacion_detalle='REGULARIZADO',
                            causas_evaluables=[])
        self.prestamo['estado_actual']='REGULARIZADO'
        html=self.html()
        self.assertNotIn('name="detalles"',html)
        self.assertNotIn('data-registrar-recepcion',html)
        self.assertNotIn('menu-acciones-bien',html)
        self.assertIn('Reposición aceptada',html)
        self.assertIn('El original no fue devuelto',html)

    def test_perdido_recuperado_puede_seleccionarse_para_recepcion(self):
        self.detalle.update(estado_bien='PERDIDO',situacion_detalle='PERDIDO',causas_evaluables=[])
        html=self.html()
        self.assertIn('name="detalles"',html)
        self.assertIn('data-registrar-recepcion',html)
        self.assertNotIn('data-abrir-dialogo="perdida-bien-7"',html)

    def test_discrepancia_de_inventario_conserva_el_dialogo_y_bloquea_la_recepcion(self):
        self.detalle.update(estado_bien='MANTENIMIENTO', causas_evaluables=[])
        html = self.html()
        self.assertIn('El inventario no corresponde a una entrega pendiente.', html)
        self.assertIn('data-abrir-dialogo="discrepancia-bien-7"', html)
        self.assertIn('<dialog id="discrepancia-bien-7"', html)
        self.assertNotIn('name="detalles"', html)
        self.assertNotIn('data-registrar-recepcion', html)

    def test_rectificacion_solo_admin_ajeno_y_con_movimiento_verificado(self):
        self.detalle.update(fecha_devolucion=AHORA,condicion_devolucion='BUENO',puede_rectificar=True,causas_evaluables=[])
        self.assertIn('data-abrir-dialogo="rectificacion-bien-7"',self.html())
        self.detalle['puede_rectificar']=False
        self.assertNotIn('data-abrir-dialogo="rectificacion-bien-7"',self.html())
        self.detalle['puede_rectificar']=True
        self.prestamo['dni_persona']='20000001'
        self.assertNotIn('data-abrir-dialogo="rectificacion-bien-7"',self.html())

    def test_error_discrepancia_recupera_solo_su_dialogo_y_filtros(self):
        with patch.object(self.servicios['prestamos'],'registrar_discrepancia_devolucion',side_effect=ValueError('Indica la diferencia.')):
            respuesta=self.cliente.post('/prestamos/4/detalles/7/discrepancia',data=dict(
                csrf_token='token',motivo='Serie diferente',volver='/prestamos?estado=PENDIENTES'))
        html=respuesta.get_data(as_text=True)
        self.assertEqual(respuesta.status_code,400)
        self.assertIn('"formulario": "discrepancia-7"',html)
        self.assertIn('value="Serie diferente"',html)
        self.assertIn('name="volver" value="/prestamos?estado=PENDIENTES"',html)

    def test_listado_recibir_depende_de_pendientes_no_devueltos(self):
        base=dict(id_prestamo=4,solicitante='Ana',dni_persona='20000002',tipo_prestamo='INDIVIDUAL',
                  fecha_entrega=AHORA,proxima_fecha_limite_devolucion=None,total_bienes=2,devueltos=0)
        filas=[dict(base,id_prestamo=4,estado_actual='REGULARIZADO',pendientes=0),
               dict(base,id_prestamo=5,estado_actual='VENCIDO',pendientes=1)]
        with patch.object(self.servicios['prestamos'],'consultar_prestamos',return_value=filas):
            html=self.cliente.get('/prestamos?q=Ana&estado=PERDIDOS').get_data(as_text=True)
        self.assertEqual(html.count('>Recibir'),1)
        self.assertIn('#devolucion',html)
        self.assertIn('value="Ana"',html)
        self.assertIn('value="PERDIDOS"',html)
        self.assertNotIn('Mi historial completo',html)
        self.assertIn('<dialog id="autorizacion-propia"',html)
        self.assertIn('Registrar vencimientos',html)

    def test_autorizacion_emitida_y_error_conservan_regreso_filtrado(self):
        with patch.object(self.servicios['prestamos'],'autorizar_operacion_propia',return_value=42):
            respuesta=self.cliente.post('/prestamos/autorizaciones',data=dict(csrf_token='token',volver='/prestamos?q=Ana&estado=PENDIENTES'))
        self.assertEqual(respuesta.location,'/prestamos?q=Ana&estado=PENDIENTES')
        with self.cliente.session_transaction() as sesion:
            self.assertTrue(any('42' in texto and '24 horas' in texto for _,texto in sesion['_flashes']))
        with patch.object(self.servicios['prestamos'],'autorizar_operacion_propia',side_effect=Conflicto('Debe emitirla otro administrador.')), \
                patch.object(self.servicios['prestamos'],'consultar_prestamos',return_value=[]):
            respuesta=self.cliente.post('/prestamos/autorizaciones',data=dict(csrf_token='token',
                _formulario='autorizar-operacion',volver='/prestamos?q=Ana&estado=PERDIDOS',dni_operador='10000002'))
        html=respuesta.get_data(as_text=True)
        self.assertEqual(respuesta.status_code,409)
        self.assertIn('value="Ana"',html)
        self.assertIn('"formulario": "autorizar-operacion"',html)
