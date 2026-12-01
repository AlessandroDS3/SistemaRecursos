from dataclasses import replace
from datetime import datetime, timedelta
import unittest
from unittest.mock import MagicMock

from dominio.compartido.validacion import Conflicto
from dominio.gestion_control.politica_prestamo import PoliticaPrestamo, HorarioAtencion
from dominio.gestion_prestamos.ampliacion_prestamo import DatosParaValidarAmpliacion, RestriccionesAmpliacion
from dominio.gestion_prestamos.prestamo import Prestamo, DetallePrestamo
from servicios.prestamos.servicio_ampliacion_prestamo import ServicioAplicacionAmpliacionPrestamo


class PrevisualizacionAmpliacionTest(unittest.TestCase):
    def setUp(self):
        self.repo = MagicMock()
        self.repo.transaccion.return_value.__enter__.return_value = self.repo
        self.servicio = ServicioAplicacionAmpliacionPrestamo(self.repo)
        self.actual = datetime(2026, 12, 2, 19)  # 14:00 en Lima; cierre 16:00.
        self.contexto = DatosParaValidarAmpliacion(
            prestamo=Prestamo(id_prestamo=4, dni_persona='20000001'),
            detalle=DetallePrestamo(id_detalle=7, id_recurso=1, fecha_limite_devolucion=self.actual, estado_bien='PRESTADO'),
            politica=PoliticaPrestamo(tipo_persona='ESTUDIANTE', id_categoria=1, plazo_maximo=3, unidad_plazo='HORAS'),
            horario=HorarioAtencion())
        self.repo.consultar_datos_para_ampliar_con_bloqueo.return_value = self.contexto
        self.repo.consultar_fecha_actual.return_value = self.actual - timedelta(hours=1)
        self.repo.consultar_solicitud_pendiente_del_detalle.return_value = None
        self.restricciones = RestriccionesAmpliacion(
            personas=[], hay_sancion_activa=False, bienes_disponibles=0, unidades_en_espera=0,
        )
        self.repo.consultar_restricciones_ampliacion.return_value = self.restricciones
        self.cuenta = dict(dni_persona='20000001', estado_cuenta='ACTIVA', estado_persona='ACTIVA', permisos=['PRESTAMOS_PROPIOS_CONSULTAR'])
        self.repo.consultar_cuenta_con_rol.return_value = self.cuenta
        self.datos = dict(cantidad='2', unidad='HORAS', fecha_limite_anterior=self.actual.isoformat())

    def test_maximo_efectivo_respeta_cierre_y_previsualizar_no_escribe(self):
        self.assertEqual(self.servicio.consultar_condiciones_ampliacion(4, 7, {}, 3), dict(cantidad_maxima=2, unidad='HORAS'))
        self.assertEqual(self.servicio.previsualizar_ampliacion_prestamo(4, 7, self.datos, 3), self.actual + timedelta(hours=2))
        self.repo.guardar_ampliacion_del_detalle.assert_not_called()
        self.repo.registrar_solicitud_ampliacion.assert_not_called()
        self.datos['cantidad'] = '3'
        with self.assertRaisesRegex(ValueError, 'cierre'):
            self.servicio.previsualizar_ampliacion_prestamo(4, 7, self.datos, 3)

    def test_usuario_ajeno_no_puede_previsualizar_ni_consultar_maximo(self):
        self.cuenta['dni_persona'] = '20000002'
        for metodo in (self.servicio.previsualizar_ampliacion_prestamo, self.servicio.consultar_condiciones_ampliacion):
            with self.assertRaises(PermissionError):
                metodo(4, 7, self.datos, 3)

    def test_solicitud_pendiente_impide_previsualizacion_y_duplicado(self):
        self.repo.consultar_solicitud_pendiente_del_detalle.return_value = {'id_solicitud': 9}
        for metodo in (self.servicio.previsualizar_ampliacion_prestamo, self.servicio.consultar_condiciones_ampliacion, self.servicio.solicitar_ampliacion):
            with self.assertRaisesRegex(Conflicto, 'pendiente'):
                metodo(4, 7, dict(self.datos, motivo='Proyecto'), 3)

    def test_condiciones_informan_restricciones_reales(self):
        for cambios in (dict(ampliado=True), dict(fecha_devolucion=self.actual), dict(fecha_regularizacion=self.actual), dict(estado_bien='PERDIDO'), dict(fecha_limite_devolucion=self.actual-timedelta(days=1))):
            with self.subTest(cambios=cambios):
                self.repo.consultar_datos_para_ampliar_con_bloqueo.return_value = replace(self.contexto, detalle=replace(self.contexto.detalle, **cambios))
                with self.assertRaises(ValueError):
                    self.servicio.consultar_condiciones_ampliacion(4, 7, {}, 3)
        self.repo.consultar_datos_para_ampliar_con_bloqueo.return_value = self.contexto
        for restricciones in (dict(hay_sancion_activa=True), dict(bienes_disponibles=1, unidades_en_espera=2)):
            self.repo.consultar_restricciones_ampliacion.return_value = replace(self.restricciones, **restricciones)
            with self.assertRaises(Conflicto):
                self.servicio.consultar_condiciones_ampliacion(4, 7, {}, 3)
        self.repo.consultar_restricciones_ampliacion.return_value = replace(
            self.restricciones, bienes_disponibles=2, unidades_en_espera=2,
        )
        self.assertEqual(self.servicio.consultar_condiciones_ampliacion(4, 7, {}, 3), dict(cantidad_maxima=2, unidad='HORAS'))

    def test_estimacion_listado_se_calcula_con_reglas_del_servidor(self):
        solicitud = dict(id_prestamo=4, id_detalle=7, cantidad=2, unidad='HORAS', fecha_limite_anterior=self.actual, estado='PENDIENTE')
        self.repo.consultar_solicitudes_ampliacion.return_value = [solicitud]
        self.assertEqual(self.servicio.consultar_solicitudes_ampliacion()[0]['fecha_limite_estimada'], self.actual+timedelta(hours=2))
        solicitud['cantidad'] = 3
        solicitud.pop('fecha_limite_estimada')
        self.assertIn('cierre', self.servicio.consultar_solicitudes_ampliacion()[0]['impedimento'])
