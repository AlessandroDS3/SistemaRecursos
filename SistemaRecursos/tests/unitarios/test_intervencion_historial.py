import unittest
from datetime import datetime

from servicios.reportes.historial import construir_cronologia_historial


class IntervencionHistorialTest(unittest.TestCase):
    def datos(self, dni):
        return dict(dni_consultado=dni, prestamos=[], historial_prestamos=[],
                    historial_bienes=[], incidencias_historicas=[], sanciones=[],
                    historial_sanciones=[], reservas=[], historial_reservas=[])

    def test_resolucion_administrativa_no_es_sancion_personal(self):
        datos = self.datos('22222222')
        datos['ampliaciones'] = [dict(id_solicitud=1, id_prestamo=7,
            dni_persona='11111111', dni_solicitante='11111111',
            dni_resolucion='22222222', fecha_solicitud=datetime(2026, 1, 1),
            fecha_resolucion=datetime(2026, 1, 2), estado='APROBADA')]
        resultado = construir_cronologia_historial(datos)
        self.assertEqual(len(resultado['filas']), 1)
        self.assertEqual(resultado['filas'][0]['intervencion'], 'Gestión administrativa')
        self.assertEqual(resultado['filas'][0]['estado_nuevo'], 'APROBADA')
        self.assertEqual(resultado['sanciones'], [])

    def test_persona_afectada_y_operadora_se_distinguen(self):
        datos = self.datos('22222222')
        datos['otros_eventos'] = [dict(entidad='PERSONA', id_entidad=3,
            fecha=datetime(2026, 1, 1), dni_objetivo='22222222',
            dni_responsable='11111111', estado_anterior='ACTIVO', estado_nuevo='INACTIVO')]
        fila = construir_cronologia_historial(datos)['filas'][0]
        self.assertEqual(fila['intervencion'], 'Persona afectada')

    def test_historial_propio_no_filtra_por_intervencion_administrativa(self):
        datos = self.datos(None)
        datos['otros_eventos'] = [dict(entidad='PERSONA', id_entidad=3,
            fecha=datetime(2026, 1, 1), estado_anterior=None, estado_nuevo='ACTIVO')]
        self.assertEqual(len(construir_cronologia_historial(datos)['filas']), 1)
