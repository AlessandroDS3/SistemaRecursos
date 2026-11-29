from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from dominio.gestion_recursos.bien_material import ESTADOS_BIEN
from presentacion.seguridad import requiere_permiso
from presentacion.formularios import recuperar_formulario_tras_error


VISTA_RECURSO = 'recursos/vista_recurso.html'
RUTA_ADMINISTRACION_RECURSOS = 'recursos.consultar_administracion_recursos'

class ControladorRecurso:
    def __init__(self, servicio, bienes, politicas):
        self.servicio, self.bienes, self.politicas = servicio, bienes, politicas
        self.blueprint = Blueprint('recursos', __name__, url_prefix='/recursos')
        for ruta, nombre, funcion, metodos in (
            ('', 'consultar_recursos', self.consultar_recursos, ['GET']),
            (
                '/administracion',
                'consultar_administracion_recursos',
                self.consultar_administracion_recursos,
                ['GET'],
            ),
            (
                '/nuevo',
                'registrar_recurso',
                self.registrar_recurso,
                ['GET', 'POST'],
            ),
            ('/<int:identificador>', 'consultar_recurso', self.consultar_recurso, ['GET']),
            (
                '/<int:identificador>/editar',
                'editar_recurso',
                self.editar_recurso,
                ['GET', 'POST'],
            ),
            ('/<int:identificador>/eliminar', 'eliminar_recurso', self.eliminar_recurso, ['POST']),
            ('/categorias', 'consultar_categorias', self.consultar_categorias, ['GET']),
            ('/categorias', 'registrar_o_editar_categoria', self.registrar_o_editar_categoria, ['POST']),
            (
                '/categorias/<int:identificador>/eliminar',
                'eliminar_categoria',
                self.eliminar_categoria,
                ['POST'],
            ),
        ):
            self.blueprint.add_url_rule(ruta, nombre, funcion, methods=metodos)

    @requiere_permiso('CATALOGO_CONSULTAR', 'RECURSOS_GESTIONAR')
    def consultar_recursos(self):
        return render_template(
            VISTA_RECURSO,
            modo='lista',
            recursos=self.servicio.consultar_recursos(request.args),
            categorias=self.servicio.consultar_categorias(),
        )

    @requiere_permiso('CATALOGO_CONSULTAR', 'RECURSOS_GESTIONAR')
    def consultar_recurso(self, identificador):
        recurso = self.servicio.consultar_recurso(identificador)
        bienes = self.bienes.consultar_bienes_materiales({'id_recurso': identificador})
        return render_template(
            VISTA_RECURSO,
            modo='detalle',
            recurso=recurso,
            continuar_registro=session.pop('recurso_recien_registrado', None) == identificador,
            categoria=self.servicio.consultar_categoria(recurso['id_categoria']),
            bienes=bienes,
            disponibles=sum(b['estado'] == 'DISPONIBLE' for b in bienes),
            politicas=[
                p
                for p in self.politicas.consultar_politicas_prestamo()
                if p['id_categoria'] == recurso['id_categoria']
            ],
        )

    @requiere_permiso('RECURSOS_GESTIONAR')
    def consultar_administracion_recursos(self):
        resultado = self.servicio.consultar_administracion_recursos(request.args)
        recien_registrado = session.pop('recurso_recien_registrado', None)
        return render_template(
            'recursos/vista_administracion_recursos.html',
            **resultado,
            estados=ESTADOS_BIEN,
            recurso_continuacion=(
                self.servicio.consultar_recurso(recien_registrado) if recien_registrado else None
            ),
        )

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self: self.consultar_administracion_recursos()
        if request.form.get('_formulario') == 'registro-recurso'
        else self._mostrar_formulario_recurso()
    )
    def registrar_recurso(self):
        if request.method == 'POST':
            id_recurso_guardado = self.servicio.registrar_recurso(
                request.form.to_dict(), g.usuario.id_usuario
            )
            session['recurso_recien_registrado'] = id_recurso_guardado
            return self._redirigir_recurso_guardado(id_recurso_guardado)
        return self._mostrar_formulario_recurso()

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, identificador: self._mostrar_formulario_recurso(identificador),
        recargar=lambda self, identificador: url_for(
            'recursos.editar_recurso', identificador=identificador, volver=request.form.get('volver'),
        ),
    )
    def editar_recurso(self, identificador):
        if request.method == 'POST':
            id_recurso_guardado = self.servicio.editar_recurso(
                identificador, request.form.to_dict(), g.usuario.id_usuario
            )
            return self._redirigir_recurso_guardado(id_recurso_guardado)
        return self._mostrar_formulario_recurso(identificador)

    def _redirigir_recurso_guardado(self, identificador):
        flash('Recurso guardado.')
        if request.form.get('volver') == 'administracion':
            return redirect(url_for(RUTA_ADMINISTRACION_RECURSOS))
        return redirect(url_for('recursos.consultar_recurso', identificador=identificador))

    def _mostrar_formulario_recurso(self, identificador=None):
        recurso = (
            self.servicio.consultar_recurso(identificador) if identificador is not None else {}
        )
        return render_template(
            VISTA_RECURSO,
            modo='formulario',
            recurso=recurso,
            categorias=self.servicio.consultar_categorias(),
            volver=(
                request.values.get('volver')
                if request.values.get('volver') in ('administracion', 'catalogo')
                else ''
            ),
        )

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, identificador: self.consultar_administracion_recursos()
        if request.form.get('volver') == 'administracion'
        else self.consultar_recurso(identificador)
    )
    def eliminar_recurso(self, identificador):
        self.servicio.eliminar_recurso(identificador, g.usuario.id_usuario)
        flash('Recurso eliminado.')
        if request.form.get('volver') == 'administracion':
            return redirect(url_for(RUTA_ADMINISTRACION_RECURSOS))
        return redirect(url_for('recursos.consultar_recursos'))

    @requiere_permiso('RECURSOS_GESTIONAR')
    def consultar_categorias(self):
        return self._mostrar_listado_de_categorias()

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self: self._mostrar_listado_de_categorias(),
        recargar=lambda self: self._url_de_categorias(),
    )
    def registrar_o_editar_categoria(self):
        datos = request.form.to_dict()
        identificador = datos.get('id_categoria')
        actor = g.usuario.id_usuario
        if identificador:
            self.servicio.editar_categoria(identificador, datos, actor)
        else:
            self.servicio.registrar_categoria(datos, actor)
        flash('Categoría guardada.')
        return redirect(self._url_de_categorias())

    def _mostrar_listado_de_categorias(self):
        if request.form.get('volver') == 'administracion':
            return render_template(
                'recursos/vista_administracion_recursos.html',
                **self.servicio.consultar_administracion_recursos({}),
                estados=ESTADOS_BIEN,
                vista_categorias_forzada=True,
            )
        return render_template(
            VISTA_RECURSO, modo='categorias', categorias=self.servicio.consultar_categorias()
        )

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(lambda self, identificador: self._mostrar_listado_de_categorias())
    def eliminar_categoria(self, identificador):
        self.servicio.eliminar_categoria(identificador, g.usuario.id_usuario)
        return redirect(self._url_de_categorias())

    @staticmethod
    def _url_de_categorias():
        if request.form.get('volver') == 'administracion':
            return url_for(
                RUTA_ADMINISTRACION_RECURSOS, vista='categorias', _anchor='categorias',
            )
        return url_for('recursos.consultar_categorias')
