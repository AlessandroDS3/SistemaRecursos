"""Regreso a listados con filtros, limitado a rutas internas conocidas."""

from urllib.parse import parse_qsl, urlsplit

from flask import request, url_for


def obtener_url_de_regreso_a_prestamos():
    return _obtener_url_de_regreso('prestamos.consultar_prestamos')


def obtener_url_de_regreso_a_reservas():
    return _obtener_url_de_regreso('reservas.consultar_reservas')


def _obtener_url_de_regreso(endpoint):
    listado = url_for(endpoint)
    origen = request.form if request.method == 'POST' and 'volver' in request.form else request.args
    try:
        destino = urlsplit(origen.get('volver', ''))
        if destino.scheme or destino.netloc or destino.path != listado:
            return listado
        filtros = {
            clave: valor
            for clave, valor in parse_qsl(destino.query, max_num_fields=20)
            if clave in ('q', 'estado', 'pagina') and len(valor) <= 120
        }
    except ValueError:
        return listado
    return url_for(endpoint, **filtros)


def obtener_url_del_detalle_de_prestamo(identificador):
    volver = obtener_url_de_regreso_a_prestamos()
    parametros = {'volver': volver} if volver != url_for('prestamos.consultar_prestamos') else {}
    return url_for('prestamos.consultar_prestamo', identificador=identificador, **parametros)
