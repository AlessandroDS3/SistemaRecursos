"""Ejecuta los mismos archivos SQL que se entregan para MySQL Workbench."""

from pathlib import Path


def ejecutar_archivo_sql(conexion, nombre):
    sql = (Path(__file__).parents[1] / 'sql' / nombre).read_text(encoding='utf-8')
    resultados = []
    with conexion.abrir_sesion(guardar_cambios=True) as cursor:
        cursor.execute('SET SESSION sql_safe_updates=1')
        cursor.execute(sql)
        while True:
            if cursor.with_rows:
                resultados.extend(cursor.fetchall())
            if not cursor.nextset():
                break
    return resultados


def instalar_alta_sql(conexion):
    sql = (Path(__file__).parents[1] / 'sql' / 'crear_administrador.sql').read_text(encoding='utf-8')
    sql = 'DELIMITER $$\n' + sql.split('DELIMITER $$\n', 1)[1].split('\nCALL sr_crear_administrador(', 1)[0]
    with conexion.abrir_sesion(guardar_cambios=True) as cursor:
        cursor.execute('SET SESSION sql_safe_updates=1')
        cursor.execute(sql)
        while cursor.nextset():
            pass
