"""Exclusión entre procesos que revisan vencimientos en la misma base."""

from contextlib import contextmanager

from repositorio.base_datos.base_sql import RepositorioSQL


class RepositorioProcesadorSQL(RepositorioSQL):
    @contextmanager
    def bloqueo_exclusivo(self):
        """Candado con nombre de MySQL: solo un proceso por base revisa vencimientos a la vez.

        Se libera al salir o si la conexión se corta, así que un proceso caído no lo retiene.
        """
        with self.conexion.sesion() as cursor:
            cursor.execute(
                "SELECT GET_LOCK(CONCAT('vencimientos_', DATABASE()), 0) AS obtenido"
            )
            obtenido = cursor.fetchone()['obtenido'] == 1
            try:
                yield obtenido
            finally:
                if obtenido:
                    cursor.execute("SELECT RELEASE_LOCK(CONCAT('vencimientos_', DATABASE()))")
                    cursor.fetchall()
