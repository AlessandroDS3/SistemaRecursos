from datetime import datetime, timedelta
import json
import unittest

from servicios.prestamos.servicio_prestamo import ServicioAplicacionPrestamo


class IdentidadDevolucionTest(unittest.TestCase):
    def test_identidad_no_depende_de_la_observacion(self):
        fecha = datetime(2026, 11, 29, 12)
        detalle = dict(id_prestamo=4, id_detalle=9, fecha_devolucion=fecha)
        datos = dict(evento='DEVOLUCION', id_prestamo=4, id_detalle=9,
                     fecha_devolucion=fecha.isoformat())
        validar = ServicioAplicacionPrestamo._movimiento_corresponde_a_devolucion
        self.assertTrue(validar(dict(datos=json.dumps(datos), observacion='Texto modificado'), detalle))
        for cambios in (dict(id_prestamo=5), dict(id_detalle=10), dict(evento='OTRO'),
                        dict(fecha_devolucion=(fecha - timedelta(seconds=1)).isoformat())):
            with self.subTest(cambios=cambios):
                self.assertFalse(validar(dict(datos=dict(datos, **cambios)), detalle))

    def test_texto_de_recepcion_no_sustituye_la_identidad(self):
        detalle = dict(id_prestamo=4, id_detalle=9, fecha_devolucion=datetime(2026, 11, 29))
        for datos in (None, {}, 'JSON incompleto', '[]'):
            with self.subTest(datos=datos):
                self.assertFalse(ServicioAplicacionPrestamo._movimiento_corresponde_a_devolucion(
                    dict(datos=datos, observacion='Recepción del préstamo #4.'), detalle,
                ))
