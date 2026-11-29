"""Ejecuta las revisiones de vencimientos y registra los errores."""

import logging

registro = logging.getLogger(__name__)


class ServicioAplicacionProcesador:
    def procesar_revision_de_vencimientos(self, operaciones) -> str:
        """Devuelve 'ok' o 'error'; un fallo no detiene las demás revisiones."""
        resultado = 'ok'
        for operacion in operaciones:
            try:
                operacion()
            except Exception:
                registro.exception(
                    'Falló %s; se reintentará en el siguiente ciclo.',
                    getattr(operacion, '__name__', 'la revisión de vencimientos'),
                )
                resultado = 'error'
        return resultado
