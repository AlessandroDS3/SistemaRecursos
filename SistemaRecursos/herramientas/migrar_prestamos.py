"""Normaliza las reservas y los integrantes de una base instalada."""

import os
from pathlib import Path
import re

from repositorio.base_datos.conexion_mysql import MySQLConnection


def _crear_tabla(cursor, tabla, temporal):
    esquema = (Path(__file__).resolve().parents[1] / 'sql' / 'schema.sql').read_text(encoding='utf-8')
    definicion = re.search(rf'CREATE TABLE IF NOT EXISTS {tabla} \(.*?\) ENGINE=InnoDB;', esquema, re.S)
    if definicion is None:
        raise ValueError(f'No se encontró la definición vigente de {tabla}.')
    cursor.execute(
        definicion[0].replace(f'IF NOT EXISTS {tabla} (', f'{temporal} (', 1)
        .replace('CONSTRAINT fk_reserva_prestamo', 'CONSTRAINT fk_reserva_nueva_prestamo')
        .replace('REFERENCES reserva(', 'REFERENCES reserva_nueva(')
    )


def _comprobar_filas_anteriores(cursor):
    cursor.execute("""SELECT h.id_reserva FROM reserva h
        LEFT JOIN reserva p ON p.id_reserva=h.id_reserva_principal
        WHERE h.id_reserva_principal IS NOT NULL AND (
            p.id_reserva IS NULL OR p.id_reserva_principal IS NOT NULL
            OR h.dni_persona<>p.dni_persona OR h.fecha_solicitud<>p.fecha_solicitud
            OR h.fecha_requerida<>p.fecha_requerida OR h.estado<>p.estado
            OR NOT (h.fecha_preparacion <=> p.fecha_preparacion)
            OR NOT (h.fecha_limite_vencimiento <=> p.fecha_limite_vencimiento)
            OR h.observaciones<>p.observaciones OR h.salida_solicitada<>p.salida_solicitada
            OR (h.id_prestamo_ref IS NOT NULL AND NOT (h.id_prestamo_ref <=> p.id_prestamo_ref))
            OR (h.participantes IS NOT NULL AND h.participantes<>JSON_ARRAY()
                AND NOT (h.participantes <=> p.participantes))
        ) LIMIT 1""")
    fila = cursor.fetchone()
    if fila:
        raise ValueError(f'La línea antigua #{fila["id_reserva"]} tiene datos distintos de su cabecera.')

    cursor.execute("""SELECT pp.id_participante FROM participante_prestamo pp
        JOIN prestamo p ON p.id_prestamo=pp.id_prestamo
        WHERE pp.responsable AND pp.dni_persona<>p.dni_persona LIMIT 1""")
    fila = cursor.fetchone()
    if fila:
        raise ValueError(f'El participante #{fila["id_participante"]} figura como titular de otro DNI.')

    cursor.execute("""SELECT h.id_historial_estado FROM historial_estado h
        JOIN reserva r ON r.id_reserva=h.id_entidad WHERE h.entidad='RESERVA'
        AND r.id_reserva_principal IS NOT NULL
        AND h.datos IS NOT NULL AND JSON_TYPE(h.datos)<>'OBJECT' LIMIT 1""")
    fila = cursor.fetchone()
    if fila:
        raise ValueError(f'El evento de reserva #{fila["id_historial_estado"]} requiere revisión.')


def _copiar_datos(cursor, tablas):
    _crear_tabla(cursor, 'reserva', 'reserva_nueva')
    _crear_tabla(cursor, 'detalle_reserva', 'detalle_reserva_nuevo')
    _crear_tabla(cursor, 'participante_prestamo', 'participante_prestamo_nuevo')
    columnas = ('id_reserva,dni_persona,fecha_solicitud,fecha_requerida,fecha_preparacion,'
                'fecha_limite_vencimiento,observaciones,salida_solicitada,id_prestamo_ref,participantes,estado')
    cursor.execute(f"""INSERT INTO reserva_nueva ({columnas})
        SELECT {columnas} FROM reserva WHERE id_reserva_principal IS NULL""")
    cursor.execute("""INSERT INTO detalle_reserva_nuevo (id_detalle_reserva,id_reserva,id_recurso,id_bien)
        SELECT id_reserva,COALESCE(id_reserva_principal,id_reserva),id_recurso,id_bien FROM reserva""")
    cursor.execute("""INSERT INTO participante_prestamo_nuevo (id_participante,id_prestamo,dni_persona)
        SELECT pp.id_participante,pp.id_prestamo,pp.dni_persona FROM participante_prestamo pp
        JOIN prestamo p ON p.id_prestamo=pp.id_prestamo WHERE pp.dni_persona<>p.dni_persona""")

    cursor.execute("""SELECT
        (SELECT COUNT(*) FROM reserva_nueva)=(SELECT COUNT(*) FROM reserva WHERE id_reserva_principal IS NULL)
        AND (SELECT COUNT(*) FROM detalle_reserva_nuevo)=(SELECT COUNT(*) FROM reserva)
        AND (SELECT COUNT(*) FROM participante_prestamo_nuevo)=(
            SELECT COUNT(*) FROM participante_prestamo pp JOIN prestamo p USING (id_prestamo)
            WHERE pp.dni_persona<>p.dni_persona) AS coincide""")
    if not cursor.fetchone()['coincide']:
        raise ValueError('Las cantidades de reservas y participantes no coinciden después de copiar los datos.')

    proxima_reserva = int(tablas['reserva'])
    proximo_participante = int(tablas['participante_prestamo'])
    cursor.execute(f'ALTER TABLE reserva_nueva AUTO_INCREMENT={proxima_reserva}')
    cursor.execute(f'ALTER TABLE detalle_reserva_nuevo AUTO_INCREMENT={proxima_reserva}')
    cursor.execute(f'ALTER TABLE participante_prestamo_nuevo AUTO_INCREMENT={proximo_participante}')
    cursor.execute("""RENAME TABLE reserva TO reserva_legacy, reserva_nueva TO reserva,
        detalle_reserva_nuevo TO detalle_reserva, participante_prestamo TO participante_prestamo_legacy,
        participante_prestamo_nuevo TO participante_prestamo""")


def _actualizar_historial(cursor):
    cursor.execute("""UPDATE historial_estado h JOIN reserva_legacy r ON r.id_reserva=h.id_entidad
        SET h.id_entidad=r.id_reserva_principal,
            h.datos=JSON_SET(COALESCE(h.datos,JSON_OBJECT()),'$.id_reserva_anterior',r.id_reserva)
        WHERE h.entidad='RESERVA' AND r.id_reserva_principal IS NOT NULL""")


def migrar_prestamos(conexion: MySQLConnection) -> bool:
    """Ejecutar con el servidor y el procesador detenidos y con un respaldo previo."""
    with conexion.abrir_sesion(guardar_cambios=True) as cursor:
        cursor.execute('SET SESSION information_schema_stats_expiry=0')
        cursor.execute("""SELECT TABLE_NAME AS tabla,AUTO_INCREMENT AS siguiente FROM information_schema.TABLES
            WHERE TABLE_SCHEMA=DATABASE()""")
        tablas = {fila['tabla']: fila['siguiente'] for fila in cursor.fetchall()}
        cursor.execute("""SELECT TABLE_NAME AS tabla,COLUMN_NAME AS columna FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('reserva','participante_prestamo')""")
        columnas = {(fila['tabla'], fila['columna']) for fila in cursor.fetchall()}

        if {'reserva_nueva', 'detalle_reserva_nuevo', 'participante_prestamo_nuevo'} & tablas.keys():
            raise ValueError('Hay tablas de una migración interrumpida. Revisa la copia antes de volver a ejecutar.')
        if not {'reserva', 'participante_prestamo', 'historial_estado'} <= tablas.keys():
            raise ValueError('La base no contiene las tablas de préstamos requeridas.')
        reserva_anterior = ('reserva', 'id_reserva_principal') in columnas
        participantes_anteriores = ('participante_prestamo', 'responsable') in columnas
        archivos = {'reserva_legacy', 'participante_prestamo_legacy'} & tablas.keys()
        if not reserva_anterior and not participantes_anteriores and 'detalle_reserva' in tablas:
            if 'reserva_legacy' in archivos:
                _actualizar_historial(cursor)
            return False
        if archivos or 'detalle_reserva' in tablas or not (reserva_anterior and participantes_anteriores):
            raise ValueError('El esquema no coincide con la versión anterior de reservas y participantes.')
        _comprobar_filas_anteriores(cursor)
        _copiar_datos(cursor, tablas)
        _actualizar_historial(cursor)
        return True


if __name__ == '__main__':
    if not os.getenv('DB_NAME', '').strip():
        raise SystemExit('Define DB_NAME con el nombre de la base existente que quieres migrar.')
    try:
        cambiada = migrar_prestamos(MySQLConnection())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print('Migración de préstamos completada.' if cambiada else 'El esquema de préstamos ya estaba actualizado.')
