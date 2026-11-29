"""Vincula las sanciones con el detalle y conserva las incidencias en el historial."""

import os
from pathlib import Path
import re

from repositorio.base_datos.conexion_mysql import MySQLConnection


def _preparar_historial(cursor):
    cursor.execute("SHOW COLUMNS FROM historial_estado LIKE 'entidad'")
    fila = cursor.fetchone()
    tipo = fila['Type']
    if not re.fullmatch(r"enum\('[A-Z_]+'(?:,'[A-Z_]+')*\)", tipo):
        raise ValueError('La clasificación del historial requiere revisión antes de migrar.')
    if "'INCIDENCIA_HISTORICA'" not in tipo:
        cursor.execute(f"ALTER TABLE historial_estado MODIFY entidad {tipo[:-1]},'INCIDENCIA_HISTORICA') NOT NULL")


def _copiar_sanciones(cursor, siguiente):
    esquema = (Path(__file__).resolve().parents[1] / 'sql' / 'schema.sql').read_text(encoding='utf-8')
    definicion = re.search(r'CREATE TABLE IF NOT EXISTS sancion \(.*?\) ENGINE=InnoDB;', esquema, re.S)
    if definicion is None:
        raise ValueError('No se encontró la definición vigente de sanción.')
    cursor.execute(definicion[0].replace('IF NOT EXISTS sancion (', 'sancion_nueva (', 1))
    cursor.execute("""INSERT INTO sancion_nueva (
        id_sancion,id_detalle,causa,motivo,fecha,estado,fecha_cierre,dni_cierre,justificacion_cierre,
        gravedad,dias_leve,dias_grave,dias_espera_perdida,fecha_inicio_nivel,fecha_fin,fecha_revision,
        fecha_regularizacion,tipo_regularizacion,dni_regularizacion,observacion_regularizacion,
        id_bien_reposicion,fecha_recuperacion_original)
        SELECT s.id_sancion,i.id_detalle,i.tipo,s.motivo,s.fecha,s.estado,
            s.fecha_levantamiento,s.dni_levantamiento,s.justificacion_levantamiento,
            s.gravedad,s.dias_leve,s.dias_grave,s.dias_espera_perdida,s.fecha_inicio_nivel,s.fecha_fin,s.fecha_revision,
            s.fecha_regularizacion,s.tipo_regularizacion,s.dni_regularizacion,s.observacion_regularizacion,
            s.id_bien_reposicion,s.fecha_recuperacion_original
        FROM sancion s JOIN incidencia i ON i.id_incidencia=s.id_incidencia_ref""")
    cursor.execute('SELECT (SELECT COUNT(*) FROM sancion_nueva)=(SELECT COUNT(*) FROM sancion) AS coincide')
    if not cursor.fetchone()['coincide']:
        raise ValueError('Las cantidades de sanciones difieren. Revisa las referencias a incidencias.')
    cursor.execute(f'ALTER TABLE sancion_nueva AUTO_INCREMENT={int(siguiente)}')


def _archivar_incidencias(cursor):
    cursor.execute("""INSERT INTO historial_estado
        (entidad,id_entidad,estado_nuevo,fecha,dni_responsable,observacion,datos)
        SELECT 'INCIDENCIA_HISTORICA',i.id_detalle,i.estado,i.fecha,i.dni_registrador,i.descripcion,
            JSON_OBJECT('id_incidencia',i.id_incidencia,'id_sancion',s.id_sancion,'causa',i.tipo,
                        'descripcion_sancion',s.descripcion)
        FROM incidencia_legacy i LEFT JOIN sancion_legacy s ON s.id_incidencia_ref=i.id_incidencia
        WHERE NOT EXISTS(SELECT 1 FROM historial_estado h
            WHERE h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=i.id_detalle
              AND h.datos->>'$.id_incidencia'=CAST(i.id_incidencia AS CHAR))""")
    cursor.execute("""SELECT COUNT(*) AS pendientes FROM incidencia_legacy i
        WHERE NOT EXISTS(SELECT 1 FROM historial_estado h
            WHERE h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=i.id_detalle
              AND h.datos->>'$.id_incidencia'=CAST(i.id_incidencia AS CHAR))""")
    if cursor.fetchone()['pendientes']:
        raise ValueError('Quedaron incidencias pendientes de incorporar al historial.')


def migrar_sanciones(conexion: MySQLConnection) -> bool:
    """Ejecutar con la aplicación y el procesador detenidos y un respaldo previo."""
    with conexion.abrir_sesion(guardar_cambios=True) as cursor:
        cursor.execute('SET SESSION information_schema_stats_expiry=0')
        cursor.execute("""SELECT TABLE_NAME AS tabla,AUTO_INCREMENT AS siguiente FROM information_schema.TABLES
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN
            ('sancion','incidencia','historial_estado','sancion_nueva','sancion_legacy','incidencia_legacy')""")
        tablas = {fila['tabla']: fila['siguiente'] for fila in cursor.fetchall()}
        if not {'sancion', 'historial_estado'} <= tablas.keys():
            raise ValueError('La base no contiene las tablas de control requeridas.')
        cursor.execute('SHOW COLUMNS FROM sancion')
        columnas = {fila['Field'] for fila in cursor.fetchall()}
        archivadas = {'sancion_legacy', 'incidencia_legacy'} & tablas.keys()
        if 'sancion_nueva' in tablas:
            raise ValueError('Hay una migración interrumpida. Revisa la copia antes de repetirla.')
        if 'id_incidencia_ref' not in columnas and {'id_detalle', 'causa'} <= columnas:
            if archivadas == {'sancion_legacy', 'incidencia_legacy'}:
                _archivar_incidencias(cursor)
            elif archivadas or 'incidencia' in tablas:
                raise ValueError('Se encontró una combinación de tablas de distintas versiones.')
            return False
        if 'id_incidencia_ref' not in columnas or 'incidencia' not in tablas or archivadas:
            raise ValueError('El esquema no coincide con la versión anterior de control.')
        cursor.execute("""SELECT i.id_detalle FROM sancion s
            JOIN incidencia i ON i.id_incidencia=s.id_incidencia_ref
            WHERE s.estado='ACTIVA' GROUP BY i.id_detalle HAVING COUNT(*)>1 LIMIT 1""")
        fila = cursor.fetchone()
        if fila:
            raise ValueError(f'El detalle #{fila["id_detalle"]} tiene varias sanciones activas. Revísalas antes de migrar.')
        _preparar_historial(cursor)
        _copiar_sanciones(cursor, tablas['sancion'])
        cursor.execute("""RENAME TABLE sancion TO sancion_legacy, sancion_nueva TO sancion,
            incidencia TO incidencia_legacy""")
        _archivar_incidencias(cursor)
        return True


if __name__ == '__main__':
    if not os.getenv('DB_NAME', '').strip():
        raise SystemExit('Define DB_NAME con el nombre de la base existente que quieres migrar.')
    try:
        cambiada = migrar_sanciones(MySQLConnection())
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print('Migración de sanciones completada.' if cambiada else 'El esquema de control ya estaba actualizado.')
