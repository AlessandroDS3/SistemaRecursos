"""Reglas de gravedad, cumplimiento y plazos de sanciones."""

from datetime import datetime, timedelta
import unittest

from dominio.compartido.validacion import Conflicto
from dominio.gestion_control.sancion import (
    CausaSancion, ConfiguracionSanciones, FaltaAutomatica, Sancion, calcular_alertas_de_sancion, evaluar_danio_nuevo, calcular_falta_por_retraso,
    calcular_regularizacion_por_devolucion, EstadoSancion,
)


class ReglasSancionTest(unittest.TestCase):
    def setUp(self):
        self.ahora = datetime(2026, 11, 22, 15)
        self.sancion = dict(
            estado='ACTIVA', gravedad='LEVE', fecha_fin=self.ahora + timedelta(days=14),
            fecha_regularizacion=None, fecha_revision=self.ahora + timedelta(days=21),
            fecha_limite_devolucion=self.ahora, fecha_devolucion=None, permite_salida=False,
        )

    def test_configuracion_valida_plazos_positivos(self):
        for campo in ('dias_leve', 'dias_grave', 'dias_espera_perdida'):
            for valor in (0, -1, True, '1.5'):
                with self.subTest(campo=campo, valor=valor), self.assertRaises(ValueError):
                    ConfiguracionSanciones(**{campo: valor})

    def test_retraso_aplica_leve_desde_el_vencimiento(self):
        detalle = dict(fecha_limite_devolucion=self.ahora, fecha_devolucion=None)
        self.assertIsNone(calcular_falta_por_retraso(detalle, self.ahora))
        despues = self.ahora + timedelta(seconds=1)
        falta = calcular_falta_por_retraso(detalle, despues)
        self.assertEqual(falta, FaltaAutomatica(CausaSancion.RETRASO, 'LEVE', 'Devolución fuera de plazo', self.ahora))
        self.assertIsNone(calcular_falta_por_retraso(dict(detalle, fecha_regularizacion=despues), despues))

    def crear_sancion(self, **cambios):
        datos = dict(self.sancion, id_detalle=1, causa='RETRASO', motivo='Falta de prueba', fecha=self.ahora)
        datos.update(cambios)
        return Sancion.desde_diccionario(datos)

    def test_danio_nuevo_conserva_nivel_grave_y_respeta_anulacion(self):
        for gravedad in ('GRAVE', 'MUY_GRAVE'):
            sancion = self.crear_sancion(causa='PERDIDA', gravedad=gravedad)
            self.assertEqual(evaluar_danio_nuevo(sancion, 'Daño comprobado', self.ahora), 'CONSERVAR_GRAVEDAD_Y_PLAZO')
        anulada = self.crear_sancion(causa='PERDIDA', estado='ANULADA')
        self.assertIsNone(evaluar_danio_nuevo(self.crear_sancion(causa='DANIO', estado='ANULADA'), 'Daño', self.ahora))
        grave = FaltaAutomatica(CausaSancion.DANIO, 'GRAVE', 'Daño', self.ahora)
        self.assertEqual(evaluar_danio_nuevo(anulada, 'Daño', self.ahora), grave)
        self.assertEqual(evaluar_danio_nuevo(self.crear_sancion(), 'Daño', self.ahora), grave)

    def test_regularizacion_automatica_depende_de_causa_condicion_y_estado(self):
        perdida = self.crear_sancion(causa='PERDIDA')
        self.assertEqual(calcular_regularizacion_por_devolucion(perdida, 'BUENO'), 'RECUPERACION')
        self.assertEqual(calcular_regularizacion_por_devolucion(self.crear_sancion(), 'BUENO'), 'DEVOLUCION')
        self.assertIsNone(calcular_regularizacion_por_devolucion(perdida, 'DANADO'))
        self.assertIsNone(calcular_regularizacion_por_devolucion(self.crear_sancion(causa='PERDIDA', estado='ANULADA'), 'BUENO'))
        self.assertIsNone(calcular_regularizacion_por_devolucion(
            self.crear_sancion(causa='PERDIDA', fecha_regularizacion=self.ahora), 'BUENO',
        ))

    def test_cumplir_exige_tiempo_y_regularizacion(self):
        self.assertFalse(self.crear_sancion().puede_cumplirse(self.ahora + timedelta(days=40)))
        self.sancion['fecha_regularizacion'] = self.ahora
        self.assertFalse(self.crear_sancion().puede_cumplirse(self.ahora))
        self.assertTrue(self.crear_sancion().puede_cumplirse(self.ahora + timedelta(days=14)))
        self.sancion.update(gravedad='MUY_GRAVE', fecha_fin=None)
        self.assertFalse(self.crear_sancion().puede_cumplirse(self.ahora + timedelta(days=999)))

    def test_levantamiento_exige_regularizacion_y_conserva_el_plazo(self):
        estado = EstadoSancion.LEVANTADA
        with self.assertRaises(Conflicto):
            self.crear_sancion().cerrar(estado, 'Recepción demorada por el encargado', '10000002', self.ahora)
        self.sancion['fecha_regularizacion'] = self.ahora
        self.assertEqual(self.crear_sancion().cerrar(estado, 'Demora de recepción', '10000002', self.ahora).estado, estado)
        grave = self.crear_sancion(gravedad='GRAVE', causa='DANIO')
        levantada = grave.cerrar(estado, 'Reparación aceptada', '10000001', self.ahora)
        self.assertEqual(levantada.estado, estado)
        self.assertEqual(levantada.fecha_fin, grave.fecha_fin)
        self.assertEqual(levantada.fecha_regularizacion, grave.fecha_regularizacion)

    def test_alerta_perdida_no_modifica_estado_y_cuenta_plazos_de_la_sancion(self):
        resultado = calcular_alertas_de_sancion(self.sancion, self.ahora + timedelta(days=20))
        self.assertFalse(resultado['posible_perdida'])
        self.assertTrue(calcular_alertas_de_sancion(self.sancion, self.ahora + timedelta(days=21))['posible_perdida'])
        self.assertEqual(self.sancion['gravedad'], 'LEVE')
        self.sancion['fecha_devolucion'] = self.ahora
        self.assertFalse(calcular_alertas_de_sancion(self.sancion, self.ahora + timedelta(days=30))['posible_perdida'])

    def test_alertas_omiten_plazos_sin_fecha(self):
        ahora = self.ahora + timedelta(days=30)
        self.sancion['fecha_revision'] = None
        resultado = calcular_alertas_de_sancion(self.sancion, ahora)
        self.assertFalse(resultado['posible_perdida'])
        self.assertTrue(resultado['revisar_custodia'])

        self.sancion.update(gravedad='GRAVE', fecha_fin=None)
        self.assertFalse(calcular_alertas_de_sancion(self.sancion, ahora)['revision_administrador'])

    def test_custodia_usa_fecha_de_lima(self):
        self.sancion['fecha_limite_devolucion'] = datetime(2026, 11, 22, 21)  # 16:00 Lima
        self.assertFalse(calcular_alertas_de_sancion(self.sancion, datetime(2026, 11, 23, 1))['revisar_custodia'])
        self.assertTrue(calcular_alertas_de_sancion(self.sancion, datetime(2026, 11, 23, 5))['revisar_custodia'])
        self.sancion['fecha_devolucion'] = datetime(2026, 11, 23, 14)
        self.assertTrue(calcular_alertas_de_sancion(self.sancion, datetime(2026, 11, 23, 15))['revisar_custodia'])
        self.sancion['causa'] = 'CUSTODIA'
        self.assertFalse(calcular_alertas_de_sancion(self.sancion, datetime(2026, 11, 23, 15))['revisar_custodia'])
