"""Construye una cronología a partir de hechos guardados, sin inferir responsables."""

import json
import re
from datetime import datetime, timezone

from dominio.compartido.validacion import LIMA
from dominio.gestion_prestamos.ampliacion_prestamo import EVENTO_AMPLIACION_PLAZO
from dominio.gestion_prestamos.devolucion import EVALUACIONES_DANIO
from servicios.reportes.catalogo_reportes import COLUMNAS_HISTORIAL

AMPLIACION_HISTORICA = re.compile(r'^(?:Solicitud #[0-9]+ aprobada\.\s+)?Detalle #([0-9]+):')
DISCREPANCIA_HISTORICA = re.compile(r'^Discrepancia en detalle #([0-9]+):')
RECTIFICACION_HISTORICA = re.compile(r'^Rectificación de devolución del detalle #([0-9]+)\.')
CIERRES_SANCION = {
    'LEVANTADA': 'Levantamiento de sanción',
    'CUMPLIDA': 'Cumplimiento de sanción',
    'ANULADA': 'Anulación de sanción',
}


def _identificar_evento_de_prestamo(movimiento: dict) -> tuple[str | None, int | None]:
    datos = movimiento.get('datos')
    if isinstance(datos, str):
        datos = json.loads(datos)
    if movimiento['estado_nuevo'] == 'SOLICITUD_RECHAZADA':
        detalle_id = datos.get('id_detalle') if isinstance(datos, dict) else None
        return 'Solicitud de ampliación rechazada', detalle_id or movimiento.get('id_detalle_solicitud')
    if isinstance(datos, dict):
        detalle_id = datos.get('id_detalle')
        if datos.get('evento') == EVENTO_AMPLIACION_PLAZO:
            return 'Ampliación de plazo', detalle_id if type(detalle_id) is int else None
        if datos.get('evento') == 'DISCREPANCIA_DEVOLUCION':
            return 'Discrepancia de devolución', detalle_id if type(detalle_id) is int else None
    observacion = movimiento.get('observacion') or ''
    for patron, etiqueta in (
        (AMPLIACION_HISTORICA, 'Ampliación de plazo'),
        (DISCREPANCIA_HISTORICA, 'Discrepancia de devolución'),
        (RECTIFICACION_HISTORICA, 'Rectificación de devolución'),
    ):
        if coincidencia := patron.match(observacion):
            return etiqueta, int(coincidencia[1])
    return None, None


def _etiquetar_cierre_de_sancion(movimiento: dict) -> str | None:
    if movimiento['estado_anterior'] != movimiento['estado_nuevo']:
        return CIERRES_SANCION.get(movimiento['estado_nuevo'])
    return None


def _obtener_plazos_originales(movimientos):
    plazos = {}
    for movimiento in movimientos:
        datos = movimiento.get('datos')
        if isinstance(datos, str):
            datos = json.loads(datos)
        if not isinstance(datos, dict) or datos.get('evento') != EVENTO_AMPLIACION_PLAZO:
            continue
        detalle = datos.get('id_detalle')
        fecha = datos.get('fecha_limite_anterior')
        if type(detalle) is int and detalle not in plazos and isinstance(fecha, str):
            try:
                plazos[detalle] = datetime.fromisoformat(fecha)
            except ValueError:
                continue
    return plazos


def construir_cronologia_historial(datos):
    filas = []
    por_prestamo = {}
    for detalle in datos['prestamos']:
        por_prestamo.setdefault(detalle['id_prestamo'], []).append(detalle)

    def agregar_evento_a_cronologia(origen, fecha, evento, referencia, *, entidad_estado=None, **valores):
        fila = {c.nombre: None for c in COLUMNAS_HISTORIAL}
        fila.update({k: v for k, v in origen.items() if k in fila})
        fila.update(fecha=fecha, evento=evento, referencia=referencia)
        fila.update(valores)
        if fila['id_prestamo'] in por_prestamo:
            detalles = por_prestamo[fila['id_prestamo']]
            fila['integrantes'] = detalles[0].get('integrantes', '')
            fila['estado_prestamo_actual'] = detalles[0]['estado_prestamo_actual']
        fila['entidad_estado'] = entidad_estado
        anterior, nuevo = fila['estado_anterior'], fila['estado_nuevo']
        fila['transicion'] = f'{anterior or "—"} -> {nuevo}' if nuevo else ''
        fila['registrador'] = fila['registrador'] or 'No registrado'
        filas.append(fila)

    plazos_originales = _obtener_plazos_originales(datos['historial_prestamos'])
    for d in datos['prestamos']:
        ref = f'Préstamo #{d["id_prestamo"]} / detalle #{d["id_detalle"]}'
        plazo_original = plazos_originales.get(d['id_detalle'])
        plazo = plazo_original or d['fecha_limite_devolucion']
        if plazo.tzinfo is None:
            plazo = plazo.replace(tzinfo=timezone.utc)
        plazo = plazo.astimezone(LIMA)
        etiqueta_plazo = 'Plazo original' if plazo_original else 'Plazo vigente'
        observacion = ' '.join(
            filter(
                None,
                (
                    f'Condición de entrega: {d["condicion_entrega"]}.',
                    f'{etiqueta_plazo}: {plazo:%d/%m/%Y %H:%M} (Lima).',
                    d.get('observaciones_entrega'),
                    d.get('observaciones_prestamo'),
                ),
            )
        )
        agregar_evento_a_cronologia(
            d,
            d['fecha_entrega'],
            'Entrega del bien',
            ref,
            registrador=d.get('entregado_por'),
            dni_registrador=d.get('dni_encargado'),
            entidad_estado='BIEN_MATERIAL',
            estado_nuevo='PRESTADO',
            observacion=observacion,
        )
        if d['fecha_devolucion']:
            evaluacion = EVALUACIONES_DANIO.get(d.get('evaluacion_danio'))
            agregar_evento_a_cronologia(
                d,
                d['fecha_devolucion'],
                'Devolución del bien',
                ref,
                registrador=d.get('recibido_por'),
                dni_registrador=d.get('dni_encargado_devolucion'),
                entidad_estado='BIEN_MATERIAL',
                estado_anterior=d.get('estado_anterior_devolucion'),
                estado_nuevo=d.get('estado_nuevo_devolucion'),
                observacion=' · '.join(filter(None, (evaluacion, d.get('observaciones_devolucion')))) or None,
            )
        if d.get('fecha_regularizacion'):
            agregar_evento_a_cronologia(d, d['fecha_regularizacion'], 'Regularización por reposición', ref,
                    entidad_estado='DETALLE_PRESTAMO',
                    estado_nuevo='REGULARIZADO',
                    observacion='El pendiente se cerró por reposición; el bien original no fue devuelto.')

    rectificaciones = datos.get('rectificaciones_devolucion', ())
    detalles_rectificados = {h['id_detalle'] for h in rectificaciones}
    for h in rectificaciones:
        referencia = f'Préstamo #{h["id_prestamo"]} / detalle #{h["id_detalle"]}'
        metadatos = h['datos']
        if isinstance(metadatos, str):
            metadatos = json.loads(metadatos)
        metadatos = metadatos or {}
        fecha_original = metadatos.get('fecha_devolucion_original')
        if fecha_original:
            fecha_original = datetime.fromisoformat(fecha_original)
            condicion = metadatos.get('condicion_original')
            agregar_evento_a_cronologia(
                h, fecha_original, 'Devolución original rectificada', referencia,
                entidad_estado='DETALLE_PRESTAMO', estado_anterior=None, estado_nuevo=None,
                fecha_devolucion=fecha_original, condicion_devolucion=condicion,
                observacion=metadatos.get('observacion_original'),
                registrador=h['receptor_original'], recibido_por=h['receptor_original'],
                dni_registrador=h['dni_objetivo'],
            )
        agregar_evento_a_cronologia(
            h, h['fecha'], 'Rectificación de devolución', referencia, dni_registrador=h['dni_responsable'],
            entidad_estado='DETALLE_PRESTAMO',
        )

    for h in datos['historial_prestamos']:
        prestamo_id = h['id_prestamo']
        detalles = por_prestamo[prestamo_id]
        evento, detalle_id = _identificar_evento_de_prestamo(h)
        if evento == 'Rectificación de devolución' and detalle_id in detalles_rectificados:
            continue
        referencia = f'Préstamo #{prestamo_id}'
        if evento:
            afectados = [d for d in detalles if d['id_detalle'] == detalle_id]
            if not afectados:
                if detalle_id is not None or 'id_bien' in (datos.get('sujeto') or {}):
                    continue
            else:
                referencia += f' / detalle #{detalle_id}'
        else:
            afectados = detalles
            evento = (
                'Estado del préstamo'
                if h['estado_anterior'] != h['estado_nuevo']
                else 'Seguimiento del préstamo'
            )
        agregar_evento_a_cronologia(
            h,
            h['fecha'],
            evento,
            referencia,
            entidad_estado='PRESTAMO',
            estado_anterior=None if evento in ('Ampliación de plazo', 'Discrepancia de devolución',
                                               'Solicitud de ampliación rechazada') else h['estado_anterior'],
            estado_nuevo=None if evento in ('Ampliación de plazo', 'Discrepancia de devolución',
                                            'Solicitud de ampliación rechazada') else h['estado_nuevo'],
            codigo_inventario=', '.join(d['codigo_inventario'] for d in afectados),
            recurso=', '.join(dict.fromkeys(d['recurso'] for d in afectados)),
            dni_registrador=h.get('dni_responsable'),
        )

    for h in datos['historial_bienes']:
        observacion = h.get('observacion')
        if h.get('entregado_a'):
            observacion = ' · '.join(filter(None, (observacion, f'Entregado a: {h["entregado_a"]}')))
        agregar_evento_a_cronologia(
            h,
            h['fecha'],
            'Estado del bien',
            f'Bien {h["codigo_inventario"]}',
            entidad_estado='BIEN_MATERIAL',
            observacion=observacion,
            dni_registrador=h.get('dni_responsable'),
        )
    for i in datos['incidencias_historicas']:
        metadatos = json.loads(i['datos']) if isinstance(i['datos'], str) else (i['datos'] or {})
        textos = dict.fromkeys(filter(None, (i['observacion'], metadatos.get('descripcion_sancion'))))
        agregar_evento_a_cronologia(
            i,
            i['fecha'],
            'Incidencia histórica: ' + i['causa'],
            f'Incidencia #{i["id_incidencia"]}',
            dni_registrador=i.get('dni_responsable'),
            observacion=' · '.join(textos),
        )
    aplicaciones_auditadas = {
        h['id_sancion'] for h in datos['historial_sanciones']
        if h['estado_anterior'] is None and h['estado_nuevo'] == 'ACTIVA'
    }
    cierres_auditados = {
        (h['id_sancion'], h['estado_nuevo']) for h in datos['historial_sanciones'] if _etiquetar_cierre_de_sancion(h)
    }
    for s in datos['sanciones']:
        if s['id_sancion'] not in aplicaciones_auditadas:
            agregar_evento_a_cronologia(
                s, s['fecha'], 'Sanción aplicada', f'Sanción #{s["id_sancion"]}',
                entidad_estado='SANCION',
                registrador=None, estado_nuevo='ACTIVA', observacion=s['motivo'],
            )
        # El último cierre de datos antiguos puede existir solo en la fila de la sanción.
        estado = s['estado']
        cierre = CIERRES_SANCION.get(estado)
        if cierre and s.get('fecha_cierre') and (s['id_sancion'], estado) not in cierres_auditados:
            agregar_evento_a_cronologia(
                s,
                s['fecha_cierre'],
                cierre,
                f'Sanción #{s["id_sancion"]}',
                entidad_estado='SANCION', estado_anterior=None,
                registrador=s.get('cerrada_por'),
                dni_registrador=s.get('dni_cierre'),
                estado_nuevo=estado,
                observacion=s.get('justificacion_cierre'),
            )
    for h in datos['historial_sanciones']:
        evento = ('Sanción aplicada' if h['estado_anterior'] is None and h['estado_nuevo'] == 'ACTIVA'
                  else _etiquetar_cierre_de_sancion(h) or 'Estado de sanción')
        agregar_evento_a_cronologia(
            h,
            h['fecha'],
            evento,
            f'Sanción #{h["id_sancion"]}',
            entidad_estado='SANCION',
            dni_registrador=h.get('dni_responsable'),
        )
    reservas_por_id = {}
    for linea in datos['reservas']:
        reserva = reservas_por_id.setdefault(linea['id_reserva'], dict(linea, bienes=[]))
        reserva['bienes'].append(linea)
    aperturas_auditadas = {
        h['id_reserva'] for h in datos['historial_reservas']
        if h['estado_anterior'] is None and h['estado_nuevo'] == 'EN_ESPERA'
    }
    for r in reservas_por_id.values():
        if r['id_reserva'] in aperturas_auditadas:
            continue
        agregar_evento_a_cronologia(
            r,
            r['fecha_solicitud'],
            'Solicitud registrada',
            f'Solicitud #{r["id_reserva"]}',
            entidad_estado='RESERVA',
            estado_nuevo='EN_ESPERA',
            registrador=None,
            observacion=f'{r.get("observaciones") or ""} Estado actual: {r["estado"]}.',
        )
    for h in datos['historial_reservas']:
        apertura = h['estado_anterior'] is None and h['estado_nuevo'] == 'EN_ESPERA'
        lineas = reservas_por_id.get(h['id_reserva'], {}).get('bienes', ())
        codigos = dict.fromkeys(linea['codigo_inventario'] for linea in lineas if linea['codigo_inventario'])
        recursos = dict.fromkeys(linea['recurso'] for linea in lineas)
        agregar_evento_a_cronologia(
            h,
            h['fecha'],
            'Solicitud registrada' if apertura else 'Estado de solicitud',
            f'Solicitud #{h["id_reserva"]}',
            entidad_estado='RESERVA',
            dni_registrador=h.get('dni_responsable'),
            codigo_inventario=', '.join(codigos) or None,
            recurso=', '.join(recursos) or None,
        )

    filas.sort(key=lambda fila: fila['fecha'] or datetime.min, reverse=True)
    prestamos = [
        dict(detalles[0], detalles=detalles) for detalles in por_prestamo.values()
    ]
    return dict(
        datos,
        reservas=list(reservas_por_id.values()),
        filas=filas,
        prestamos_agrupados=prestamos,
        resumen=dict(
            prestamos=len(prestamos),
            pendientes=sum(d['fecha_devolucion'] is None and not d.get('fecha_regularizacion')
                           for d in datos['prestamos']),
            eventos=len(filas),
        ),
    )
