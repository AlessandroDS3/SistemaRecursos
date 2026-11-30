from urllib.parse import parse_qsl, urlsplit

from flask import request, url_for


def retorno_administracion():
    """Conserva filtros del inventario sin aceptar redirecciones externas."""
    destino = urlsplit(request.values.get('retorno', ''))
    ruta = url_for('recursos.consultar_administracion_recursos')
    if destino.scheme or destino.netloc or destino.path != ruta:
        return ''
    permitidos = {'q', 'id_categoria', 'estado', 'vista', 'desplegar'}
    filtros = {clave: valor for clave, valor in parse_qsl(destino.query) if clave in permitidos}
    return url_for('recursos.consultar_administracion_recursos', **filtros)
