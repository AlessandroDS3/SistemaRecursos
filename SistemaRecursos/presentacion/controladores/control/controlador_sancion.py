from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from presentacion.seguridad import requiere_permiso
from presentacion.navegacion import obtener_url_del_detalle_de_prestamo, obtener_url_de_regreso_a_prestamos
from presentacion.formularios import recuperar_formulario_tras_error


RUTA_SANCION = 'sanciones.consultar_sancion'
RUTA_LISTADO = 'sanciones.consultar_sanciones'


def _filtros_sanciones():
    return {campo: request.args[campo] for campo in ('estado', 'q') if campo in request.args}


def _contexto_sancion():
    contexto = _filtros_sanciones()
    if request.values.get('origen') == 'prestamo':
        contexto.update(origen='prestamo', volver=obtener_url_de_regreso_a_prestamos())
    return contexto


def _redirigir_a_sancion(identificador):
    return redirect(url_for(RUTA_SANCION, identificador=identificador, **_contexto_sancion()))

class ControladorSancion:
    def __init__(self, servicio, mostrar_ficha_del_prestamo):
        self.servicio = servicio
        self.mostrar_ficha_del_prestamo = mostrar_ficha_del_prestamo
        self.blueprint = Blueprint('sanciones', __name__, url_prefix='/sanciones')
        self.blueprint.add_url_rule('', 'consultar_sanciones', self.consultar_sanciones)
        self.blueprint.add_url_rule(
            '/<int:identificador>', 'consultar_sancion', self.consultar_sancion
        )
        self.blueprint.add_url_rule(
            '/<int:identificador>/levantar',
            'levantar_sancion',
            self.levantar_sancion,
            methods=['POST'],
        )
        for ruta, nombre, funcion in (
            ('/configuracion', 'guardar_configuracion_sanciones', self.guardar_configuracion_sanciones),
            ('/<int:identificador>/evaluar', 'reevaluar_sancion', self.reevaluar_sancion),
            ('/<int:identificador>/regularizar', 'regularizar_sancion', self.regularizar_sancion),
            ('/<int:identificador>/anular', 'anular_sancion', self.anular_sancion),
            ('/<int:identificador>/recuperar-original', 'registrar_recuperacion_del_bien_original', self.registrar_recuperacion_del_bien_original),
        ):
            self.blueprint.add_url_rule(ruta, nombre, funcion, methods=['POST'])
        self.blueprint.add_url_rule(
            '/prestamos/<int:id_prestamo>/detalles/<int:id_detalle>',
            'evaluar_falta_en_detalle_prestamo', self.evaluar_falta_en_detalle_prestamo, methods=['POST'],
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def consultar_sanciones(self):
        estado = request.args.get('estado') or 'ACTIVA'
        consulta = request.args.get('q', '').strip()
        configuracion, version = (
            self.servicio.consultar_configuracion_sanciones() if g.usuario.rol == 'ADMINISTRADOR' else ({}, '')
        )
        return render_template(
            'control/vista_sancion.html',
            modo='lista',
            sanciones=self.servicio.consultar_sanciones(dict(estado=estado, q=consulta)),
            estado_actual=estado,
            consulta=consulta,
            configuracion=configuracion,
            version_configuracion=version,
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def consultar_sancion(self, identificador):
        sancion = self.servicio.consultar_sancion(identificador, g.usuario)
        contexto_sancion = _contexto_sancion()
        return render_template(
            'control/vista_sancion.html',
            modo='detalle',
            sancion=sancion,
            origen=contexto_sancion.get('origen'),
            contexto_sancion=contexto_sancion,
            filtros_sanciones=_filtros_sanciones(),
            prestamo_url=obtener_url_del_detalle_de_prestamo(sancion['id_prestamo']) + '#devolucion',
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self.consultar_sancion(identificador))
    def levantar_sancion(self, identificador):
        sancion = (
            self.servicio.consultar_sancion(identificador)
            if request.values.get('origen') == 'prestamo'
            else None
        )
        self.servicio.levantar_sancion(
            identificador, request.form.get('justificacion'), g.usuario.id_usuario
        )
        flash('Sanción levantada.')
        if sancion is not None:
            return redirect(obtener_url_del_detalle_de_prestamo(sancion['id_prestamo']) + '#devolucion')
        return _redirigir_a_sancion(identificador)

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self: self.consultar_sanciones(),
        recargar=lambda self: url_for(RUTA_LISTADO, **_filtros_sanciones()),
    )
    def guardar_configuracion_sanciones(self):
        self.servicio.guardar_configuracion_sanciones(
            request.form, request.form.get('version'), g.usuario.id_usuario
        )
        flash('Plazos actualizados.')
        return redirect(url_for(RUTA_LISTADO, **_filtros_sanciones()))

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self.consultar_sancion(identificador))
    def reevaluar_sancion(self, identificador):
        datos = dict(request.form, confirma_danio_atribuible=request.form.get('confirma_danio_atribuible') == '1')
        self.servicio.reevaluar_sancion(identificador, datos, g.usuario.id_usuario)
        flash('Evaluación registrada.')
        return _redirigir_a_sancion(identificador)

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self.consultar_sancion(identificador))
    def regularizar_sancion(self, identificador):
        datos = dict(request.form, acepta_equivalencia=request.form.get('acepta_equivalencia') == '1')
        self.servicio.regularizar_sancion(identificador, datos, g.usuario.id_usuario)
        flash('Regularización aceptada.')
        return _redirigir_a_sancion(identificador)

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, id_prestamo, id_detalle: self.mostrar_ficha_del_prestamo(id_prestamo))
    def evaluar_falta_en_detalle_prestamo(self, id_prestamo, id_detalle):
        datos = dict(request.form, confirma_danio_atribuible=request.form.get('confirma_danio_atribuible') == '1')
        identificador = self.servicio.evaluar_falta_en_detalle_prestamo(
            id_prestamo, id_detalle, datos, g.usuario.id_usuario,
        )
        flash('Sanción registrada.')
        return redirect(url_for(RUTA_SANCION, identificador=identificador, origen='prestamo',
                                volver=obtener_url_de_regreso_a_prestamos()))

    @requiere_permiso('USUARIOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self.consultar_sancion(identificador))
    def anular_sancion(self, identificador):
        self.servicio.anular_sancion(identificador, request.form.get('motivo'), g.usuario.id_usuario)
        flash('Sanción anulada. El préstamo conserva sus pendientes de devolución o regularización.')
        return _redirigir_a_sancion(identificador)

    @requiere_permiso('USUARIOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self.consultar_sancion(identificador))
    def registrar_recuperacion_del_bien_original(self, identificador):
        self.servicio.registrar_recuperacion_del_bien_original(
            identificador, request.form.get('motivo'), g.usuario.id_usuario, entregado_a=request.form.get('entregado_a'),
        )
        flash('Original recuperado y enviado a revisión. El bien de reposición se conserva.')
        return _redirigir_a_sancion(identificador)
