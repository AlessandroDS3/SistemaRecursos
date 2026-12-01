import json
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from app import create_app
from dominio.compartido.validacion import Conflicto, VersionDesactualizada
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL
from repositorio.recursos.repositorio_bien_material_sql import RepositorioBienMaterialSQL
from tests.integracion.test_pantallas_cierre import AHORA
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba


class InterfazSancionesTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(dict(TESTING=True, SECRET_KEY='sanciones-interfaz'))
        self.servicio = self.app.extensions['servicios']['sanciones']
        self.cliente = crear_cliente_con_sesion_simulada(self, self.app, crear_cuenta_de_prueba('ADMINISTRADOR'))
        self.sancion = dict(
            id_sancion=10, id_prestamo=15, id_detalle=6, dni_persona='20000002', solicitante='Ana Pérez', participantes=[],
            causa='DANIO', gravedad='GRAVE', estado='ACTIVA', id_recurso=25, id_bien=85, recurso='Tablet',
            codigo_inventario='TAB-85', identificador_sistema='SR-TAB-85', estado_bien='DANADO',
            fecha=AHORA, fecha_fin=AHORA, fecha_limite_devolucion=AHORA, fecha_devolucion=AHORA, fecha_regularizacion=None,
            condicion_devolucion='DANADO', dni_encargado_devolucion='20000003', permite_salida=False,
            motivo='Daño observado', historial=[], posible_perdida=True, revisar_custodia=True,
            revision_administrador=True,
        )
        repositorio = self.servicio.repositorio
        self.enterContext(patch.object(repositorio, 'consultar_detalle_sancion', side_effect=lambda _: self.sancion.copy()))
        self.enterContext(patch.object(repositorio, 'consultar_fecha_actual', return_value=AHORA))
        self.enterContext(patch.object(repositorio, 'consultar_historial_estado', return_value=[]))
        self.enterContext(patch.object(RepositorioPrestamoSQL, 'consultar_evaluacion_danio', return_value='ATRIBUIBLE'))
        self.prestamo_pendiente = self.enterContext(patch.object(
            RepositorioBienMaterialSQL, 'consultar_prestamo_pendiente', return_value=None,
        ))
        self.enterContext(patch.object(self.servicio, 'consultar_sanciones', return_value=[self.sancion]))
        self.enterContext(patch.object(self.servicio, 'consultar_configuracion_sanciones', return_value=(
            dict(dias_leve=14, dias_grave=180, dias_espera_perdida=7), 'version-actual',
        )))

    def test_reevaluacion_exige_elegir_causa_y_conserva_datos_y_filtros_tras_error(self):
        filtro = '?estado=ACTIVA&q=Ana'
        html = self.cliente.get('/sanciones/10' + filtro).get_data(as_text=True)
        dialogo = html.split('<dialog id="reevaluar-sancion"', 1)[1].split('</dialog>', 1)[0]
        self.assertIn('<option value="">Seleccionar causa</option>', dialogo)
        self.assertNotIn(' selected', dialogo)
        self.assertNotIn('<h2>Historial</h2>', html)
        datos = dict(csrf_token='token', causa='DANIO', gravedad='GRAVE', motivo='Daño durante el uso',
                     confirma_danio_atribuible='1')
        with patch.object(self.servicio, 'reevaluar_sancion', side_effect=Conflicto('Revisa la causa.')):
            respuesta = self.cliente.post('/sanciones/10/evaluar' + filtro, data=datos)
        self.assertEqual(respuesta.status_code, 409)
        html = respuesta.get_data(as_text=True)
        dialogo = html.split('<dialog id="reevaluar-sancion"', 1)[1].split('</dialog>', 1)[0]
        self.assertIn('Revisa la causa.', dialogo)
        self.assertIn('action="/sanciones/10/evaluar?estado=ACTIVA&amp;q=Ana"', dialogo)
        recuperacion = html.split('id="datos-formulario">', 1)[1].split('</script>', 1)[0]
        valores = json.loads(recuperacion)['valores']
        self.assertEqual(valores['motivo'], [datos['motivo']])
        self.assertEqual(valores['confirma_danio_atribuible'], ['1'])
        with patch.object(self.servicio, 'reevaluar_sancion') as reevaluar:
            respuesta = self.cliente.post('/sanciones/10/evaluar' + filtro, data=datos)
        self.assertIs(reevaluar.call_args.args[1]['confirma_danio_atribuible'], True)
        self.assertEqual(respuesta.location, '/sanciones/10' + filtro)

    def test_configuracion_en_dialogo_conserva_filtros_y_guia_ante_version_desactualizada(self):
        filtro = '?estado=CUMPLIDA&q=Ana'
        lista = self.cliente.get('/sanciones' + filtro).get_data(as_text=True)
        for contenido in ('data-abrir-dialogo="configurar-plazos-sanciones"', 'DNI: 20000002', 'TAB-85',
                          'Revisar posible pérdida', 'Revisar custodia', 'Revisión del administrador'):
            self.assertIn(contenido, lista)
        datos = dict(csrf_token='token', version='anterior', dias_leve='15', dias_grave='181', dias_espera_perdida='8')
        with patch.object(self.servicio, 'guardar_configuracion_sanciones', side_effect=VersionDesactualizada('Los datos cambiaron.')):
            respuesta = self.cliente.post('/sanciones/configuracion' + filtro, data=datos)
        self.assertEqual(respuesta.status_code, 409)
        html = respuesta.get_data(as_text=True)
        dialogo = html.split('<dialog id="configurar-plazos-sanciones"', 1)[1].split('</dialog>', 1)[0]
        self.assertIn('/sanciones?estado=CUMPLIDA&amp;q=Ana">Cargar datos actuales', dialogo)
        self.assertIn('value="15"', dialogo)
        self.assertIn('"requiere_recarga": true', html)
        with patch.object(self.servicio, 'guardar_configuracion_sanciones'):
            respuesta = self.cliente.post('/sanciones/configuracion' + filtro, data=datos)
        self.assertEqual(respuesta.location, '/sanciones' + filtro)

    def test_reevaluacion_de_reposicion_ofrece_solo_el_aumento_de_gravedad(self):
        self.sancion.update(causa='PERDIDA', tipo_regularizacion='REPOSICION', id_bien_reposicion=86,
                           fecha_regularizacion=AHORA, fecha_cierre_regularizacion=AHORA, fecha_devolucion=None,
                           condicion_devolucion=None, estado_bien='PERDIDO')
        html = self.cliente.get('/sanciones/10').get_data(as_text=True)
        dialogo = html.split('<dialog id="reevaluar-sancion"', 1)[1].split('</dialog>', 1)[0]
        self.assertIn('<option value="PERDIDA" data-gravedades="MUY_GRAVE">', dialogo)
        self.assertIn('<option value="MUY_GRAVE">', dialogo)
        self.assertNotIn('<option value="GRAVE">', dialogo)
        for causa in ('DANIO', 'CUSTODIA', 'SALIDA_NO_AUTORIZADA'):
            self.assertNotIn(f'<option value="{causa}"', dialogo)

    def test_regularizacion_ofrece_reposicion_si_el_estado_impide_aceptar_reparacion(self):
        self.sancion['estado_bien'] = 'PRESTADO'
        html = self.cliente.get('/sanciones/10').get_data(as_text=True)
        dialogo = html.split('<dialog id="regularizar-sancion"', 1)[1].split('</dialog>', 1)[0]
        self.assertIn('<option value="REPOSICION">', dialogo)
        self.assertNotIn('<option value="REPARACION">', dialogo)

    def test_cerrada_preserva_bienes_y_solo_muestra_las_operaciones_excepcionales(self):
        self.sancion.update(estado='CUMPLIDA', causa='PERDIDA', estado_bien='PERDIDO', fecha_regularizacion=AHORA,
                           id_bien_reposicion=86, id_recurso_reposicion=25, codigo_inventario_reposicion='TAB-86',
                           identificador_sistema_reposicion='SR-TAB-86')
        filtro = '?estado=CUMPLIDA&q=Ana'
        html = self.cliente.get('/sanciones/10' + filtro).get_data(as_text=True)
        for contenido in ('SR-TAB-85', 'SR-TAB-86', 'ID bien: 86', 'ID recurso: 25',
                          'data-abrir-dialogo="anular-sancion"', 'data-abrir-dialogo="recuperar-original"'):
            self.assertIn(contenido, html)
        for operacion in ('levantar-sancion', 'reevaluar-sancion', 'regularizar-sancion'):
            self.assertNotIn(f'data-abrir-dialogo="{operacion}"', html)
        self.prestamo_pendiente.return_value = {'id_prestamo': 21}
        html = self.cliente.get('/sanciones/10' + filtro).get_data(as_text=True)
        self.assertNotIn('data-abrir-dialogo="recuperar-original"', html)
        with patch.object(self.servicio, 'registrar_recuperacion_del_bien_original'):
            respuesta = self.cliente.post('/sanciones/10/recuperar-original' + filtro,
                                          data=dict(csrf_token='token', motivo='Hallado', entregado_a='Taller'))
        self.assertEqual(parse_qs(urlsplit(respuesta.location).query), {'estado': ['CUMPLIDA'], 'q': ['Ana']})
