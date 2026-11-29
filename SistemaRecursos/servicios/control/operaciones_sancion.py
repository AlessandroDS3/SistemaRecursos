"""Registro y cierre de sanciones en una transacción iniciada por el caso de uso."""

from dataclasses import asdict, replace
from dominio.gestion_prestamos.prestamo import DetallePrestamo

from dominio.gestion_control.contratos_control import IOperacionesSancion
from dominio.gestion_control.sancion import (
    CausaSancion, ConfiguracionSanciones, EstadoSancion, FaltaAutomatica, GravedadSancion, Sancion,
    calcular_falta_por_retraso,
    calcular_regularizacion_por_devolucion,
    evaluar_danio_nuevo,
    validar_falta_en_bien_prestado,
    validar_gravedad_y_motivo_de_sancion,
)


def validar_administrador(cuenta):
    if cuenta['rol'] != 'ADMINISTRADOR':
        raise PermissionError('Esta operación requiere un administrador.')


def _registrar_sancion(
    op: IOperacionesSancion, detalle, causa, gravedad, motivo, inicio, documento=None,
):
    config = ConfiguracionSanciones.desde_diccionario(op.consultar_configuracion_sanciones() or {})
    sancion = Sancion.crear(detalle['id_detalle'], causa, gravedad, motivo, inicio, config)
    identificador = op.registrar_sancion(sancion)
    op.registrar_historial_estado(
        'SANCION', identificador, None, EstadoSancion.ACTIVA, documento,
        f'Aplicación de sanción {gravedad}: {motivo}'[:255],
        datos=dict(evento='APLICACION_SANCION', causa=sancion.causa, id_detalle=sancion.id_detalle),
    )
    return replace(sancion, id_sancion=identificador)


def registrar_sancion_por_retraso(op: IOperacionesSancion, detalle, ahora):
    if isinstance(detalle, DetallePrestamo):
        detalle = asdict(detalle)
    falta = calcular_falta_por_retraso(detalle, ahora)
    if falta is None or op.hay_sancion_que_impide_retraso(detalle['id_detalle']):
        return False
    _registrar_sancion(
        op, detalle, falta.causa, falta.gravedad, falta.motivo, falta.inicio,
    )
    return True


def aplicar_o_reevaluar_sancion(op: IOperacionesSancion, detalle, causa, gravedad, motivo, cuenta, ahora, *, politica=None):
    actual = op.consultar_sancion_por_detalle_prestamo(detalle['id_detalle'])
    if actual and actual.causa != causa and (
        actual.estado == EstadoSancion.ANULADA
        or (causa == CausaSancion.DANIO and actual.estado != EstadoSancion.ACTIVA)
    ):
        actual = op.consultar_sancion_por_detalle_prestamo(detalle['id_detalle'], causa)
    nota = validar_gravedad_y_motivo_de_sancion(gravedad, causa, motivo)
    if gravedad == GravedadSancion.MUY_GRAVE or (actual and actual.gravedad == GravedadSancion.MUY_GRAVE):
        validar_administrador(cuenta)
    validar_falta_en_bien_prestado(detalle, causa, actual, politica)
    documento = cuenta['dni_persona']
    if actual is None:
        actual = _registrar_sancion(op, detalle, causa, gravedad, nota, ahora, documento)
    else:
        nueva = actual.evaluar(gravedad, causa, nota, ahora)
        _guardar_reevaluacion(op, actual, nueva, documento, nota)
        actual = nueva
    if causa in ('CUSTODIA', 'SALIDA_NO_AUTORIZADA') and detalle.get('condicion_devolucion') == 'BUENO':
        registrar_regularizacion_sancion(op, actual, 'VERIFICACION', nota, documento, ahora)
    return actual


def registrar_cierre_sancion(op: IOperacionesSancion, sancion: Sancion, estado: EstadoSancion, nota, documento, ahora):
    op.guardar_sancion(sancion.cerrar(estado, nota, documento, ahora))
    op.registrar_historial_estado('SANCION', sancion.id_sancion, sancion.estado, estado, documento, nota)


def marcar_sancion_cumplida_si_corresponde(op: IOperacionesSancion, sancion: Sancion | None, ahora):
    if sancion and sancion.puede_cumplirse(ahora):
        registrar_cierre_sancion(op, sancion, EstadoSancion.CUMPLIDA, 'Plazo cumplido y regularización aceptada.', None, ahora)


def registrar_regularizacion_sancion(op: IOperacionesSancion, sancion: Sancion, tipo, nota, documento, ahora, reposicion=None):
    regularizada = sancion.regularizar(tipo, nota, documento, ahora, reposicion)
    op.guardar_sancion(regularizada)
    op.registrar_historial_estado(
        'SANCION', sancion.id_sancion, sancion.estado, sancion.estado,
        documento, f'Regularización {tipo}: {nota}'[:255],
    )
    if regularizada.puede_cumplirse(ahora):
        registrar_cierre_sancion(op, regularizada, EstadoSancion.CUMPLIDA,
                                'Plazo cumplido y regularización aceptada.', None, ahora)


def regularizar_sancion_tras_devolucion(op: IOperacionesSancion, detalle, condicion, documento, ahora):
    if isinstance(detalle, DetallePrestamo):
        detalle = asdict(detalle)
    sancion = op.consultar_sancion_por_detalle_prestamo(detalle['id_detalle'])
    if sancion is None:
        return
    tipo = calcular_regularizacion_por_devolucion(sancion, condicion)
    if tipo is not None:
        nota = 'Recepción física en buen estado.' if condicion == 'BUENO' else 'Recepción física registrada.'
        registrar_regularizacion_sancion(op, sancion, tipo, nota, documento, ahora)


def registrar_sancion_por_danio_en_devolucion(op: IOperacionesSancion, detalle, observacion, cuenta, ahora):
    if isinstance(detalle, DetallePrestamo):
        detalle = asdict(detalle)
    actual = op.consultar_sancion_por_detalle_prestamo(detalle['id_detalle'])
    decision = evaluar_danio_nuevo(actual, observacion, ahora)
    if isinstance(decision, FaltaAutomatica):
        aplicar_o_reevaluar_sancion(op, detalle, decision.causa, decision.gravedad, decision.motivo, cuenta, decision.inicio)
        return
    if decision is None or actual is None:
        return
    # La recepción del bien conserva la gravedad y el plazo de la sanción.
    nueva = actual.evaluar(actual.gravedad, CausaSancion.DANIO, observacion, ahora, por_recepcion=True)
    _guardar_reevaluacion(op, actual, nueva, cuenta['dni_persona'],
                         ('Recepción dañada; se conserva gravedad y plazo. ' + observacion)[:255])


def _guardar_reevaluacion(op: IOperacionesSancion, anterior: Sancion, nueva: Sancion, documento, nota):
    op.guardar_sancion(nueva)
    op.registrar_historial_estado(
        'SANCION', anterior.id_sancion, anterior.gravedad, nueva.gravedad, documento, nota,
        datos=dict(evento='REEVALUACION_SANCION', causa_anterior=anterior.causa, causa=nueva.causa,
                   fecha_fin_anterior=anterior.fecha_fin.isoformat() if anterior.fecha_fin else None,
                   fecha_fin=nueva.fecha_fin.isoformat() if nueva.fecha_fin else None),
    )
