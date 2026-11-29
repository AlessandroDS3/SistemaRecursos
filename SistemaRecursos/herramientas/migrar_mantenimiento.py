"""Traslada el mantenimiento antiguo al historial de bienes en una transacción."""

import json
import os

from repositorio.base_datos.conexion_mysql import MySQLConnection


def _guardar_evento(cursor, mantenimiento, fase, anterior, nuevo, fecha, actor, observacion, datos):
    identificador = mantenimiento['id_mantenimiento']
    cursor.execute(
        """SELECT id_historial_estado, fecha, observacion, datos FROM historial_estado
        WHERE entidad='BIEN_MATERIAL' AND id_entidad=%s AND estado_anterior <=> %s
        AND estado_nuevo=%s AND dni_responsable <=> %s""",
        (mantenimiento['id_bien'], anterior, nuevo, actor),
    )
    candidatas = []
    etiqueta = f'Mantenimiento #{identificador} {"abierto" if fase == "envio" else "cerrado"}:'
    for fila in cursor.fetchall():
        metadatos = json.loads(fila['datos']) if fila['datos'] else {}
        if not isinstance(metadatos, dict):
            metadatos = {'datos_historial_original': metadatos}
        if 'id_mantenimiento_anterior' in metadatos:
            if (metadatos['id_mantenimiento_anterior'], metadatos.get('fase_mantenimiento')) == (identificador, fase):
                return False
            continue
        texto = fila['observacion'] or ''
        if texto.startswith(etiqueta):
            prioridad = 0
        elif fila['fecha'] == fecha:
            prioridad = 1
        elif observacion and texto == observacion and abs((fila['fecha'] - fecha).total_seconds()) <= 5:
            prioridad = 2
        else:
            continue
        candidatas.append((prioridad, fila, metadatos))

    datos = dict(datos, id_mantenimiento_anterior=identificador, fase_mantenimiento=fase)
    if candidatas:
        mejor = min(c[0] for c in candidatas)
        coincidencias = [(fila, metadatos) for prioridad, fila, metadatos in candidatas if prioridad == mejor]
        if len(coincidencias) != 1:
            raise ValueError(f'Hay más de un evento posible para el mantenimiento #{identificador} ({fase}).')
        fila, metadatos = coincidencias[0]
        cursor.execute('UPDATE historial_estado SET fecha=%s, datos=%s WHERE id_historial_estado=%s',
                       (fecha, json.dumps(metadatos | datos, ensure_ascii=False), fila['id_historial_estado']))
        return False

    cursor.execute(
        """INSERT INTO historial_estado
        (entidad,id_entidad,estado_anterior,estado_nuevo,fecha,dni_responsable,observacion,datos)
        VALUES ('BIEN_MATERIAL',%s,%s,%s,%s,%s,%s,%s)""",
        (mantenimiento['id_bien'], anterior, nuevo, fecha, actor, observacion, json.dumps(datos, ensure_ascii=False)),
    )
    return True


def migrar_mantenimiento(conexion: MySQLConnection) -> tuple[int, int]:
    """Devuelve los eventos verificados y cuántos fue necesario insertar."""
    eventos = insertados = 0
    with conexion.abrir_sesion(guardar_cambios=True) as cursor:
        cursor.execute('SELECT * FROM mantenimiento_bien ORDER BY id_mantenimiento')
        for mantenimiento in cursor.fetchall():
            estimada = mantenimiento['fecha_fin_estimada']
            datos = {'tipo_mantenimiento': mantenimiento['tipo'], 'motivo_mantenimiento': mantenimiento['motivo']}
            if estimada is not None:
                datos['fecha_fin_estimada'] = estimada.isoformat()
            insertados += _guardar_evento(
                cursor, mantenimiento, 'envio', mantenimiento['estado_previo'], 'MANTENIMIENTO',
                mantenimiento['fecha_inicio'], mantenimiento['dni_apertura'], mantenimiento['motivo'], datos,
            )
            eventos += 1
            if mantenimiento['fecha_fin_real'] is not None:
                cierre = mantenimiento['observacion_cierre']
                insertados += _guardar_evento(
                    cursor, mantenimiento, 'recepcion', 'MANTENIMIENTO', mantenimiento['resultado'],
                    mantenimiento['fecha_fin_real'], mantenimiento['dni_cierre'], cierre, {'observacion_cierre': cierre},
                )
                eventos += 1
    return eventos, insertados


if __name__ == '__main__':
    if not os.getenv('DB_NAME', '').strip():
        raise SystemExit('Define DB_NAME con el nombre de la base existente que quieres migrar.')
    verificados, nuevos = migrar_mantenimiento(MySQLConnection())
    print(f'Eventos de mantenimiento verificados: {verificados}. Insertados: {nuevos}.')
