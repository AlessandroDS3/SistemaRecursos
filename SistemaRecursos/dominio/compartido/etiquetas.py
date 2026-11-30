"""Etiquetas comunes de códigos persistidos y resultados de consulta.

Los códigos de la base de datos se conservan; HTML y exportaciones comparten
esta traducción para evitar nombres diferentes para un mismo estado.
"""

EVALUACIONES_DANIO = {
    'NO_ATRIBUIBLE': 'Daño no atribuible al usuario',
    'SIN_DETERMINAR': 'Responsabilidad por determinar',
    'ATRIBUIBLE': 'Daño atribuible al usuario',
}

ETIQUETAS_CODIGOS = {
    **EVALUACIONES_DANIO,
    'PENDIENTE_ACTIVACION': 'Pendiente de activación',
    'DANADO': 'Dañado',
    'DANIO': 'Daño',
    'TARDIA': 'Tardía',
    'REPARACION': 'Reparación',
    'REPOSICION': 'Reposición',
    'RECUPERACION': 'Recuperación',
    'VERIFICACION': 'Verificación',
    'PRESTAMO': 'Préstamo',
    'BIEN_MATERIAL': 'Bien material',
    'DETALLE_PRESTAMO': 'Detalle de préstamo',
    'ENCARGADO_PRESTAMOS': 'Encargado de préstamos',
    'TIPO_PERSONA': 'Tipo de persona',
    'SALIDA_NO_AUTORIZADA': 'Salida no autorizada',
}


def etiqueta_codigo(valor):
    return ETIQUETAS_CODIGOS.get(valor, str(valor).replace('_', ' ').capitalize())
