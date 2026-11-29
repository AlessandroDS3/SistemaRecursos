from contextlib import contextmanager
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
        cursor_mysql = conexion_mysql.cursor(dictionary=True, buffered=True)
        try:
            yield cursor_mysql
            if guardar_cambios:
                conexion_mysql.commit()
        except Exception:
            conexion_mysql.rollback()
            raise
        finally:
            cursor_mysql.close()
            conexion_mysql.close()
