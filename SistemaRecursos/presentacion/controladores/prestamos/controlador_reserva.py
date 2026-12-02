from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, url_for
from dominio.compartido.validacion import convertir_fecha_local_de_lima_a_utc, validar_entero
from dominio.gestion_prestamos.reserva import AccionReserva, ESTADOS_POR_ACCION, ESTADOS_RESERVA
from presentacion.seguridad import requiere_permiso
from presentacion.formularios import leer_observaciones_de_entrega, recuperar_formulario_tras_error
from presentacion.navegacion import obtener_url_de_regreso_a_reservas


VISTA_RESERVA = 'prestamos/vista_reserva.html'

class ControladorReserva:
    def __init__(self, servicio):
        self.servicio = servicio
        self.blueprint = Blueprint('reservas', __name__, url_prefix='/reservas')
        self.blueprint.context_processor(self._proporcionar_estados_de_reserva)
        self.blueprint.add_url_rule('', 'consultar_reservas', self.consultar_reservas)
        self.blueprint.add_url_rule(
            '/nueva', 'registrar_reserva', self.registrar_reserva, methods=['GET', 'POST']
        )
        self.blueprint.add_url_rule('/participantes', 'buscar_participantes', self.buscar_participantes)
        self.blueprint.add_url_rule(
            '/<int:identificador>', 'consultar_reserva', self.consultar_reserva
        )
        for accion, funcion in (
            ('preparar', self.preparar_reserva),
            ('entregar', self.entregar_reserva),
            ('cancelar', self.cancelar_reserva),
            ('rechazar', self.rechazar_reserva),
            ('expirar', self.expirar_reserva),
        ):
            self.blueprint.add_url_rule(
                '/<int:identificador>/' + accion, accion + '_reserva', funcion, methods=['POST']
            )

    @staticmethod
    def _proporcionar_estados_de_reserva():
        return dict(estados_reserva=ESTADOS_RESERVA, estados_por_accion=ESTADOS_POR_ACCION)

    @requiere_permiso('RESERVAS_PROPIAS_GESTIONAR')
    def buscar_participantes(self):
        return jsonify(self.servicio.buscar_participantes(g.usuario.dni, request.args.get('q', '')))

    @requiere_permiso('RESERVAS_PROPIAS_GESTIONAR', 'PRESTAMOS_GESTIONAR')
    def consultar_reservas(self):
        gestionar = g.usuario.tiene_permiso('PRESTAMOS_GESTIONAR')
        return render_template(
            VISTA_RESERVA,
            modo='lista',
            gestionar=gestionar,
            volver=url_for('reservas.consultar_reservas', **{k: request.args[k] for k in ('q','estado') if k in request.args}),
            reservas=self.servicio.consultar_reservas(
                None if gestionar else g.usuario.dni, request.args
            ),
        )

    @requiere_permiso('RESERVAS_PROPIAS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self: self._mostrar_formulario_reserva())
    def registrar_reserva(self):
        if request.method == 'POST':
            recursos = request.form.getlist('id_recurso')
            cantidades = request.form.getlist('cantidad')
            if not cantidades and len(recursos) == 1:
                cantidades = [1]
            if len(recursos) != len(cantidades):
                raise ValueError('Indica una cantidad para cada recurso.')
            acepta_condiciones = request.form.get('acepta_condiciones') == '1'
            datos = dict(
                recursos=[
                    (validar_entero(recurso, 'Recurso'), validar_entero(cantidad, 'Cantidad'))
                    for recurso, cantidad in zip(recursos, cantidades)
                ],
                participantes=request.form.get('participantes', '').replace(',', ' ').split(),
                tipo_reserva=request.form.get('tipo_reserva', 'INDIVIDUAL'),
                observaciones=request.form.get('observaciones'),
                acepta_condiciones=acepta_condiciones,
                fecha_requerida=convertir_fecha_local_de_lima_a_utc(
                    request.form.get('fecha_requerida'),
                ) if acepta_condiciones else None,
            )
            identificador = self.servicio.registrar_reserva(datos, g.usuario.id_usuario)
            flash('Reserva registrada.')
            volver = obtener_url_de_regreso_a_reservas()
            parametros = dict(volver=volver) if volver != url_for('reservas.consultar_reservas') else {}
            return redirect(url_for('reservas.consultar_reserva', identificador=identificador, **parametros))
        return self._mostrar_formulario_reserva()

    def _mostrar_formulario_reserva(self):
        recursos = request.form.getlist('id_recurso')
        cantidades = request.form.getlist('cantidad')
        lineas = [(recurso, cantidades[i] if i < len(cantidades) else '1')
                  for i, recurso in enumerate(recursos[:100])]
        return render_template(
            VISTA_RESERVA,
            modo='formulario',
            recursos=self.servicio.consultar_recursos_para_reserva(g.usuario.dni),
            lineas=lineas or [(request.args.get('id_recurso', ''), '1')],
            tipo_reserva=request.form.get('tipo_reserva', 'INDIVIDUAL'),
            participantes=request.form.get('participantes', ''),
            volver=obtener_url_de_regreso_a_reservas(),
        )

    @requiere_permiso('RESERVAS_PROPIAS_GESTIONAR', 'PRESTAMOS_GESTIONAR')
    def consultar_reserva(self, identificador):
        gestionar = g.usuario.tiene_permiso('PRESTAMOS_GESTIONAR')
        reserva = self.servicio.consultar_reserva(identificador, g.usuario.dni, gestionar)
        recursos_reservados = {bien['id_recurso'] for bien in reserva['bienes']}
        condiciones = [
            recurso for recurso in self.servicio.consultar_recursos_para_reserva(reserva['dni_persona'])
            if recurso['id_recurso'] in recursos_reservados
        ]
        politicas = {r['id_recurso']: r for r in condiciones}
        recursos = {}
        for bien in reserva['bienes']:
            recurso = recursos.setdefault(bien['id_recurso'], dict(
                id_recurso=bien['id_recurso'], nombre=bien['recurso'], bienes=[],
                politica=politicas.get(bien['id_recurso'], {})))
            recurso['bienes'].append(bien)
            if bien.get('plazo_maximo_aplicado') is not None:
                recurso['politica'] = dict(plazo_maximo=bien['plazo_maximo_aplicado'],
                    unidad_plazo=bien['unidad_plazo_aplicada'], permite_salida=bien['permite_salida_aplicada'])
        return render_template(
            VISTA_RESERVA,
            modo='detalle',
            gestionar=gestionar,
            reserva=reserva,
            condiciones=condiciones,
            recursos_solicitados=list(recursos.values()),
            volver=obtener_url_de_regreso_a_reservas(),
        )

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def preparar_reserva(self, identificador):
        return self._cambiar_estado_y_redirigir(identificador, 'preparar')

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def entregar_reserva(self, identificador):
        return self._cambiar_estado_y_redirigir(identificador, 'entregar')

    @requiere_permiso('RESERVAS_PROPIAS_GESTIONAR', 'PRESTAMOS_GESTIONAR')
    def cancelar_reserva(self, identificador):
        return self._cambiar_estado_y_redirigir(identificador, 'cancelar')

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def rechazar_reserva(self, identificador):
        return self._cambiar_estado_y_redirigir(identificador, 'rechazar')

    @requiere_permiso('PRESTAMOS_GESTIONAR')
    def expirar_reserva(self, identificador):
        return self._cambiar_estado_y_redirigir(identificador, 'expirar')

    @recuperar_formulario_tras_error(
        lambda self, identificador, accion: self.consultar_reserva(identificador)
    )
    def _cambiar_estado_y_redirigir(self, identificador, accion: AccionReserva):
        if accion == 'entregar':
            datos = dict(
                acepta_condiciones=request.form.get('acepta_condiciones') == '1',
                autorizacion=request.form.get('autorizacion'),
                observaciones_por_bien=leer_observaciones_de_entrega(request.form),
            )
        else:
            datos = {'motivo': request.form.get('motivo')}
        prestamo = self.servicio.cambiar_estado_reserva(identificador, accion, datos, g.usuario.id_usuario)
        mensajes = {
            'preparar': 'Reserva preparada.',
            'entregar': 'Préstamo registrado.',
            'cancelar': 'Reserva cancelada.',
            'rechazar': 'Reserva rechazada.',
            'expirar': 'Reserva vencida.',
        }
        flash(mensajes[accion])
        if prestamo:
            return redirect(url_for('prestamos.consultar_prestamo', identificador=prestamo))
        volver = obtener_url_de_regreso_a_reservas()
        parametros = dict(volver=volver) if volver != url_for('reservas.consultar_reservas') else {}
        return redirect(url_for('reservas.consultar_reserva', identificador=identificador, **parametros))
