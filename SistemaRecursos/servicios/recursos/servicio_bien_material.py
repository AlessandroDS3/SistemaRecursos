import json

from dominio.compartido.validacion import Conflicto, NoEncontrado, validar_version_vigente, validar_entero, validar_texto
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_recursos.bien_material import (
    BienMaterial,
    CAMPOS_DESCRIPTIVOS_BIEN,
    EstadoBien,
    estados_disponibles_para_cambio,
    impedimento_para_eliminar_bien,
    validar_cambio_estado_bien_material,
    validar_filtros_inventario,
    calcular_version_bien_material,
)
from dominio.gestion_recursos.contratos_recursos import IRepositorioBienMaterial


class ServicioAplicacionBienMaterial:
    def __init__(self, repositorio: IRepositorioBienMaterial):
        self.repositorio = repositorio

    def consultar_bien_material(self, identificador: int) -> dict:
        fila = self.repositorio.consultar_bien_material(validar_entero(identificador))
        if fila is None:
            raise NoEncontrado('Bien inexistente.')
        return dict(fila, version=calcular_version_bien_material(fila))

    def consultar_bienes_materiales(self, filtros) -> list[dict]:
        return self.repositorio.consultar_bienes_materiales(validar_filtros_inventario(filtros))

    def consultar_detalle_bien_material(self, identificador: int) -> dict:
        bien = self.consultar_bien_material(identificador)
        pendiente = self.repositorio.consultar_prestamo_pendiente(bien['id_bien'], bloquear=False)
        relaciones = self.repositorio.consultar_relaciones_bien_material(
            bien['id_bien'], bloquear=False
        )
        original_pendiente = (
            self.repositorio.consultar_recuperacion_pendiente_del_original(bien['id_bien'])
            if bien['estado'] == 'PERDIDO' else None
        )
        historial = self.consultar_historial_bien_material(bien['id_bien'])
        danio_pendiente = self.repositorio.consultar_danio_pendiente(bien['id_bien'])
        estados = estados_disponibles_para_cambio(
            bien['estado'], prestamo_pendiente=bool(pendiente), original_pendiente=bool(original_pendiente),
            danio_pendiente=bool(danio_pendiente),
        )
        en_mantenimiento = bien['estado'] == EstadoBien.MANTENIMIENTO
        return dict(
            bien=bien,
            historial=historial,
            prestamo_pendiente=pendiente['id_prestamo'] if pendiente else None,
            danio_pendiente=danio_pendiente,
            original_pendiente=original_pendiente,
            permite_prestar=bien['estado'] == EstadoBien.DISPONIBLE and not pendiente,
            permite_mantenimiento=EstadoBien.MANTENIMIENTO in estados,
            estados_cambio_manual=[] if en_mantenimiento else [
                estado for estado in estados if estado != EstadoBien.MANTENIMIENTO
            ],
            estados_recepcion_mantenimiento=estados if en_mantenimiento else [],
            permite_eliminar=impedimento_para_eliminar_bien(bien['estado'], relaciones) is None,
        )

    def consultar_bien_disponible_para_prestamo(self, identificador: int) -> dict:
        bien = self.consultar_bien_material(identificador)
        if bien['estado'] != 'DISPONIBLE':
            raise Conflicto(
                'El bien ya no está disponible para préstamo. Selecciona otro bien.'
            )
        return bien

    def registrar_bien_material(self, datos: dict, id_usuario_operador: int) -> int:
        id_usuario_operador = validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            id_recurso = validar_entero(datos.get('id_recurso'), 'Recurso')
            descriptivos = {campo: datos[campo] for campo in CAMPOS_DESCRIPTIVOS_BIEN if campo in datos}
            bien = BienMaterial.desde_diccionario(descriptivos, id_recurso=id_recurso)
            return operacion.guardar_bien_material(bien)

    def editar_bien_material(self, identificador: int, datos: dict, id_usuario_operador: int) -> int:
        identificador, id_usuario_operador = validar_entero(identificador), validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            previo = operacion.consultar_bien_material(identificador)
            if previo is None:
                raise NoEncontrado('Bien inexistente.')
            version = datos.get('version')
            validar_version_vigente(version, calcular_version_bien_material(previo))
            cambios = {campo: datos[campo] for campo in CAMPOS_DESCRIPTIVOS_BIEN if campo in datos}
            bien = BienMaterial.desde_diccionario(
                previo | cambios,
                id_recurso=previo['id_recurso'],
                id_bien=identificador,
            )
            if bien.numero_serie:
                operacion.bloquear_recursos_para_serie(bien.id_recurso)
            actual = operacion.consultar_bien_material(identificador, bloquear=True)
            if actual is None:
                raise NoEncontrado('Bien inexistente.')
            validar_version_vigente(version, calcular_version_bien_material(actual))
            if bien.codigo_inventario != actual['codigo_inventario'] and (
                actual['estado'] in ('PRESTADO', 'RESERVADO')
                or operacion.consultar_prestamo_pendiente(identificador)
            ):
                raise Conflicto('El código de inventario se conserva mientras el bien tenga un préstamo o una reserva.')
            return operacion.guardar_bien_material(bien)

    def cambiar_estado_bien_material(self, identificador: int, datos: dict, id_usuario_operador: int) -> None:
        identificador, id_usuario_operador = validar_entero(identificador), validar_entero(id_usuario_operador)
        nuevo = datos.get('estado')
        motivo = validar_texto(datos.get('motivo'), 'Motivo', 255, True)
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            bien = operacion.consultar_bien_material(identificador, bloquear=True)
            if bien is None:
                raise NoEncontrado('Bien inexistente.')
            actual, esperado = bien['estado'], datos.get('estado_esperado')
            validar_cambio_estado_bien_material(actual, nuevo, esperado)
            pendiente = operacion.consultar_prestamo_pendiente(bien['id_bien'])
            original_pendiente = (
                not pendiente and actual == EstadoBien.PERDIDO
                and operacion.consultar_recuperacion_pendiente_del_original(identificador, bloquear=True)
            )
            danio_pendiente = (
                not pendiente and not original_pendiente and nuevo == EstadoBien.DISPONIBLE
                and operacion.consultar_danio_pendiente(bien['id_bien'], bloquear=True)
            )
            validar_cambio_estado_bien_material(
                actual, nuevo, esperado, prestamo_pendiente=bool(pendiente),
                original_pendiente=bool(original_pendiente), danio_pendiente=bool(danio_pendiente),
            )
            detalle = None
            if nuevo == 'MANTENIMIENTO':
                entregado_a = validar_texto(datos.get('entregado_a'), 'Entregado a', 120, True)
                detalle = {'entregado_a': entregado_a}
            operacion.cambiar_estado_bien_material(
                bien['id_bien'], bien['estado'], nuevo, motivo, cuenta['dni_persona'], datos=detalle,
            )

    def consultar_historial_bien_material(self, identificador: int) -> list[dict]:
        historial = self.repositorio.consultar_historial_estado('BIEN_MATERIAL', validar_entero(identificador))
        for fila in historial:
            datos = fila.get('datos')
            if isinstance(datos, str):
                datos = json.loads(datos)
            if isinstance(datos, dict) and datos.get('entregado_a'):
                fila['entregado_a'] = datos['entregado_a']
        return historial

    def eliminar_bien_material(self, identificador: int, id_usuario_operador: int) -> None:
        identificador, id_usuario_operador = validar_entero(identificador), validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            bien = operacion.consultar_bien_material(identificador, bloquear=True)
            if bien is None:
                raise NoEncontrado('Bien inexistente.')
            impedimento = impedimento_para_eliminar_bien(bien['estado'])
            if impedimento:
                raise Conflicto(impedimento)
            relaciones = operacion.consultar_relaciones_bien_material(identificador)
            impedimento = impedimento_para_eliminar_bien(bien['estado'], relaciones)
            if impedimento:
                raise Conflicto(impedimento)
            operacion.eliminar_bien_material(identificador)
