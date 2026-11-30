"""Contratos comunes de reportes, estados y observaciones históricas."""

import unittest
from unittest.mock import patch

from app import create_app
from dominio.compartido.etiquetas import EVALUACIONES_DANIO
from presentacion.reportes.csv_reportes import generar_csv_reporte
from presentacion.reportes.formatos_reportes import etiqueta_reporte
from repositorio.reportes.repositorio_reporte_sql import RepositorioReporteSQL
from servicios.reportes.filtro_reporte import FiltroReporte
from servicios.reportes.historial import _identificar_evento_de_prestamo


class NomenclaturaTest(unittest.TestCase):
    def test_tipo_prestamo_llega_del_filtro_al_sql(self):
        filtro = FiltroReporte.desde_diccionario(dict(tipo='prestamos', tipo_prestamo='GRUPAL'))
        condiciones, parametros = [], []
        repositorio = RepositorioReporteSQL(None)
        repositorio._agregar_filtros_sql_de_personas(filtro, condiciones, parametros)
        self.assertIn('p.tipo_prestamo = %s', condiciones)
        self.assertEqual(parametros, ['GRUPAL'])

    def test_csv_identifica_solicitante_participantes_y_operador(self):
        filtro = FiltroReporte(tipo='historial_persona')
        fila = {c.nombre: None for c in filtro.definicion.columnas}
        fila.update(solicitante='Ana', participantes_adicionales='Luis', registrado_por='Eva')
        csv = generar_csv_reporte(filtro, [fila])
        encabezado = csv.lstrip('\ufeff').splitlines()[0].split(';')
        for campo in ('solicitante', 'participantes_adicionales', 'registrado_por'):
            self.assertIn(campo, encabezado)
        self.assertIn('Ana', csv)
        self.assertIn('Luis', csv)
        self.assertIn('Eva', csv)

    def test_html_y_pdf_comparten_etiquetas_de_estado_y_danio(self):
        with patch('app.obtener_clave_de_sesion_flask', return_value='nomenclatura-pruebas'):
            app = create_app(dict(TESTING=True))
        with app.app_context():
            macro = app.jinja_env.get_template('parciales/componentes.html').module.texto_estado
            for codigo in ('DANADO', 'ENCARGADO_PRESTAMOS', *EVALUACIONES_DANIO):
                with self.subTest(codigo=codigo):
                    self.assertEqual(str(macro(codigo)).strip(), etiqueta_reporte(codigo))

    def test_ampliacion_conserva_lectura_de_observaciones_antiguas_y_nuevas(self):
        for prefijo in ('Solicitud #8 aprobada.', 'Solicitud de ampliación #8 aprobada.'):
            evento, detalle = _identificar_evento_de_prestamo(dict(
                datos=None, estado_nuevo='ACTIVO', observacion=f'{prefijo} Detalle #7: plazo autorizado'))
            self.assertEqual((evento, detalle), ('Ampliación de plazo', 7))
