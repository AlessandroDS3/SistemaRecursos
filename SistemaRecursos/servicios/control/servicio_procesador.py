"""Ejecuta las revisiones de vencimientos y registra los errores."""

import logging

registro = logging.getLogger(__name__)


def procesar_revision_de_vencimientos(operaciones) -> str:
    """Devuelve 'ok' o 'error'. Un fallo no detiene las demás revisiones."""
    resultado = 'ok'
    for operacion in operaciones:
        try:
            operacion()
        except Exception:
            registro.exception(
                'Falló %s. Se reintentará en el siguiente ciclo.',
                getattr(operacion, '__name__', 'la revisión de vencimientos'),
            )
            resultado = 'error'
    return resultado
