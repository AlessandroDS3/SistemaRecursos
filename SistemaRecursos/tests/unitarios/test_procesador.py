"""El procesador continúa tras un fallo y permite reintentar en el siguiente ciclo."""

import unittest

from servicios.control.servicio_procesador import ServicioAplicacionProcesador


class ProcesadorTest(unittest.TestCase):
    def test_ejecuta_las_revisiones_en_orden(self):
        revisiones = []
        procesador = ServicioAplicacionProcesador()

        resultado = procesador.procesar_revision_de_vencimientos([
            lambda: revisiones.append('sanciones'),
            lambda: revisiones.append('reservas'),
        ])

        self.assertEqual(resultado, 'ok')
        self.assertEqual(revisiones, ['sanciones', 'reservas'])

    def test_un_fallo_se_registra_y_no_impide_otras_revisiones_ni_el_siguiente_ciclo(self):
        procesador = ServicioAplicacionProcesador()
        revisiones = []

        def operacion_fallida():
            raise RuntimeError('fallo de prueba')

        def operacion_correcta():
            revisiones.append('revisado')

        with self.assertLogs('servicios.control.servicio_procesador', level='ERROR') as salida:
            resultado = procesador.procesar_revision_de_vencimientos([
                operacion_fallida, operacion_correcta,
            ])

        self.assertEqual(resultado, 'error')
        self.assertIn('fallo de prueba', '\n'.join(salida.output))
        self.assertEqual(revisiones, ['revisado'])
        self.assertEqual(procesador.procesar_revision_de_vencimientos([operacion_correcta]), 'ok')
        self.assertEqual(revisiones, ['revisado', 'revisado'])


if __name__ == '__main__':
    unittest.main()
