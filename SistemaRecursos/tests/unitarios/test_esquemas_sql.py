from pathlib import Path
import re
import unittest


class EsquemasSQLTest(unittest.TestCase):
    def test_instalacion_y_demostracion_comparten_las_20_tablas(self):
        carpeta = Path(__file__).parents[2] / 'sql'
        def definiciones(nombre):
            texto = (carpeta / nombre).read_text(encoding='utf-8')
            return dict(re.findall(
                r'CREATE TABLE IF NOT EXISTS (\w+) (\(.*?\) ENGINE=InnoDB;)', texto, re.S,
            ))
        esquema = definiciones('schema.sql')
        self.assertEqual(len(esquema), 20)
        self.assertEqual(esquema, definiciones('datos_prueba.sql'))
