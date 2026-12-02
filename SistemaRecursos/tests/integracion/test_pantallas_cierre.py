"""Las pantallas nuevas del cierre se dibujan para cada rol sin base de datos."""

from datetime import date, datetime, timedelta
import unittest
from unittest.mock import patch

from app import create_app
from dominio.compartido.validacion import Conflicto, NoEncontrado
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba

AHORA = datetime(2026, 11, 24, 15, 0)


def crear_bien_de_prueba(**cambios):
    return dict(dict(
        id_bien=5, id_recurso=1, recurso='Laptop', codigo_inventario='LAP-5',
        identificador_sistema='SR-2026-7F3K9Q', numero_serie='PF3KX', fecha_adquisicion=date(2024, 3, 1),
        fecha_registro=AHORA, ubicacion='Lab 2', descripcion_bien=None, estado='DISPONIBLE',
        version='v', categoria='Equipos', id_categoria=1,
    ), **cambios)


def crear_ficha_de_bien_de_prueba(**cambios):
    return dict(dict(
        bien=crear_bien_de_prueba(), historial=[], prestamo_pendiente=None,
        permite_mantenimiento=True, permite_prestar=True, permite_eliminar=False,
        estados_cambio_manual=['DANADO', 'PERDIDO'], estados_recepcion_mantenimiento=[],
    ), **cambios)


def crear_solicitud_de_ampliacion_de_prueba(**cambios):
    return dict(dict(
        id_solicitud=9, id_prestamo=4, id_detalle=7, id_bien=5, codigo_inventario='LAP-5', recurso='Laptop',
        solicitante='Lucía Quispe', cantidad=2, unidad='DIAS', motivo='Sustentación',
        fecha_solicitud=AHORA, fecha_limite_anterior=AHORA, fecha_limite_devolucion=AHORA + timedelta(days=1),
        fecha_devolucion=None, fecha_regularizacion=None, estado='PENDIENTE', fecha_resolucion=None,
        resuelto_por=None, fecha_limite_nueva=None, observacion_resolucion=None,
    ), **cambios)


def crear_prestamo_de_prueba():
    return dict(
        id_prestamo=4, tipo_prestamo='INDIVIDUAL', estado_actual='ACTIVO', estado='ACTIVO',
        solicitante='Ana Prueba', dni_persona='20000001', fecha_entrega=AHORA, dni_encargado='10000002',
        observaciones='', participantes=[], historial=[],
        detalles=[dict(
            id_detalle=7, id_bien=5, codigo_inventario='LAP-5', recurso='Laptop', fecha_devolucion=None,
            fecha_regularizacion=None, estado_bien='PRESTADO', unidad_plazo='DIAS', ampliado=False,
            fecha_limite_devolucion=datetime(2099, 1, 1), condicion_entrega='BUENO', situacion_detalle='PENDIENTE',
            condicion_devolucion=None, observaciones_devolucion=None, estado_sancion=None,
            gravedad=None, id_sancion=None,
        )],
    )


def crear_reserva_de_prueba(**cambios):
    return dict(dict(
        id_reserva=6, dni_persona='20000001',
        solicitante='Ana Prueba', estado='EN_ESPERA', ventana_atencion='FUTURA',
        fecha_solicitud=AHORA, fecha_requerida=AHORA + timedelta(days=1),
        fecha_limite_vencimiento=AHORA + timedelta(days=2), fecha_preparacion=None,
        id_prestamo_ref=None, salida_solicitada=False,
        observaciones='', historial=[], participantes=[],
        bienes=[dict(id_detalle_reserva=8, id_recurso=1, recurso='Laptop', codigo_inventario=None)],
    ), **cambios)


class PantallasCierreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('app.obtener_clave_de_sesion_flask', return_value='pruebas-pantallas'):
            cls.app = create_app(dict(TESTING=True))
        cls.servicios = cls.app.extensions['servicios']

    def crear_cliente_para_rol(self, rol):
        return crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba(rol))

    def test_ficha_del_bien_muestra_identificador_y_mantenimiento(self):
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        with patch.object(self.servicios['bienes'], 'consultar_detalle_bien_material',
                          return_value=crear_ficha_de_bien_de_prueba()):
            html = cliente.get('/bienes/5').get_data(as_text=True)
        self.assertIn('SR-2026-7F3K9Q', html)
        self.assertIn('Número de serie', html)
        self.assertIn('Enviar a mantenimiento', html)
        registro = dict(fecha=AHORA, observacion='Pantalla', estado_anterior='DISPONIBLE',
                        estado_nuevo='MANTENIMIENTO', registrado_por='Admin', entregado_a='Taller escolar')
        with patch.object(self.servicios['bienes'], 'consultar_detalle_bien_material',
                          return_value=crear_ficha_de_bien_de_prueba(bien=crear_bien_de_prueba(estado='MANTENIMIENTO'),
                                                    historial=[registro], permite_mantenimiento=False,
                                                    permite_prestar=False, estados_cambio_manual=[],
                                                    estados_recepcion_mantenimiento=['DISPONIBLE', 'DANADO'])):
            html = cliente.get('/bienes/5').get_data(as_text=True)
        self.assertIn('Recibir de mantenimiento', html)
        self.assertIn('Entregado a: Taller escolar', html)

    def test_lista_de_solicitudes_para_el_encargado(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        with patch.object(self.servicios['ampliaciones'], 'consultar_solicitudes_ampliacion',
                          return_value=[crear_solicitud_de_ampliacion_de_prueba(), crear_solicitud_de_ampliacion_de_prueba(id_solicitud=10, estado='APROBADA',
                                                              fecha_limite_nueva=AHORA)]):
            respuesta = cliente.get('/ampliaciones/solicitudes')
        html = respuesta.get_data(as_text=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Aprobar', html)
        self.assertIn('Sustentación', html)

    def test_usuario_ve_el_formulario_para_solicitar_ampliacion(self):
        cliente = self.crear_cliente_para_rol('USUARIO')
        with patch.object(self.servicios['prestamos'], 'consultar_prestamo', return_value=crear_prestamo_de_prueba()), \
                patch.object(self.servicios['ampliaciones'], 'consultar_solicitudes_ampliacion', return_value=[]):
            html = cliente.get('/prestamos/4').get_data(as_text=True)
        self.assertIn('data-abrir-dialogo="solicitud-bien-7"', html)
        self.assertIn('Enviar solicitud', html)
        self.assertNotIn('Ampliar plazo', html)

    def test_usuario_ve_solicitud_pendiente_sin_otro_formulario_para_el_mismo_bien(self):
        cliente = self.crear_cliente_para_rol('USUARIO')
        with patch.object(self.servicios['prestamos'], 'consultar_prestamo', return_value=crear_prestamo_de_prueba()), \
                patch.object(self.servicios['ampliaciones'], 'consultar_solicitudes_ampliacion',
                             return_value=[crear_solicitud_de_ampliacion_de_prueba()]):
            respuesta = cliente.get('/prestamos/4')
        html = respuesta.get_data(as_text=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Solicitudes de ampliación', html)
        self.assertIn('Pendiente', html)
        self.assertNotIn('data-abrir-dialogo="solicitud-bien-7"', html)
        self.assertNotIn('<dialog id="solicitud-bien-7"', html)
        self.assertNotIn('En revisión', html)

    def test_encargado_ve_paneles_solo_con_bienes_aptos(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        prestamo = crear_prestamo_de_prueba()
        prestamo['dni_persona'] = '20000002'
        bien = prestamo['detalles'][0]
        bien['causas_evaluables'] = ['CUSTODIA']
        paneles = ('data-abrir-dialogo="ampliacion-bien-7"', 'data-abrir-dialogo="perdida-bien-7"',
                   'data-abrir-dialogo="evaluacion-bien-7"')
        with patch.object(self.servicios['prestamos'], 'consultar_prestamo', return_value=prestamo), \
                patch.object(self.servicios['ampliaciones'], 'consultar_solicitudes_ampliacion',
                             return_value=[]):
            pendiente = cliente.get('/prestamos/4').get_data(as_text=True)
            bien.update(fecha_devolucion=AHORA, estado_bien='DANADO', condicion_devolucion='DANADO', causas_evaluables=['DANIO'])
            danado = cliente.get('/prestamos/4').get_data(as_text=True)
            bien.update(id_sancion=8, estado_sancion='ACTIVA', gravedad='GRAVE', causas_evaluables=[])
            sancionado = cliente.get('/prestamos/4').get_data(as_text=True)
        for panel in paneles:
            self.assertIn(panel, pendiente)
            self.assertNotIn(panel, sancionado)
        self.assertNotIn(paneles[0], danado)
        self.assertNotIn(paneles[1], danado)
        self.assertIn(paneles[2], danado)
        self.assertNotIn('<option value="PERDIDA">', pendiente)
        self.assertNotIn('<option value="DANIO">', pendiente)
        self.assertIn('<option value="DANIO">', danado)
        self.assertIn('Gestionar sanción', sancionado)

    def test_inicio_muestra_solicitudes_y_reservas_pendientes(self):
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        with patch.object(self.servicios['prestamos'], 'consultar_resumen_prestamos', return_value={}), \
                patch.object(self.servicios['reservas'], 'contar_reservas_pendientes', return_value=2), \
                patch.object(self.servicios['ampliaciones'], 'contar_solicitudes_ampliacion_pendientes',
                             return_value=237):
            html = cliente.get('/').get_data(as_text=True)
        self.assertIn('237 solicitudes de ampliación', html)
        self.assertIn('Reservas pendientes', html)
        self.assertIn('/reservas?estado=PENDIENTES', html)

    def test_error_al_evaluar_falta_recupera_el_formulario_de_su_bien(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        accion = '/sanciones/prestamos/4/detalles/7'
        sanciones = self.servicios['sanciones']
        prestamo = crear_prestamo_de_prueba()
        prestamo['detalles'][0]['causas_evaluables'] = ['DANIO']
        prestamo['dni_persona'] = '20000002'
        with patch.object(self.servicios['prestamos'], 'consultar_prestamo', return_value=prestamo), \
                patch.object(self.servicios['ampliaciones'], 'consultar_solicitudes_ampliacion',
                             return_value=[]):
            for error, codigo in ((ValueError('Confirma el daño.'), 400), (Conflicto('Recibe primero el bien.'), 409)):
                with self.subTest(codigo=codigo), \
                        patch.object(sanciones, 'evaluar_falta_en_detalle_prestamo', side_effect=error):
                    respuesta = cliente.post(accion, data=dict(csrf_token='token', causa='DANIO', motivo='Pantalla rota'))
                html = respuesta.get_data(as_text=True)
                self.assertEqual(respuesta.status_code, codigo)
                self.assertIn(str(error), html)
                self.assertIn('data-abrir-dialogo="evaluacion-bien-7"', html)
                self.assertIn(f'action="{accion}"', html)
                self.assertIn('"motivo": ["Pantalla rota"]', html)

    def test_rechazo_invalido_desde_ficha_se_puede_reintentar(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        ampliaciones = self.servicios['ampliaciones']
        accion = '/ampliaciones/solicitudes/9/rechazar'
        prestamo = dict(crear_prestamo_de_prueba(), dni_persona='20000002')
        with patch.object(self.servicios['prestamos'], 'consultar_prestamo', return_value=prestamo), \
                patch.object(ampliaciones, 'consultar_solicitudes_ampliacion',
                             return_value=[crear_solicitud_de_ampliacion_de_prueba()]):
            respuesta = cliente.post(accion, data=dict(csrf_token='token', volver='/prestamos/4', observacion=' '))
            html = respuesta.get_data(as_text=True)
            self.assertEqual(respuesta.status_code, 400)
            self.assertIn('Historial del préstamo', html)
            self.assertIn('Motivo del rechazo', html)
            self.assertEqual(html.count('name="volver" value="/prestamos/4"'), 2)
            self.assertNotIn(f'name="volver" value="{accion}"', html)
            with patch.object(ampliaciones, 'rechazar_solicitud_ampliacion'):
                reintento = cliente.post(accion, data=dict(csrf_token='token', volver='/prestamos/4', observacion='Hay reserva'))
            self.assertEqual((reintento.status_code, reintento.location), (302, '/prestamos/4'))
            self.assertEqual(cliente.get(reintento.location).status_code, 200)

    def test_conflicto_de_ampliacion_muestra_el_estado_actual_en_la_ficha(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        ampliaciones = self.servicios['ampliaciones']
        resuelta = crear_solicitud_de_ampliacion_de_prueba(estado='RECHAZADA', observacion_resolucion='Venció el plazo.')
        prestamo = dict(crear_prestamo_de_prueba(), dni_persona='20000002')
        with patch.object(self.servicios['prestamos'], 'consultar_prestamo', return_value=prestamo), \
                patch.object(ampliaciones, 'consultar_solicitudes_ampliacion', return_value=[resuelta]):
            for accion in ('aprobar', 'rechazar'):
                with self.subTest(accion=accion), patch.object(ampliaciones, f'{accion}_solicitud_ampliacion',
                                                               side_effect=Conflicto('La solicitud ya fue resuelta.')):
                    respuesta = cliente.post(f'/ampliaciones/solicitudes/9/{accion}', data=dict(
                        csrf_token='token', volver='/prestamos/4', observacion='Hay reserva',
                    ))
                html = respuesta.get_data(as_text=True)
                self.assertEqual(respuesta.status_code, 409)
                self.assertIn('Historial del préstamo', html)
                self.assertIn('Venció el plazo.', html)
                self.assertNotIn(f'action="/ampliaciones/solicitudes/9/{accion}"', html)

    def test_vista_previa_de_ampliacion_informa_los_errores_en_json(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        for error, codigo in ((NoEncontrado('Detalle inexistente.'), 404),
                              (ValueError('Cantidad inválida.'), 400), (Conflicto('La fecha límite de devolución cambió.'), 409)):
            with self.subTest(codigo=codigo), patch.object(self.servicios['ampliaciones'],
                                                           'previsualizar_ampliacion_prestamo', side_effect=error):
                respuesta = cliente.get('/prestamos/4/detalles/7/ampliacion-previa')
            self.assertEqual(respuesta.status_code, codigo)
            self.assertEqual(respuesta.get_json(), {'error': str(error)})

    def test_usuario_previsualiza_sin_permiso_de_gestion_y_errores_de_titularidad_son_403(self):
        cliente = self.crear_cliente_para_rol('USUARIO')
        servicio = self.servicios['ampliaciones']
        ruta = '/prestamos/4/detalles/7/ampliacion-previa'
        with patch.object(servicio, 'previsualizar_ampliacion_prestamo', return_value=AHORA) as previa:
            respuesta = cliente.get(ruta, query_string=dict(cantidad=1, unidad='DIAS', solicitud=1))
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('fecha_limite_nueva', respuesta.get_json())
            self.assertIs(previa.call_args.args[2]['es_solicitud'], True)
        with patch.object(servicio, 'consultar_condiciones_ampliacion', return_value=dict(cantidad_maxima=2, unidad='HORAS')):
            self.assertEqual(cliente.get(ruta+'?condiciones=1').get_json(), dict(cantidad_maxima=2, unidad='HORAS'))
        with patch.object(servicio, 'consultar_condiciones_ampliacion', side_effect=PermissionError('Solo el solicitante.')):
            self.assertEqual(cliente.get(ruta+'?condiciones=1').status_code, 403)

    def test_rechazo_desde_listado_recupera_dialogo_y_conserva_pestana(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        servicio = self.servicios['ampliaciones']
        ruta = '/ampliaciones/solicitudes/9/rechazar'
        with patch.object(servicio, 'consultar_solicitudes_ampliacion', return_value=[crear_solicitud_de_ampliacion_de_prueba(dni_solicitante='20000001', fecha_limite_estimada=AHORA)]), patch.object(servicio, 'rechazar_solicitud_ampliacion', side_effect=ValueError('Motivo obligatorio.')):
            respuesta = cliente.post(ruta, data=dict(csrf_token='token', estado_lista='', observacion=''))
            html = respuesta.get_data(as_text=True)
            self.assertEqual(respuesta.status_code, 400)
            self.assertIn('id="rechazo-solicitud-9"', html)
            self.assertIn('data-abrir-dialogo="rechazar-solicitud-9"', html)
            self.assertIn('DNI: 20000001', html)
            self.assertIn('Nueva fecha límite estimada', html)
            self.assertNotIn('>Resolver<', html)
        with patch.object(servicio, 'rechazar_solicitud_ampliacion'):
            respuesta = cliente.post(ruta, data=dict(csrf_token='token', estado_lista='', observacion='Hay reserva.'))
            self.assertEqual(respuesta.location, '/ampliaciones/solicitudes?estado=')

    def test_reserva_cerrada_muestra_resultado_si_tiene_prestamo(self):
        cliente = self.crear_cliente_para_rol('USUARIO')
        for estado, prestamo in (('CANCELADA', None), ('RECHAZADA', None), ('EXPIRADA', None),
                                  ('ATENDIDA', None), ('ATENDIDA', 4)):
            with self.subTest(estado=estado, prestamo=prestamo), \
                    patch.object(self.servicios['reservas'], 'consultar_reserva',
                                 return_value=crear_reserva_de_prueba(estado=estado, id_prestamo_ref=prestamo)), \
                    patch.object(self.servicios['reservas'], 'consultar_recursos_para_reserva', return_value=[]):
                respuesta = cliente.get('/reservas/6')
                html = respuesta.get_data(as_text=True)
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual('Resultado de la reserva' in html, prestamo is not None)
                self.assertEqual('href="/prestamos/4">Ver préstamo</a>' in html, prestamo is not None)
                self.assertIn('Historial de la reserva', html)

    def test_encargado_ve_la_entrega_si_el_bien_esta_preparado(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        reserva = crear_reserva_de_prueba()
        with patch.object(self.servicios['reservas'], 'consultar_reserva', return_value=reserva), \
                patch.object(self.servicios['reservas'], 'consultar_recursos_para_reserva', return_value=[]):
            en_espera = cliente.get('/reservas/6').get_data(as_text=True)
            reserva['estado'] = 'LISTA_PARA_RETIRO'
            preparada = cliente.get('/reservas/6').get_data(as_text=True)
            reserva['ventana_atencion'] = 'VENCIDA'
            vencida = cliente.get('/reservas/6').get_data(as_text=True)
        self.assertIn('Fecha requerida de retiro', en_espera)
        self.assertIn('<button>Preparar bienes</button>', en_espera)
        self.assertNotIn('action="/reservas/6/entregar"', en_espera)
        self.assertIn('Fecha requerida de retiro', preparada)
        self.assertIn('action="/reservas/6/entregar"', preparada)
        self.assertIn('<button>Entregar y registrar préstamo</button>', preparada)
        self.assertNotIn('action="/reservas/6/entregar"', vencida)

    def test_politicas_muestra_el_permiso_de_salida_en_cada_celda(self):
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        politicas = self.servicios['politicas']
        politica = dict(id_politica=1, id_categoria=1, tipo_persona='ESTUDIANTE',
                        plazo_maximo=3, unidad_plazo='DIAS', permite_salida=True, version='v')
        with patch.object(self.servicios['recursos'], 'consultar_categorias',
                          return_value=[dict(id_categoria=1, nombre='Equipos')]), \
                patch.object(politicas, 'consultar_politicas_prestamo', return_value=[politica]), \
                patch.object(politicas, 'consultar_horario_y_plazos_de_reserva', return_value={}), \
                patch.object(politicas, 'consultar_limites_articulos', return_value=[]):
            respuesta = cliente.get('/politicas')
        html = respuesta.get_data(as_text=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Horario de atención', html)
        self.assertIn('Hora local de Lima.', html)
        self.assertIn('Límite de bienes por persona', html)
        self.assertIn('Plazos de reserva', html)
        self.assertEqual(html.count('<button type="submit" form="configuracion-general">'), 1)
        self.assertIn('action="/politicas/1/editar"', html)
        self.assertIn('action="/politicas/nueva"', html)
        self.assertEqual(html.count('type="checkbox" name="permite_salida"'), 3)
        self.assertEqual(html.count('Permite salida de la institución'), 3)
        self.assertEqual(html.count('name="permite_salida" value="1" checked'), 1)
        self.assertNotIn('Editar política', html)
        self.assertNotIn('Configurar política', html)
        self.assertIn('Cómo se calculan los plazos', html)

    def test_politicas_guarda_la_casilla_al_crear_o_editar(self):
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        politicas = self.servicios['politicas']
        casos = (
            ('/politicas/nueva', 'registrar_politica_prestamo', 'registrar-politica'),
            ('/politicas/1/editar', 'editar_politica_prestamo', 'editar-politica'),
        )
        for ruta, operacion, formulario in casos:
            for marcado in (True, False):
                with self.subTest(ruta=ruta, marcado=marcado), patch.object(politicas, operacion) as guardar:
                    datos = dict(csrf_token='token', version='v', id_categoria='1', tipo_persona='ESTUDIANTE',
                                 plazo_maximo='3', unidad_plazo='DIAS', _formulario=formulario)
                    if marcado:
                        datos['permite_salida'] = '1'
                    respuesta = cliente.post(ruta, data=datos)
                    self.assertEqual((respuesta.status_code, respuesta.location), (302, '/politicas'))
                    guardar.assert_called_once()
                    self.assertIs(guardar.call_args.args[-2]['permite_salida'], marcado)

    def test_politicas_conserva_la_casilla_desmarcada_tras_un_error(self):
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        politicas = self.servicios['politicas']
        politica = dict(id_politica=1, id_categoria=1, tipo_persona='ESTUDIANTE',
                        plazo_maximo=3, unidad_plazo='DIAS', permite_salida=True)
        with patch.object(self.servicios['recursos'], 'consultar_categorias',
                          return_value=[dict(id_categoria=1, nombre='Equipos')]), \
                patch.object(politicas, 'consultar_politica_prestamo', return_value=(politica, 'v')), \
                patch.object(politicas, 'editar_politica_prestamo', side_effect=ValueError('Plazo inválido.')):
            respuesta = cliente.post('/politicas/1/editar', data=dict(
                csrf_token='token', version='v', id_categoria='1', tipo_persona='ESTUDIANTE',
                plazo_maximo='0', unidad_plazo='DIAS', _formulario='editar-politica',
            ))
        html = respuesta.get_data(as_text=True)
        self.assertEqual(respuesta.status_code, 400)
        self.assertRegex(html, r'<input name="permite_salida"\s+type="checkbox"\s+value="1"\s*>')


if __name__ == '__main__':
    unittest.main()
