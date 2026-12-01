"""Recuperación de formularios sin repetir escrituras ni guardar contraseñas."""

from functools import wraps
import re
import unicodedata

from flask import g, request

from dominio.compartido.validacion import Conflicto, VersionDesactualizada


def leer_filtros_inventario(argumentos):
    filtros = argumentos.to_dict()
    filtros['solo_disponibles'] = argumentos.get('solo_disponibles') == '1'
    return filtros


def leer_observaciones_de_entrega(formulario):
    observaciones = {}
    for campo in formulario:
        coincidencia = re.fullmatch(r'observacion_entrega_([1-9][0-9]{0,9})', campo)
        if coincidencia:
            observaciones[int(coincidencia[1])] = formulario[campo]
    return observaciones


def _normalizar_mensaje_de_error(texto):
    return ''.join(
        c for c in unicodedata.normalize('NFD', texto.lower()) if not unicodedata.combining(c)
    )


def recuperar_formulario_tras_error(mostrar, *, recargar=None):
    def decorar_recuperacion_del_formulario(operacion):
        @wraps(operacion)
        def ejecutar_con_recuperacion_del_formulario(*args, **kwargs):
            try:
                return operacion(*args, **kwargs)
            except ValueError as error:
                if request.method != 'POST':
                    raise
                g.error_formulario = str(error)
                prefijo = {
                    'ampliaciones.ampliar_prestamo': 'ampliacion',
                    'prestamos.registrar_perdida_bien_material': 'perdida',
                    'ampliaciones.solicitar_ampliacion': 'solicitud',
                    'prestamos.registrar_discrepancia_devolucion': 'discrepancia',
                    'prestamos.rectificar_devolucion': 'rectificacion',
                    'sanciones.evaluar_falta_en_detalle_prestamo': 'evaluacion',
                }.get(request.endpoint)
                g.formulario_id = (
                    f'{prefijo}-{request.view_args["id_detalle"]}'
                    if prefijo
                    else request.form.get('_formulario', '')
                )
                if request.endpoint in ('ampliaciones.aprobar_solicitud_ampliacion', 'ampliaciones.rechazar_solicitud_ampliacion'):
                    accion = 'aprobar' if request.endpoint.endswith('aprobar_solicitud_ampliacion') else 'rechazo'
                    g.formulario_id = f'{accion}-solicitud-{request.view_args["identificador"]}'
                if request.endpoint == 'reservas.entregar_reserva':
                    g.formulario_id = 'entrega-reserva'
                elif request.endpoint in ('reservas.cancelar_reserva', 'reservas.rechazar_reserva', 'reservas.expirar_reserva'):
                    accion = request.endpoint.split('.')[1].removesuffix('_reserva')
                    g.formulario_id = f'formulario-{accion}-reserva'
                g.valores_formulario = {
                    nombre: request.form.getlist(nombre)
                    for nombre in request.form
                    if nombre.lower() not in ('codigo', 'codigo_activacion', 'codigo_recuperacion')
                    and not any(
                        s in nombre.lower()
                        for s in ('clave', 'password', 'contrasena', 'csrf', 'confirmacion',
                                  'token', 'secreto')
                    )
                }
                g.errores_campos = _asociar_mensaje_al_campo_del_formulario(str(error))
                if recargar is not None and isinstance(error, VersionDesactualizada):
                    g.url_recargar_formulario = recargar(*args, **kwargs)
                return mostrar(*args, **kwargs), 409 if isinstance(error, Conflicto) else 400

        return ejecutar_con_recuperacion_del_formulario

    return decorar_recuperacion_del_formulario


def _asociar_mensaje_al_campo_del_formulario(mensaje):
    aliases = {
        'codigo_inventario': 'codigo de inventario',
        'numero_serie': 'serie del fabricante',
        'fecha_adquisicion': 'fecha de adquisicion',
        'nombre_usuario': 'usuario',
        'dni': 'dni',
        'cui': 'cui',
        'nombres': 'nombres',
        'apellidos': 'apellidos',
        'correo': 'correo',
        'entregado_a': 'entregado a',
        'telefono': 'telefono',
        'ciclo': 'ciclo',
        'id_categoria': 'categoria',
        'id_recurso': 'recurso',
        'fecha_requerida': 'fecha',
        'plazo_maximo': 'plazo',
        'cantidad': 'tiempo adicional',
        'motivo': 'motivo',
        'justificacion': 'justificacion',
        'hora_apertura': 'apertura',
        'hora_cierre': 'cierre',
    }
    texto = _normalizar_mensaje_de_error(mensaje)
    if (
        'dni' in texto
        and re.fullmatch(r'\d{8}', request.form.get('dni', ''))
        and 'cui' in request.form
    ):
        if not re.fullmatch(r'\d{8}', request.form['cui']):
            return {'cui': mensaje}
    if 'observacion' in texto:
        detalles = request.form.getlist('detalles')
        if len(detalles) == 1 and (nombre := f'observacion_{detalles[0]}') in request.form:
            return {nombre: mensaje}
    candidatos = [
        (nombre, aliases.get(nombre, nombre.replace('_', ' '))) for nombre in request.form
    ]
    for nombre, etiqueta in sorted(candidatos, key=lambda fila: -len(fila[1])):
        if re.search(r'\b' + re.escape(etiqueta) + r'\b', texto):
            return {nombre: mensaje}
    return {}


def valor_formulario(nombre, actual='', formulario=''):
    if getattr(g, 'formulario_id', '') and g.formulario_id != formulario:
        return actual
    valores = getattr(g, 'valores_formulario', {})
    return valores[nombre][0] if valores.get(nombre) else actual


def error_campo(nombre, formulario=''):
    if getattr(g, 'formulario_id', '') and g.formulario_id != formulario:
        return ''
    return getattr(g, 'errores_campos', {}).get(nombre, '')


def generar_id_del_campo(nombre):
    g.indice_campo = getattr(g, 'indice_campo', 0) + 1
    return f'campo-{nombre}-{g.indice_campo}'
