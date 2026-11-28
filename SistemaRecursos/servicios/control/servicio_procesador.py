"""Ejecuta las revisiones con exclusión entre procesos y registra los errores."""

import logging

registro = logging.getLogger(__name__)


class ServicioAplicacionProcesador:
    def __init__(self, repositorio):
        self.repositorio = repositorio

    def procesar_revision_de_vencimientos(self, operaciones) -> str:
        """Devuelve 'ok', 'omitida' (otro proceso la está haciendo) o 'error'."""
        try:
            with self.repositorio.bloqueo_exclusivo() as obtenido:
                if not obtenido:
                    return 'omitida'
                resultado = 'ok'
                for operacion in operaciones:
                    try:
                        operacion()
                    except Exception:  # Una operación no debe detener las demás.
                        registro.exception(
                            'Falló %s; se reintentará en el siguiente ciclo.',
                            getattr(operacion, '__name__', 'la revisión de vencimientos'),
                        )
                        resultado = 'error'
                return resultado
        except Exception:
            registro.exception('No se pudo ejecutar la revisión de vencimientos; se reintentará.')
            return 'error'
