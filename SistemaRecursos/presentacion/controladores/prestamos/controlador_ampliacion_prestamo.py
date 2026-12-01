from datetime import datetime, timezone
from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, url_for
from dominio.compartido.validacion import Conflicto, NoEncontrado, normalizar_fecha_hora_utc, validar_entero
from presentacion.seguridad import requiere_permiso
from presentacion.navegacion import obtener_url_del_detalle_de_prestamo
from presentacion.formularios import recuperar_formulario_tras_error


def _prestamo_de_regreso():
    ruta, _, identificador = request.form.get('volver', '').rpartition('/')
    ruta_de_ficha, _, _ = url_for('prestamos.consultar_prestamo', identificador=0).rpartition('/')
    if ruta != ruta_de_ficha:
        return None
    try:
        return validar_entero(identificador)
    except ValueError:
        return None


class ControladorAmpliacionPrestamo:
    def __init__(self, servicio, mostrar_ficha_del_prestamo):
        self.servicio = servicio
        self.mostrar_ficha_del_prestamo = mostrar_ficha_del_prestamo
        self.blueprint = Blueprint('ampliaciones', __name__)
        self.blueprint.add_url_rule(
            '/prestamos/<int:identificador>/detalles/<int:id_detalle>/ampliacion-previa',
            'previsualizar_ampliacion_prestamo',
            self.previsualizar_ampliacion_prestamo,
        )
        self.blueprint.add_url_rule(
            '/prestamos/<int:identificador>/detalles/<int:id_detalle>/ampliar',
            'ampliar_prestamo',
            self.ampliar_prestamo,
            methods=['POST'],
        )
        self.blueprint.add_url_rule(
            '/prestamos/<int:identificador>/detalles/<int:id_detalle>/solicitar-ampliacion',
            'solicitar_ampliacion',
            self.solicitar_ampliacion,
            methods=['POST'],
        )
        self.blueprint.add_url_rule(
            '/ampliaciones/solicitudes', 'consultar_solicitudes_ampliacion', self.consultar_solicitudes_ampliacion
        )
        self.blueprint.add_url_rule(
            '/ampliaciones/solicitudes/<int:identificador>/aprobar',
            'aprobar_solicitud_ampliacion',
            self.aprobar_solicitud_ampliacion,
            methods=['POST'],
        )
        self.blueprint.add_url_rule(
            '/ampliaciones/solicitudes/<int:identificador>/rechazar',
            'rechazar_solicitud_ampliacion',
            self.rechazar_solicitud_ampliacion,
            methods=['POST'],
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR', 'PRESTAMOS_PROPIOS_CONSULTAR')
    def previsualizar_ampliacion_prestamo(self, identificador, id_detalle):
        try:
            es_solicitud = request.args.get('solicitud') == '1'
            if request.args.get('condiciones') == '1':
                return jsonify(self.servicio.consultar_condiciones_ampliacion(
                    identificador, id_detalle, {'es_solicitud': es_solicitud}, g.usuario.id_usuario,
                ))
            fecha_anterior = request.args.get('fecha_limite_anterior')
            nueva = self.servicio.previsualizar_ampliacion_prestamo(
                identificador, id_detalle, dict(
                    es_solicitud=es_solicitud, cantidad=request.args.get('cantidad'), unidad=request.args.get('unidad'),
                    fecha_limite_anterior=normalizar_fecha_hora_utc(fecha_anterior) if fecha_anterior is not None else None,
                ), g.usuario.id_usuario,
            )
        except NoEncontrado as error:
            return jsonify(error=str(error)), 404
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 409 if isinstance(error, Conflicto) else 400
        return jsonify(fecha_limite_nueva=nueva.replace(tzinfo=timezone.utc).isoformat())

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, identificador, id_detalle: self.mostrar_ficha_del_prestamo(identificador)
    )
    def ampliar_prestamo(self, identificador, id_detalle):
        fecha_anterior = request.form.get('fecha_limite_anterior')
        self.servicio.ampliar_prestamo(
            identificador, id_detalle, dict(
                cantidad=request.form.get('cantidad'), unidad=request.form.get('unidad'),
                motivo=request.form.get('motivo'),
                fecha_limite_anterior=normalizar_fecha_hora_utc(fecha_anterior) if fecha_anterior is not None else None,
            ), g.usuario.id_usuario,
        )
        flash('Plazo ampliado.')
        return redirect(obtener_url_del_detalle_de_prestamo(identificador))

    @requiere_permiso('PRESTAMOS_PROPIOS_CONSULTAR')
    @recuperar_formulario_tras_error(
        lambda self, identificador, id_detalle: self.mostrar_ficha_del_prestamo(identificador, vista_propia=True)
    )
    def solicitar_ampliacion(self, identificador, id_detalle):
        self.servicio.solicitar_ampliacion(
            identificador, id_detalle, request.form.to_dict(), g.usuario.id_usuario
        )
        flash('Solicitud enviada. El encargado la revisará.')
        return redirect(obtener_url_del_detalle_de_prestamo(identificador))

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def consultar_solicitudes_ampliacion(self):
        estado = request.form.get('estado_lista', request.args.get('estado', 'PENDIENTE'))
        if estado not in ('PENDIENTE', 'APROBADA', 'RECHAZADA', ''):
            estado = 'PENDIENTE'
        return render_template(
            'prestamos/vista_solicitudes_ampliacion.html',
            solicitudes=self.servicio.consultar_solicitudes_ampliacion(estado, dni_operador=g.usuario.dni),
            estado=estado,
            ahora=datetime.now(timezone.utc).replace(tzinfo=None),
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self._mostrar_origen_de_la_solicitud())
    def aprobar_solicitud_ampliacion(self, identificador):
        self.servicio.aprobar_solicitud_ampliacion(
            identificador, request.form.to_dict(), g.usuario.id_usuario
        )
        flash('Solicitud aprobada; la fecha límite de devolución se actualizó.')
        return self._redirigir_al_origen_de_la_solicitud()

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self._mostrar_origen_de_la_solicitud())
    def rechazar_solicitud_ampliacion(self, identificador):
        self.servicio.rechazar_solicitud_ampliacion(
            identificador, request.form.to_dict(), g.usuario.id_usuario
        )
        flash('Solicitud rechazada.')
        return self._redirigir_al_origen_de_la_solicitud()

    def _mostrar_origen_de_la_solicitud(self):
        prestamo = _prestamo_de_regreso()
        if prestamo:
            return self.mostrar_ficha_del_prestamo(prestamo)
        return self.consultar_solicitudes_ampliacion()

    def _redirigir_al_origen_de_la_solicitud(self):
        prestamo = _prestamo_de_regreso()
        if prestamo:
            return redirect(url_for('prestamos.consultar_prestamo', identificador=prestamo))
        estado = request.form.get('estado_lista', 'PENDIENTE')
        if estado not in ('PENDIENTE', 'APROBADA', 'RECHAZADA', ''):
            estado = 'PENDIENTE'
        return redirect(url_for('ampliaciones.consultar_solicitudes_ampliacion', estado=estado))
