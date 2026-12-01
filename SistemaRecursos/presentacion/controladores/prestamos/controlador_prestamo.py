from datetime import timezone
from urllib.parse import parse_qsl, urlsplit
from werkzeug.datastructures import MultiDict
from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, url_for
from presentacion.seguridad import requiere_permiso
from presentacion.formularios import leer_observaciones_de_entrega, recuperar_formulario_tras_error
from presentacion.navegacion import obtener_url_del_detalle_de_prestamo, obtener_url_de_regreso_a_prestamos
from dominio.compartido.validacion import validar_identificadores_seleccionados
from dominio.gestion_prestamos.devolucion import Devolucion
from dominio.gestion_prestamos.prestamo import FILTROS_ESTADO_PRESTAMO


def _preparar_bien_para_formulario_prestamo(bien):
    return dict(
        id_bien=bien['id_bien'],
        id_recurso=bien['id_recurso'],
        id_categoria=bien['id_categoria'],
        codigo_inventario=bien['codigo_inventario'],
        recurso=bien['recurso'],
        ubicacion=bien['ubicacion'],
        estado=bien['estado'],
    )


VISTA_PRESTAMO = 'prestamos/vista_prestamo.html'

class ControladorPrestamo:
    def __init__(self, servicio, bienes, recursos, politicas, ampliaciones=None):
        self.servicio, self.bienes, self.recursos, self.politicas = (
            servicio,
            bienes,
            recursos,
            politicas,
        )
        self.ampliaciones = ampliaciones
        self.blueprint = Blueprint('prestamos', __name__, url_prefix='/prestamos')
        self.blueprint.add_url_rule(
            '/bienes', 'consultar_bienes_disponibles', self.consultar_bienes_disponibles
        )
        self.blueprint.add_url_rule(
            '/condiciones-entrega', 'consultar_condiciones_de_entrega', self.consultar_condiciones_de_entrega,
        )
        for ruta, nombre, funcion, metodos in (
            ('', 'consultar_prestamos', self.consultar_prestamos, ['GET']),
            ('/nuevo', 'registrar_prestamo', self.registrar_prestamo, ['GET', 'POST']),
            ('/autorizaciones', 'autorizar_operacion_propia', self.autorizar_operacion_propia, ['POST']),
            ('/<int:identificador>/detalles/<int:id_detalle>/discrepancia',
             'registrar_discrepancia_devolucion', self.registrar_discrepancia_devolucion, ['POST']),
            ('/<int:identificador>/detalles/<int:id_detalle>/rectificar',
             'rectificar_devolucion', self.rectificar_devolucion, ['POST']),
            ('/<int:identificador>', 'consultar_prestamo', self.consultar_prestamo, ['GET']),
            (
                '/<int:identificador>/devolver',
                'registrar_devolucion',
                self.registrar_devolucion,
                ['POST'],
            ),
            (
                '/<int:identificador>/detalles/<int:id_detalle>/perdida',
                'registrar_perdida_bien_material',
                self.registrar_perdida_bien_material,
                ['POST'],
            ),
            (
                '/vencimientos',
                'registrar_vencimientos_de_prestamos',
                self.registrar_vencimientos_de_prestamos,
                ['POST'],
            ),
        ):
            self.blueprint.add_url_rule(ruta, nombre, funcion, methods=metodos)

    @requiere_permiso('PRESTAMOS_PROPIOS_CONSULTAR', 'PRESTAMOS_GESTIONAR')
    def consultar_prestamos(self):
        gestionar = g.usuario.tiene_permiso('PRESTAMOS_GESTIONAR')
        filtros = request.args
        if request.method == 'POST' and request.endpoint == 'prestamos.autorizar_operacion_propia':
            filtros = MultiDict(parse_qsl(urlsplit(obtener_url_de_regreso_a_prestamos()).query))
        filas = self.servicio.consultar_prestamos(
            filtros, None if gestionar else g.usuario.dni
        )
        return render_template(
            VISTA_PRESTAMO,
            modo='lista',
            prestamos=filas,
            gestionar=gestionar,
            estados=FILTROS_ESTADO_PRESTAMO,
            filtros=filtros,
            volver=url_for(
                'prestamos.consultar_prestamos',
                **{k: filtros[k] for k in ('q', 'estado', 'pagina') if k in filtros},
            ),
        )

    @requiere_permiso('USUARIOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self: self.consultar_prestamos())
    def autorizar_operacion_propia(self):
        identificador = self.servicio.autorizar_operacion_propia(request.form, g.usuario.id_usuario)
        flash(f'Autorización #{identificador}. Es válida para un uso durante 24 horas.')
        return redirect(obtener_url_de_regreso_a_prestamos())

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def consultar_bienes_disponibles(self):
        filtros = dict(request.args, estado='DISPONIBLE')
        return jsonify(
            resultados=[
                _preparar_bien_para_formulario_prestamo(b) for b in self.bienes.consultar_bienes_materiales(filtros)
            ]
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def consultar_condiciones_de_entrega(self):
        impedimento, condiciones = self.politicas.consultar_condiciones_de_entrega()
        for condicion in condiciones:
            fecha = condicion['fecha_limite']
            condicion['fecha_limite'] = fecha.replace(tzinfo=timezone.utc).isoformat() if fecha else None
        respuesta = jsonify(impedimento=impedimento, politicas=condiciones)
        respuesta.cache_control.no_store = True
        return respuesta

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self: self._mostrar_formulario_prestamo())
    def registrar_prestamo(self):
        if request.method == 'POST':
            formulario = request.form
            datos = dict(
                dni_persona=formulario.get('dni_persona'),
                bienes=validar_identificadores_seleccionados(formulario.getlist('bienes')),
                participantes=[
                    d.strip()
                    for entrada in formulario.getlist('participantes')
                    for d in entrada.split(',')
                    if d.strip()
                ],
                tipo_prestamo=formulario.get('tipo_prestamo', 'INDIVIDUAL'),
                acepta_condiciones=formulario.get('acepta_condiciones') == '1',
                salida_solicitada=formulario.get('salida_solicitada') == '1',
                observaciones=formulario.get('observaciones'),
                observaciones_por_bien=leer_observaciones_de_entrega(formulario),
                autorizacion=formulario.get('autorizacion'),
            )
            identificador = self.servicio.registrar_prestamo(datos, g.usuario.id_usuario)
            flash('Préstamo registrado.')
            return redirect(obtener_url_del_detalle_de_prestamo(identificador))
        return self._mostrar_formulario_prestamo()

    def _mostrar_formulario_prestamo(self):
        bien = None
        id_bien = request.args.get('id_bien')
        if id_bien:
            if request.method == 'GET':
                bien = self.bienes.consultar_bien_disponible_para_prestamo(id_bien)
            else:
                bien = self.bienes.consultar_bien_material(id_bien)
        id_recurso = bien['id_recurso'] if bien else request.args.get('id_recurso')
        recurso = self.recursos.consultar_recurso(id_recurso) if id_recurso else None
        filtros = {'estado': 'DISPONIBLE'}
        if recurso:
            filtros['id_recurso'] = recurso['id_recurso']
        return render_template(
            VISTA_PRESTAMO,
            modo='formulario',
            bienes=[_preparar_bien_para_formulario_prestamo(b) for b in self.bienes.consultar_bienes_materiales(filtros)],
            bien_seleccionado=bien['id_bien'] if bien else None,
            bien_inicial=_preparar_bien_para_formulario_prestamo(bien) if bien else None,
            bienes_recuperados=(
                [
                    _preparar_bien_para_formulario_prestamo(b)
                    for b in self.bienes.consultar_bienes_materiales({})
                    if str(b['id_bien']) in request.form.getlist('bienes')
                ]
                if request.method == 'POST'
                else []
            ),
            hay_politicas=bool(self.politicas.consultar_politicas_prestamo()),
            horario=self.politicas.consultar_horario_y_plazos_de_reserva(),
            recurso_contexto=recurso,
            cancelar_url=(
                url_for('recursos.consultar_recurso', identificador=recurso['id_recurso'])
                if recurso
                else obtener_url_de_regreso_a_prestamos()
            ),
            volver=obtener_url_de_regreso_a_prestamos(),
        )

    @requiere_permiso('PRESTAMOS_PROPIOS_CONSULTAR', 'PRESTAMOS_GESTIONAR')
    def consultar_prestamo(self, identificador):
        return self.mostrar_ficha_del_prestamo(identificador)

    def mostrar_ficha_del_prestamo(self, identificador, *, vista_propia=False):
        usuario = g.usuario
        gestionar = not vista_propia and usuario.tiene_permiso('PRESTAMOS_GESTIONAR')
        prestamo = self.servicio.consultar_prestamo(identificador, usuario.dni, gestionar)
        solicitudes = self.ampliaciones.consultar_solicitudes_ampliacion(
            estado=None, prestamo=identificador,
        ) if self.ampliaciones else []
        operaciones = self.servicio.operaciones_disponibles_del_prestamo(prestamo, solicitudes, usuario, gestionar=gestionar)
        return render_template(
            VISTA_PRESTAMO,
            modo='detalle',
            volver=obtener_url_de_regreso_a_prestamos(),
            **operaciones,
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self.consultar_prestamo(identificador))
    def registrar_devolucion(self, identificador):
        formulario = request.form
        detalles = validar_identificadores_seleccionados(formulario.getlist('detalles'))
        devoluciones = [
            Devolucion(
                id_detalle=detalle, condicion=formulario.get(f'condicion_{detalle}'),
                observacion=formulario.get(f'observacion_{detalle}', ''),
                evaluacion_danio=formulario.get(f'evaluacion_danio_{detalle}'),
            )
            for detalle in detalles
        ]
        self.servicio.registrar_devolucion(
            identificador, devoluciones, g.usuario.id_usuario, autorizacion=formulario.get('autorizacion'),
        )
        flash('Devolución registrada.')
        return redirect(obtener_url_del_detalle_de_prestamo(identificador))

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador, id_detalle: self.consultar_prestamo(identificador))
    def registrar_discrepancia_devolucion(self, identificador, id_detalle):
        self.servicio.registrar_discrepancia_devolucion(
            identificador, id_detalle, request.form.get('motivo'), g.usuario.id_usuario,
        )
        flash('Discrepancia anotada. El bien sigue pendiente de devolución.')
        return redirect(obtener_url_del_detalle_de_prestamo(identificador) + '#devolucion')

    @requiere_permiso('USUARIOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador, id_detalle: self.consultar_prestamo(identificador))
    def rectificar_devolucion(self, identificador, id_detalle):
        self.servicio.rectificar_devolucion(identificador, id_detalle, request.form.get('motivo'), g.usuario.id_usuario)
        flash('Devolución rectificada. El bien vuelve a quedar pendiente y se conserva el registro anterior.')
        return redirect(obtener_url_del_detalle_de_prestamo(identificador) + '#devolucion')

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, identificador, id_detalle: self.consultar_prestamo(identificador)
    )
    def registrar_perdida_bien_material(self, identificador, id_detalle):
        self.servicio.registrar_perdida_bien_material(
            identificador, id_detalle, request.form.get('motivo'), g.usuario.id_usuario,
            gravedad=request.form.get('gravedad', 'GRAVE'),
        )
        flash('Pérdida registrada. Pendiente de regularización.')
        return redirect(obtener_url_del_detalle_de_prestamo(identificador))

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def registrar_vencimientos_de_prestamos(self):
        self.servicio.registrar_vencimientos_de_prestamos(g.usuario.id_usuario)
        flash('Vencimientos registrados.')
        return redirect(obtener_url_de_regreso_a_prestamos())
