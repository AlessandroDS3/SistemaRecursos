import json

from dominio.compartido.validacion import NoEncontrado
from dominio.compartido.validacion import Conflicto, validar_version_vigente, validar_entero, validar_texto
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_recursos.bien_material import (
    BienMaterial,
    CAMPOS_DESCRIPTIVOS_BIEN,
    ESTADOS_MANUALES,
    ESTADOS_ENVIO_MANTENIMIENTO,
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
        return dict(
            bien=bien,
            historial=self.consultar_historial_bien_material(bien['id_bien']),
            prestamo_pendiente=pendiente['id_prestamo'] if pendiente else None,
            danio_pendiente=self.repositorio.consultar_danio_pendiente(bien['id_bien']),
            original_pendiente=original_pendiente,
            permite_mantenimiento=not pendiente and bien['estado'] in ESTADOS_ENVIO_MANTENIMIENTO,
            permite_cambio_manual=bien['estado'] in ESTADOS_MANUALES
            and not pendiente and not original_pendiente
            and bien['estado'] != 'MANTENIMIENTO',
            permite_eliminar=bien['estado'] == 'DISPONIBLE' and not any(relaciones.values()),
        )

    def consultar_bien_disponible_para_prestamo(self, identificador: int) -> dict:
        bien = self.consultar_bien_material(identificador)
        if bien['estado'] != 'DISPONIBLE':
            raise Conflicto(
                'El bien ya no está disponible para préstamo. Selecciona otro bien.'
            )
        return bien

    def registrar_bien_material(self, datos: dict, id_usuario_operador: int) -> int:
        return self._validar_y_guardar_bien_material(datos, id_usuario_operador)

    def editar_bien_material(self, identificador: int, datos: dict, id_usuario_operador: int) -> int:
        return self._validar_y_guardar_bien_material(datos, id_usuario_operador, validar_entero(identificador))

    def _validar_y_guardar_bien_material(
        self, datos: dict, id_usuario_operador: int, identificador: int | None = None
    ) -> int:
        id_usuario_operador = validar_entero(id_usuario_operador)
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(id_usuario_operador), 'RECURSOS_GESTIONAR')
            actual = (
                operacion.consultar_bien_material(identificador, bloquear=True)
                if identificador is not None
                else None
            )
            if identificador is not None and actual is None:
                raise NoEncontrado('Bien inexistente.')
            if actual is not None:
                validar_version_vigente(datos.get('version'), calcular_version_bien_material(actual))
            valores = dict(actual or {})
            valores.update({campo: datos[campo] for campo in CAMPOS_DESCRIPTIVOS_BIEN if campo in datos})
            id_recurso = (
                actual['id_recurso'] if actual else validar_entero(datos.get('id_recurso'), 'Recurso')
            )
            bien = BienMaterial.desde_diccionario(
                valores,
                id_recurso=id_recurso,
                id_bien=identificador,
            )
            if actual and bien.codigo_inventario != actual['codigo_inventario'] and (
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
            validar_cambio_estado_bien_material(bien['estado'], nuevo, datos.get('estado_esperado'))
            if operacion.consultar_prestamo_pendiente(bien['id_bien']):
                raise Conflicto('El bien tiene una entrega pendiente.')
            if bien['estado'] == 'PERDIDO' and operacion.consultar_recuperacion_pendiente_del_original(
                identificador, bloquear=True,
            ):
                raise Conflicto('Registra la recuperación del original repuesto en la ficha de la sanción.')
            if nuevo == 'DISPONIBLE' and operacion.consultar_danio_pendiente(
                bien['id_bien'], bloquear=True
            ):
                raise Conflicto('Acepta la reparación en la ficha de la sanción.')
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
            if bien['estado'] != 'DISPONIBLE':
                raise Conflicto('Solo puedes eliminar un bien disponible.')
            relaciones = operacion.consultar_relaciones_bien_material(identificador)
            if relaciones['prestamos']:
                raise Conflicto('No puedes eliminar el bien porque tiene préstamos registrados.')
            if relaciones['reservas']:
                raise Conflicto('No puedes eliminar el bien porque tiene solicitudes o reservas.')
            if relaciones['historial']:
                raise Conflicto('No puedes eliminar el bien porque tiene historial de estados.')
            operacion.eliminar_bien_material(identificador)
