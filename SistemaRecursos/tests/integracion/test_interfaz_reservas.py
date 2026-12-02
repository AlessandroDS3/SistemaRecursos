from copy import deepcopy
from datetime import datetime
from urllib.parse import urlsplit, parse_qs
import unittest
from unittest.mock import patch
from werkzeug.datastructures import MultiDict

from app import create_app
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba
from tests.integracion.test_pantallas_cierre import crear_reserva_de_prueba, AHORA
from tests.integracion.test_interfaz_prestamos import FormulariosHTML


class InterfazReservasTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(dict(TESTING=True, SECRET_KEY='reservas-interfaz'))
        self.servicio = self.app.extensions['servicios']['reservas']
        self.cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('ADMINISTRADOR'))
        self.reserva = crear_reserva_de_prueba(dni_persona='20000002')
        self.recursos = [dict(id_recurso=1, nombre='Cámara', plazo_maximo=3, unidad_plazo='DIAS', permite_salida=False), dict(id_recurso=2, nombre='Micrófono', plazo_maximo=5, unidad_plazo='DIAS', permite_salida=True)]
        self.enterContext(patch.object(self.servicio, 'consultar_reserva', side_effect=lambda *a: deepcopy(self.reserva)))
        self.enterContext(patch.object(self.servicio, 'consultar_recursos_para_reserva', return_value=self.recursos))

    def test_listado_conserva_terminologia_y_filtros_y_acciones_por_estado(self):
        reservas = [dict(self.reserva, id_reserva=i, estado=estado, recursos='Cámara', cantidad_bienes=1, posicion=2) for i,estado in enumerate(('EN_ESPERA','LISTA_PARA_RETIRO','ATENDIDA'),1)]
        with patch.object(self.servicio, 'consultar_reservas', return_value=reservas):
            html = self.cliente.get('/reservas?q=camara&estado=PENDIENTES').get_data(as_text=True)
        for texto in ('Vencimiento','Fecha requerida de retiro','Recursos solicitados','>Atender</a>','>Entregar</a>','>Ver</a>','Posición en cola: 2'):
            self.assertIn(texto, html)
        self.assertNotIn('>Buscar recurso</a>', html)
        self.assertIn('volver=/reservas?q%3Dcamara%26estado%3DPENDIENTES', html)

    def test_error_de_registro_recupera_filas_distintas_modalidad_y_condiciones(self):
        datos = MultiDict([('csrf_token','token'),('id_recurso','1'),('cantidad','2'),('id_recurso','2'),('cantidad','3'),('tipo_reserva','GRUPAL'),('participantes','20000003'),('observaciones','Práctica'),('acepta_condiciones','1'),('fecha_requerida','2026-12-01T10:00')])
        with patch.object(self.servicio, 'registrar_reserva', side_effect=ValueError('Cupo insuficiente.')) as registrar:
            respuesta = self.cliente.post('/reservas/nueva', data=datos)
        reserva = registrar.call_args.args[0]
        self.assertEqual(reserva['recursos'], [(1, 2), (2, 3)])
        self.assertEqual(reserva['participantes'], ['20000003'])
        self.assertEqual(reserva['fecha_requerida'], datetime(2026, 12, 1, 15))
        self.assertIs(reserva['acepta_condiciones'], True)
        html = respuesta.get_data(as_text=True)
        self.assertEqual(respuesta.status_code,400)
        self.assertIn('value="20000003"',html)
        self.assertIn('value="2" required',html)
        self.assertIn('value="3" required',html)
        self.assertIn('Práctica',html)
        self.assertIn('data-buscador-recurso',html)
        self.assertIn('Salida de la institución: permitida',html)
        self.assertNotIn('name="salida_solicitada"',html)

    def test_usuario_puede_buscar_participantes_desde_la_reserva(self):
        cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('USUARIO'))
        personas = [dict(dni='20000002', nombre_completo='Diego Prueba')]
        with patch.object(self.servicio.repositorio, 'buscar_participantes', return_value=personas) as buscar:
            html = cliente.get('/reservas/nueva').get_data(as_text=True)
            self.assertIn('Buscar por DNI, nombre o apellido', html)
            self.assertIn('data-url="/reservas/participantes"', html)
            self.assertEqual(cliente.get('/reservas/participantes?q=D').json, [])
            buscar.assert_not_called()
            respuesta = cliente.get('/reservas/participantes', query_string={'q': 'Prueba Diego'})
            self.assertEqual(respuesta.json, personas)
            buscar.assert_called_once_with('20000001', 'Prueba Diego')
        sin_sesion = self.app.test_client().get('/reservas/participantes?q=Diego')
        self.assertEqual(sin_sesion.status_code, 302)

    def test_ficha_agrupa_cantidades_y_conserva_ids_y_politica_aplicada(self):
        bien = self.reserva['bienes'][0]
        bien.update(id_bien=85, codigo_inventario='CAM-85', identificador_sistema='SR-CAM-85', plazo_maximo_aplicado=7, unidad_plazo_aplicada='DIAS', permite_salida_aplicada=True)
        self.reserva['bienes'].append(dict(bien,id_detalle_reserva=9,id_bien=86,codigo_inventario='CAM-86',identificador_sistema='SR-CAM-86'))
        self.reserva.update(estado='ATENDIDA',id_prestamo_ref=12)
        html = self.cliente.get('/reservas/6').get_data(as_text=True)
        for texto in ('ID bien: 85','SR-CAM-85','ID detalle: 9','CAM-86','7 dias','>Permitida</td>','/prestamos/12','<td>2</td>'):
            self.assertIn(texto,html)
        self.assertNotIn('data-abrir-dialogo=',html)

    def test_entrega_solo_en_dialogo_y_autorizacion_solo_si_participa(self):
        self.reserva.update(estado='LISTA_PARA_RETIRO', participantes=['20000001'])
        self.reserva['bienes'][0].update(id_bien=85,codigo_inventario='CAM-85')
        html = self.cliente.get('/reservas/6').get_data(as_text=True)
        self.assertIn('data-abrir-dialogo="entregar-reserva"',html)
        self.assertIn('id="entregar-reserva"',html)
        self.assertNotIn('<dialog open',html)
        self.assertIn('name="autorizacion"',html)
        self.assertIn('observacion_entrega_85',html)
        formas = FormulariosHTML(html)
        self.assertEqual((formas.maxima,formas.profundidad),(1,0))
        self.reserva['participantes'] = []
        self.assertNotIn('name="autorizacion"',self.cliente.get('/reservas/6').get_data(as_text=True))

    def test_acciones_recuperan_dialogo_y_preservan_filtros(self):
        with patch.object(self.servicio, 'cambiar_estado_reserva', side_effect=ValueError('Motivo obligatorio.')) as cambiar:
            respuesta = self.cliente.post('/reservas/6/rechazar',data=dict(csrf_token='token',motivo='',volver='/reservas?q=camara&estado=EN_ESPERA'))
        self.assertEqual(cambiar.call_args.args[:3], (6, 'rechazar', {'motivo': ''}))
        self.assertEqual(respuesta.status_code,400)
        self.assertIn('"formulario": "formulario-rechazar-reserva"',respuesta.get_data(as_text=True))
        with patch.object(self.servicio, 'cambiar_estado_reserva', return_value=None) as cambiar:
            respuesta = self.cliente.post('/reservas/6/cancelar',data=dict(csrf_token='token',volver='/reservas?q=camara&estado=EN_ESPERA'))
        self.assertEqual(cambiar.call_args.args[:3], (6, 'cancelar', {'motivo': None}))
        self.assertEqual(parse_qs(urlsplit(respuesta.location).query)['volver'],['/reservas?q=camara&estado=EN_ESPERA'])
        with patch.object(self.servicio, 'cambiar_estado_reserva', return_value=None):
            respuesta = self.cliente.post('/reservas/6/cancelar',data=dict(csrf_token='token',volver='https://externo.example/reservas'))
        self.assertEqual(respuesta.location,'/reservas/6')

    def test_solo_rechazo_pide_motivo_y_vencida_no_ofrece_entrega(self):
        vigente = self.cliente.get('/reservas/6').get_data(as_text=True)
        self.assertNotIn('id="expirar-reserva"', vigente)
        self.reserva.update(estado='LISTA_PARA_RETIRO',ventana_atencion='VENCIDA')
        html = self.cliente.get('/reservas/6').get_data(as_text=True)
        self.assertNotIn('data-abrir-dialogo="entregar-reserva"',html)
        self.assertIn('data-abrir-dialogo="expirar-reserva"',html)
        self.assertEqual(html.count('name="motivo"'),1)
        self.assertNotIn('data-confirmar=',html)

    def test_reserva_cerrada_resume_transicion_del_historial_y_conserva_bien(self):
        self.reserva.update(ventana_atencion='VENCIDA')
        self.reserva['bienes'][0].update(id_bien=85, codigo_inventario='CAM-85', identificador_sistema='SR-CAM-85')
        casos = (
            ('RECHAZADA', 'El solicitante tiene una sanción activa.', 'Ana Prueba', '20000001', 'DNI: 20000001'),
            ('EXPIRADA', 'No retiró el bien preparado.', None, None, 'Sistema'),
            ('CANCELADA', '', 'Ana Prueba', '20000001', 'DNI: 20000001'),
            ('ATENDIDA', 'Préstamo #12 entregado.', 'Ana Prueba', '20000001', 'DNI: 20000001'),
        )
        for estado, motivo, responsable, dni, identificacion in casos:
            with self.subTest(estado=estado):
                cierre = dict(estado_anterior='LISTA_PARA_RETIRO', estado_nuevo=estado, fecha=AHORA,
                              registrado_por=responsable, dni_responsable=dni, observacion=motivo)
                anotacion = dict(cierre, estado_anterior=estado, observacion='Anotación posterior al cierre')
                self.reserva.update(estado=estado, historial=[anotacion, cierre])
                html = self.cliente.get('/reservas/6').get_data(as_text=True)
                resumen = html.split('<h3>Cierre de la reserva</h3>', 1)[1].split('</section>', 1)[0]
                self.assertIn(motivo or 'Sin motivo registrado', resumen)
                self.assertIn('24/11/2026 10:00', resumen)
                self.assertIn(identificacion, resumen)
                if responsable:
                    self.assertIn(responsable, resumen)
                self.assertNotIn('Anotación posterior al cierre', resumen)
                self.assertIn('SR-CAM-85', html)
                self.assertNotIn('data-abrir-dialogo=', html)
        self.reserva.update(estado='EXPIRADA', historial=[])
        html = self.cliente.get('/reservas/6').get_data(as_text=True)
        self.assertIn('Sin registro de cierre en el historial.', html)
