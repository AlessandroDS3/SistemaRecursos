from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from dominio.gestion_recursos.bien_material import ESTADOS_BIEN, ESTADOS_MANUALES
from presentacion.seguridad import requiere_permiso
from presentacion.formularios import recuperar_formulario_tras_error
from presentacion.navegacion_inventario import retorno_administracion
from datetime import datetime
from dominio.compartido.validacion import LIMA


VISTA_BIEN_MATERIAL = 'recursos/vista_bien_material.html'
RUTA_BIEN_MATERIAL = 'bienes.consultar_bien_material'

class ControladorBienMaterial:
    def __init__(self, servicio, recursos):
        self.servicio, self.recursos = servicio, recursos
        self.blueprint = Blueprint('bienes', __name__, url_prefix='/bienes')
        for ruta, nombre, funcion, metodos in (
            ('', 'consultar_bienes_materiales', self.consultar_bienes_materiales, ['GET']),
            (
                '/nuevo',
                'registrar_bien_material',
                self.registrar_bien_material,
                ['GET', 'POST'],
            ),
            (
                '/<int:identificador>',
                'consultar_bien_material',
                self.consultar_bien_material,
                ['GET'],
            ),
            (
                '/<int:identificador>/editar',
                'editar_bien_material',
                self.editar_bien_material,
                ['GET', 'POST'],
            ),
            (
                '/<int:identificador>/estado',
                'cambiar_estado_bien_material',
                self.cambiar_estado_bien_material,
                ['POST'],
            ),
            (
                '/<int:identificador>/eliminar',
                'eliminar_bien_material',
                self.eliminar_bien_material,
                ['POST'],
            ),
        ):
            self.blueprint.add_url_rule(ruta, nombre, funcion, methods=metodos)

    @requiere_permiso('RECURSOS_GESTIONAR', 'PRESTAMOS_GESTIONAR')
    def consultar_bienes_materiales(self):
        return render_template(
            VISTA_BIEN_MATERIAL,
            modo='lista',
            bienes=self.servicio.consultar_bienes_materiales(request.args),
            estados=ESTADOS_BIEN,
        )

    @requiere_permiso('RECURSOS_GESTIONAR', 'PRESTAMOS_GESTIONAR')
    def consultar_bien_material(self, identificador):
        return render_template(
            VISTA_BIEN_MATERIAL,
            modo='detalle',
            **self.servicio.consultar_detalle_bien_material(identificador),
            continuar_registro=session.pop('bien_recien_registrado', None) == identificador,
            estados=ESTADOS_MANUALES,
        )

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self: self._mostrar_formulario_bien_material())
    def registrar_bien_material(self):
        if request.method == 'POST':
            id_bien_guardado = self.servicio.registrar_bien_material(
                request.form.to_dict(), g.usuario.id_usuario
            )
            flash('Bien registrado.')
            session['bien_recien_registrado'] = id_bien_guardado
            return redirect(
                url_for(RUTA_BIEN_MATERIAL, identificador=id_bien_guardado)
            )
        return self._mostrar_formulario_bien_material()

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, identificador: self._mostrar_formulario_bien_material(identificador),
        recargar=lambda self, identificador: url_for('bienes.editar_bien_material', identificador=identificador,
                                                   retorno=retorno_administracion() or None),
    )
    def editar_bien_material(self, identificador):
        if request.method == 'POST':
            id_bien_guardado = self.servicio.editar_bien_material(
                identificador, request.form.to_dict(), g.usuario.id_usuario
            )
            flash('Bien actualizado.')
            if retorno_administracion():
                return redirect(retorno_administracion())
            return redirect(
                url_for(RUTA_BIEN_MATERIAL, identificador=id_bien_guardado)
            )
        return self._mostrar_formulario_bien_material(identificador)

    def _mostrar_formulario_bien_material(self, identificador=None):
        bien = self.servicio.consultar_bien_material(identificador) if identificador else {}
        if identificador is None and request.values.get('id_recurso'):
            if request.method == 'GET':
                bien['id_recurso'] = self.recursos.consultar_recurso(request.values['id_recurso'])[
                    'id_recurso'
                ]
            else:
                bien['id_recurso'] = request.form.get('id_recurso')
        return render_template(
            ('recursos/parciales/editar_bien.html'
             if identificador and request.headers.get('X-Inventario-Dialogo') == '1' else VISTA_BIEN_MATERIAL),
            modo='formulario',
            bien=bien,
            retorno=retorno_administracion(),
            hoy=datetime.now(LIMA).date().isoformat(),
            recursos=self.recursos.consultar_recursos({}) if identificador is None else [],
        )

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self.consultar_bien_material(identificador))
    def cambiar_estado_bien_material(self, identificador):
        self.servicio.cambiar_estado_bien_material(
            identificador, request.form.to_dict(), g.usuario.id_usuario
        )
        flash('Estado actualizado.')
        return redirect(url_for(RUTA_BIEN_MATERIAL, identificador=identificador))

    @requiere_permiso('RECURSOS_GESTIONAR')
    def eliminar_bien_material(self, identificador):
        self.servicio.eliminar_bien_material(identificador, g.usuario.id_usuario)
        return redirect(url_for('bienes.consultar_bienes_materiales'))
