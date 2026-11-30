from dominio.compartido.validacion import (
    Conflicto,
    NoEncontrado,
    validar_version_vigente,
    validar_entero,
)
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_recursos.contratos_recursos import IRepositorioRecurso
from dominio.gestion_recursos.recurso import (
    CAMPOS_RECURSO,
    CategoriaRecurso,
    Recurso,
    calcular_version_categoria,
    calcular_version_recurso,
)
from dominio.gestion_recursos.bien_material import BienMaterial, CAMPOS_DESCRIPTIVOS_BIEN, validar_filtros_inventario


class ServicioAplicacionRecurso:
    def __init__(self, repositorio: IRepositorioRecurso):
        self.repositorio = repositorio

    def consultar_recursos(self, filtros) -> list[dict]:
        return self.repositorio.consultar_recursos(validar_filtros_inventario(filtros))

    def consultar_administracion_recursos(self, filtros) -> dict:
        filtros = validar_filtros_inventario(filtros)
        recursos = self.repositorio.consultar_recursos(filtros, contar_bienes=False)
        bienes = self.repositorio.consultar_bienes_materiales(filtros)
        por_recurso: dict[int, list[dict]] = {}
        for bien in bienes:
            por_recurso.setdefault(bien['id_recurso'], []).append(bien)
        grupos = [
            dict(recurso=recurso, bienes=por_recurso.get(recurso['id_recurso'], []))
            for recurso in recursos
        ]
        visibles = [bien for grupo in grupos for bien in grupo['bienes']]
        return dict(
            grupos=grupos,
            categorias=self.consultar_categorias(),
            resumen=dict(
                recursos=len(grupos),
                bienes=len(visibles),
                disponibles=sum(bien['estado'] == 'DISPONIBLE' for bien in visibles),
            ),
        )

    def contar_bienes_disponibles(self) -> int:
        return self.repositorio.contar_bienes_disponibles()

    def consultar_recurso(self, identificador: int) -> dict:
        fila = self.repositorio.consultar_recurso(validar_entero(identificador))
        if fila is None:
            raise NoEncontrado('Recurso inexistente.')
        return dict(fila, version=calcular_version_recurso(fila))

    def registrar_recurso(self, datos: dict, id_usuario_operador: int) -> int:
        return self._validar_y_guardar_recurso(datos, id_usuario_operador)

    def editar_recurso(self, identificador: int, datos: dict, id_usuario_operador: int) -> int:
        return self._validar_y_guardar_recurso(datos, id_usuario_operador, validar_entero(identificador))

    def _validar_y_guardar_recurso(self, datos: dict, id_usuario_operador: int, identificador: int | None = None) -> int:
        id_usuario_operador = validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            actual = None
            if identificador is not None:
                actual = operacion.consultar_recurso(identificador, bloquear=True)
                if actual is None:
                    raise NoEncontrado('Recurso inexistente.')
                validar_version_vigente(datos.get('version'), calcular_version_recurso(actual))
            valores = dict(actual or {})
            valores.update(datos)
            campos_recurso: dict = {campo: valores.get(campo) for campo in CAMPOS_RECURSO}
            recurso = Recurso(**campos_recurso, id_recurso=identificador)
            if operacion.consultar_categoria(recurso.id_categoria) is None:
                raise ValueError('Categoría inexistente.')
            if actual and recurso.id_categoria != actual['id_categoria'] and (
                operacion.existe_prestamo_pendiente_del_recurso(identificador)
            ):
                raise Conflicto('El recurso conserva su categoría mientras tenga bienes pendientes de devolución o regularización.')
            id_recurso_guardado = operacion.guardar_recurso(recurso)
            if identificador is None and (
                datos.get('_primer_bien_opcional') != '1' or datos.get('agregar_primer_bien') == '1'
            ):
                descriptivos = {campo: datos[campo] for campo in CAMPOS_DESCRIPTIVOS_BIEN if campo in datos}
                if datos.get('agregar_primer_bien') == '1' or any(
                    str(valor).strip() for valor in descriptivos.values() if valor is not None
                ):
                    bien = BienMaterial.desde_diccionario(descriptivos, id_recurso=id_recurso_guardado)
                    operacion.guardar_bien_material(bien)
        return id_recurso_guardado

    def eliminar_recurso(self, identificador: int, id_usuario_operador: int) -> None:
        identificador, id_usuario_operador = validar_entero(identificador), validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            if operacion.consultar_recurso(identificador, bloquear=True) is None:
                raise NoEncontrado('Recurso inexistente.')
            relaciones = operacion.consultar_relaciones_recurso(identificador)
            if relaciones['bienes']:
                raise Conflicto('No puedes eliminar el recurso porque tiene bienes registrados.')
            if relaciones['reservas']:
                raise Conflicto(
                    'No puedes eliminar el recurso porque tiene solicitudes o reservas.'
                )
            operacion.eliminar_recurso(identificador)

    def consultar_categorias(self) -> list[dict]:
        return [
            dict(fila, version=calcular_version_categoria(fila))
            for fila in self.repositorio.consultar_categorias()
        ]

    def consultar_categoria(self, identificador: int) -> dict:
        fila = self.repositorio.consultar_categoria(validar_entero(identificador))
        if fila is None:
            raise NoEncontrado('Categoría inexistente.')
        return dict(fila, version=calcular_version_categoria(fila))

    def registrar_categoria(self, datos: dict, id_usuario_operador: int) -> int:
        return self._validar_y_guardar_categoria(datos, id_usuario_operador)

    def editar_categoria(self, identificador: int, datos: dict, id_usuario_operador: int) -> int:
        return self._validar_y_guardar_categoria(datos, id_usuario_operador, validar_entero(identificador))

    def _validar_y_guardar_categoria(self, datos: dict, id_usuario_operador: int, identificador: int | None = None) -> int:
        id_usuario_operador = validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            actual = None
            if identificador is not None:
                actual = operacion.consultar_categoria(identificador, bloquear=True)
                if actual is None:
                    raise NoEncontrado('Categoría inexistente.')
                validar_version_vigente(datos.get('version'), calcular_version_categoria(actual))
            valores = dict(actual or {})
            valores.update(datos)
            categoria = CategoriaRecurso(
                nombre=valores.get('nombre'), descripcion=valores.get('descripcion'), id_categoria=identificador,
            )
            return operacion.guardar_categoria(categoria.nombre, categoria.descripcion or '', categoria.id_categoria)

    def eliminar_categoria(self, identificador: int, id_usuario_operador: int) -> None:
        identificador, id_usuario_operador = validar_entero(identificador), validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            if operacion.consultar_categoria(identificador, bloquear=True) is None:
                raise NoEncontrado('Categoría inexistente.')
            relaciones = operacion.consultar_relaciones_categoria(identificador)
            if relaciones['recursos']:
                raise Conflicto(
                    'No puedes eliminar la categoría porque tiene recursos registrados.'
                )
            if relaciones['politicas']:
                raise Conflicto(
                    'No puedes eliminar la categoría porque tiene políticas de préstamo.'
                )
            operacion.eliminar_categoria(identificador)
