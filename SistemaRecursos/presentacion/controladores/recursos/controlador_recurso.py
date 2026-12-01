from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from dominio.gestion_recursos.bien_material import CAMPOS_DESCRIPTIVOS_BIEN, ESTADOS_BIEN
from dominio.gestion_recursos.recurso import CAMPOS_RECURSO
from dominio.gestion_personas_usuarios.persona import TIPOS_PERSONA
from presentacion.seguridad import requiere_permiso
from presentacion.formularios import leer_filtros_inventario, recuperar_formulario_tras_error
from presentacion.navegacion_inventario import retorno_administracion


VISTA_RECURSO = 'recursos/vista_recurso.html'
RUTA_ADMINISTRACION_RECURSOS = 'recursos.consultar_administracion_recursos'

class ControladorRecurso:
    def __init__(self, servicio, bienes, politicas, personas, prestamos):
        self.servicio, self.bienes, self.politicas = servicio, bienes, politicas
        self.personas, self.prestamos = personas, prestamos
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
            ('/categorias', 'guardar_categoria', self.guardar_categoria, ['POST']),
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
        filtros = leer_filtros_inventario(request.args)
        return render_template(
            VISTA_RECURSO,
            modo='lista',
            recursos=self.servicio.consultar_recursos(filtros),
            categorias=self.servicio.consultar_categorias(),
            solo_disponibles=filtros['solo_disponibles'],
        )

    @requiere_permiso('CATALOGO_CONSULTAR', 'RECURSOS_GESTIONAR')
    def consultar_recurso(self, identificador):
        recurso = self.servicio.consultar_recurso(identificador)
        bienes = self.bienes.consultar_bienes_materiales({'id_recurso': identificador})
        politicas_por_tipo = {
            p['tipo_persona']: p for p in self.politicas.consultar_politicas_prestamo()
            if p['id_categoria'] == recurso['id_categoria']
        }
        politica_usuario = None
        if not g.usuario.tiene_permiso('PRESTAMOS_GESTIONAR'):
            persona, _ = self.personas.consultar_persona(g.usuario.dni)
            politica_usuario = politicas_por_tipo.get(persona.tipo.value)
        prestamos_recientes = []
        # Los nombres de quienes reciben los bienes solo se consultan para quien gestiona préstamos.
        if bienes and g.usuario.tiene_permiso('PRESTAMOS_GESTIONAR'):
            prestamos_recientes = self.prestamos.consultar_prestamos_recientes_del_recurso(identificador)
        return render_template(
            VISTA_RECURSO,
            modo='detalle',
            recurso=recurso,
            continuar_registro=session.pop('recurso_recien_registrado', None) == identificador,
            categoria=self.servicio.consultar_categoria(recurso['id_categoria']),
            bienes=bienes,
            disponibles=sum(b['estado'] == 'DISPONIBLE' for b in bienes),
            politicas_por_tipo=politicas_por_tipo,
            politica_usuario=politica_usuario,
            prestamos_recientes=prestamos_recientes,
            tipos_persona=TIPOS_PERSONA,
        )

    @requiere_permiso('RECURSOS_GESTIONAR')
    def consultar_administracion_recursos(self):
        resultado = self.servicio.consultar_administracion_recursos(leer_filtros_inventario(request.args))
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
            formulario = request.form
            datos_recurso = {campo: formulario[campo] for campo in CAMPOS_RECURSO if campo in formulario}
            datos_bien = {campo: formulario[campo] for campo in CAMPOS_DESCRIPTIVOS_BIEN if campo in formulario}
            g.agregar_primer_bien = formulario.get('agregar_primer_bien') == '1' or (
                formulario.get('_primer_bien_opcional') != '1'
                and any(valor.strip() for valor in datos_bien.values())
            )
            id_recurso_guardado = self.servicio.registrar_recurso(
                datos_recurso, g.usuario.id_usuario,
                datos_primer_bien=datos_bien if g.agregar_primer_bien else None,
            )
            session['recurso_recien_registrado'] = id_recurso_guardado
            return self._redirigir_recurso_guardado(id_recurso_guardado)
        return self._mostrar_formulario_recurso()

    @requiere_permiso('RECURSOS_GESTIONAR')
    @recuperar_formulario_tras_error(
        lambda self, identificador: self._mostrar_formulario_recurso(identificador),
        recargar=lambda self, identificador: url_for(
            'recursos.editar_recurso', identificador=identificador, volver=request.form.get('volver'),
            retorno=retorno_administracion() or None,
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
        if retorno_administracion():
            return redirect(retorno_administracion())
        if request.form.get('volver') == 'administracion':
            return redirect(url_for(RUTA_ADMINISTRACION_RECURSOS))
        return redirect(url_for('recursos.consultar_recurso', identificador=identificador))

    def _mostrar_formulario_recurso(self, identificador=None):
        recurso = (
            self.servicio.consultar_recurso(identificador) if identificador is not None else {}
        )
        return render_template(
            ('recursos/parciales/editar_recurso.html'
             if identificador is not None and request.headers.get('X-Inventario-Dialogo') == '1' else VISTA_RECURSO),
            modo='formulario',
            recurso=recurso,
            categorias=self.servicio.consultar_categorias(),
            retorno=retorno_administracion(),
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
    def guardar_categoria(self):
        datos = request.form.to_dict()
        self.servicio.guardar_categoria(
            datos, g.usuario.id_usuario, identificador=datos.get('id_categoria') or None,
        )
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
