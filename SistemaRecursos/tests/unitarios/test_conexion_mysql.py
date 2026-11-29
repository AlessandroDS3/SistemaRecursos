import unittest
from unittest.mock import patch

from mysql.connector import Error

from repositorio.base_datos.conexion_mysql import MySQLConnection


@patch('repositorio.base_datos.conexion_mysql.mysql.connector.connect')
class ConexionMySQLTest(unittest.TestCase):
    def test_cierra_la_conexion_si_falla_la_creacion_del_cursor(self, conectar):
        conexion = conectar.return_value
        conexion.cursor.side_effect = Error('Falló la creación')
        with self.assertRaisesRegex(Error, 'Falló la creación'), MySQLConnection().abrir_sesion():
            self.fail('La sesión no debió entregar un cursor')
        conexion.close.assert_called_once_with()

    def test_cierra_la_conexion_si_falla_el_cierre_del_cursor(self, conectar):
        conexion = conectar.return_value
        conexion.cursor.return_value.close.side_effect = Error('Falló el cierre')
        with self.assertRaisesRegex(Error, 'Falló el cierre'), MySQLConnection().abrir_sesion():
            pass
        conexion.close.assert_called_once_with()

    def test_conserva_el_error_original_si_falla_el_rollback(self, conectar):
        conexion = conectar.return_value
        conexion.rollback.side_effect = Error('Falló el rollback')
        with self.assertLogs('repositorio.base_datos.conexion_mysql', level='ERROR'):
            with self.assertRaisesRegex(ValueError, 'Falló la operación'), MySQLConnection().abrir_sesion():
                raise ValueError('Falló la operación')
        conexion.cursor.return_value.close.assert_called_once_with()
        conexion.close.assert_called_once_with()
