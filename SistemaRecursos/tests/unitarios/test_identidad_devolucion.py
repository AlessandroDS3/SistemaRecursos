from datetime import datetime, timedelta
import json
import unittest

from dominio.gestion_prestamos.devolucion import movimiento_confirma_devolucion
from dominio.gestion_prestamos.prestamo import DetallePrestamo


class IdentidadDevolucionTest(unittest.TestCase):
    def test_identidad_no_depende_de_la_observacion(self):
        fecha = datetime(2026, 11, 29, 12)
        detalle = DetallePrestamo(
            id_prestamo=4, id_detalle=9, fecha_devolucion=fecha,
            fecha_limite_devolucion=fecha, estado_bien='DISPONIBLE',
        )
        datos = dict(evento='DEVOLUCION', id_prestamo=4, id_detalle=9,
                     fecha_devolucion=fecha.isoformat())
        movimiento = dict(estado_anterior='PRESTADO', estado_nuevo='DISPONIBLE', fecha=fecha)
        self.assertTrue(movimiento_confirma_devolucion(
            detalle, dict(movimiento, datos=json.dumps(datos), observacion='Texto modificado'),
        ))
        for cambios in (dict(id_prestamo=5), dict(id_detalle=10), dict(evento='OTRO'),
                        dict(fecha_devolucion=(fecha - timedelta(seconds=1)).isoformat())):
            with self.subTest(cambios=cambios):
                self.assertFalse(movimiento_confirma_devolucion(detalle, dict(movimiento, datos=dict(datos, **cambios))))

    def test_texto_de_recepcion_no_sustituye_la_identidad(self):
        fecha = datetime(2026, 11, 29)
        detalle = DetallePrestamo(
            id_prestamo=4, id_detalle=9, fecha_devolucion=fecha,
            fecha_limite_devolucion=fecha, estado_bien='DISPONIBLE',
        )
        for datos in (None, {}, 'JSON incompleto', '[]'):
            with self.subTest(datos=datos):
                self.assertFalse(movimiento_confirma_devolucion(
                    detalle, dict(datos=datos, observacion='Recepción del préstamo #4.', fecha=fecha,
                                  estado_anterior='PRESTADO', estado_nuevo='DISPONIBLE'),
                ))
