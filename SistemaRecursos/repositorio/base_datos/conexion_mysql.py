from contextlib import contextmanager
import logging
import os
import mysql.connector


class MySQLConnection:
    def __init__(self, configuracion=None):
        self.configuracion = configuracion or {
            'host': os.getenv('DB_HOST', '127.0.0.1'),
            'port': int(os.getenv('DB_PORT', '3306')),
            'user': os.getenv('DB_USER', 'root'),
            'password': os.getenv('DB_PASSWORD', ''),
            'database': os.getenv('DB_NAME', 'prestamos_escuela_pruebas'),
            'connection_timeout': 5,
            'use_pure': True,
        }

    @contextmanager
    def abrir_sesion(self, guardar_cambios=False):
        conexion_mysql = mysql.connector.connect(**self.configuracion)
        try:
            cursor_mysql = conexion_mysql.cursor(dictionary=True, buffered=True)
            try:
                yield cursor_mysql
                if guardar_cambios:
                    conexion_mysql.commit()
            except Exception:
                try:
                    conexion_mysql.rollback()
                except mysql.connector.Error:
                    logging.getLogger(__name__).exception('No se pudo revertir la sesión de MySQL.')
                raise
            finally:
                cursor_mysql.close()
        finally:
            conexion_mysql.close()
