from dataclasses import asdict
from dominio.compartido.validacion import Conflicto, NoEncontrado
from dominio.compartido.validacion import validar_version_vigente, validar_entero, calcular_version_de_registro
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_personas_usuarios.persona import TIPOS_PERSONA
from dominio.gestion_control.contratos_control import IRepositorioPoliticaPrestamo
from dominio.gestion_control.politica_prestamo import (
    ConfiguracionReservas,
    HorarioAtencion,
    LimiteArticulosPrestamo,
    PoliticaPrestamo,
)


class ServicioAplicacionPoliticaPrestamo:
    def __init__(self, repositorio: IRepositorioPoliticaPrestamo):
        self.repositorio = repositorio

    def consultar_politica_prestamo(self, identificador):
        fila = self.repositorio.consultar_politica_prestamo(validar_entero(identificador))
        if fila is None:
            raise NoEncontrado('Política inexistente.')
        return fila, calcular_version_de_registro(fila)

    def consultar_politicas_prestamo(self):
        return [
            dict(fila, version=calcular_version_de_registro({k: v for k, v in fila.items() if k != 'categoria'}))
            for fila in self.repositorio.consultar_politicas_prestamo()
        ]

    def consultar_horario_y_plazos_de_reserva(self):
        return self.repositorio.consultar_horario_y_plazos_de_reserva() or {}

    def consultar_condiciones_de_entrega(self):
        configuracion = self.repositorio.consultar_horario_y_plazos_de_reserva()
        horario = HorarioAtencion.desde_diccionario(configuracion) if configuracion else None
        ahora = self.repositorio.consultar_fecha_actual()
        impedimento = None
        if horario is None:
            impedimento = 'Configura el horario de atención.'
        else:
            try:
                horario.obtener_cierre_si_hay_atencion(ahora)
            except ValueError as error:
                impedimento = str(error)
        condiciones = []
        for fila in self.repositorio.consultar_politicas_prestamo():
            politica = PoliticaPrestamo.desde_diccionario(fila)
            condiciones.append(dict(
                tipo_persona=politica.tipo_persona, id_categoria=politica.id_categoria,
                plazo_maximo=politica.plazo_maximo, unidad_plazo=politica.unidad_plazo,
                permite_salida=politica.permite_salida,
                fecha_limite=politica.calcular_fecha_limite_devolucion(ahora, horario) if impedimento is None else None,
            ))
        return impedimento, condiciones

    def consultar_limites_articulos(self):
        return self.repositorio.consultar_limites_articulos()

    def registrar_politica_prestamo(self, datos, id_usuario_operador):
        return self._guardar_nueva_version_de_politica(datos, id_usuario_operador)

    def editar_politica_prestamo(self, identificador, datos, id_usuario_operador):
        return self._guardar_nueva_version_de_politica(datos, id_usuario_operador, validar_entero(identificador))

    def _guardar_nueva_version_de_politica(self, datos, id_usuario_operador, identificador=None):
        politica = PoliticaPrestamo.desde_diccionario(dict(datos, vigente=True))
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'POLITICAS_GESTIONAR')
            if identificador is not None:
                anterior = operacion.consultar_politica_prestamo(identificador, bloquear=True)
                if anterior is None:
                    raise NoEncontrado('Política inexistente.')
                if not anterior['vigente']:
                    raise Conflicto('La política ya no está vigente.')
                validar_version_vigente(datos.get('version'), calcular_version_de_registro(anterior))
                vigente = PoliticaPrestamo.desde_diccionario(anterior)
                if all(
                    valor == getattr(vigente, campo)
                    for campo, valor in asdict(politica).items()
                    if campo != 'id_politica'
                ):
                    return identificador
                operacion.desactivar_politica_prestamo(anterior['id_politica'])
            return operacion.registrar_politica_prestamo(politica)

    def guardar_horario_y_plazos_de_reserva(self, datos, id_usuario_operador):
        requeridos = ('hora_apertura', 'hora_cierre', *ConfiguracionReservas.__dataclass_fields__)
        if any(campo not in datos for campo in requeridos):
            raise ValueError('Envía el horario y los cuatro campos de vencimiento juntos.')
        dias = datos.get('dias_atencion')
        if not isinstance(dias, (list, tuple)) or not dias:
            raise ValueError('Selecciona al menos un día de atención.')
        dias_atencion = sum(
            1 << dia for dia in {validar_entero(valor, 'Día de atención', minimo=0, maximo=6) for valor in dias}
        )
        horario = HorarioAtencion(
            hora_apertura=datos['hora_apertura'], hora_cierre=datos['hora_cierre'],
            dias_atencion=dias_atencion,
        )
        plazos = ConfiguracionReservas(
            **{k: datos[k] for k in ConfiguracionReservas.__dataclass_fields__ if k in datos}
        )
        valores = {
            "hora_apertura": horario.hora_apertura,
            "hora_cierre": horario.hora_cierre,
            "dias_atencion": horario.dias_atencion,
            "plazo_espera": plazos.plazo_espera,
            "unidad_espera": plazos.unidad_espera,
            "plazo_retiro": plazos.plazo_retiro,
            "unidad_retiro": plazos.unidad_retiro,
        }
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'POLITICAS_GESTIONAR')
            operacion.guardar_horario_y_plazos_de_reserva(valores)

    def guardar_limites_articulos(self, cantidades, id_usuario_operador):
        if set(cantidades) != set(TIPOS_PERSONA):
            raise ValueError('Indica el límite de bienes para cada tipo de persona.')

        limites = [LimiteArticulosPrestamo(tipo, validar_entero(cantidad, 'Límite de bienes'))
                   for tipo, cantidad in cantidades.items()]
        with self.repositorio.transaccion() as operacion:
            cuenta = validar_permiso(
                operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'POLITICAS_GESTIONAR'
            )
            if cuenta['rol'] != 'ADMINISTRADOR':
                raise PermissionError(
                    'Solo el administrador puede modificar el límite de bienes.'
                )
            for limite in limites:
                operacion.guardar_limite_articulos(limite.tipo_persona, limite.maximo_articulos)

    def eliminar_politica_prestamo(self, identificador, id_usuario_operador):
        with self.repositorio.transaccion() as operacion:
            validar_permiso(operacion.consultar_cuenta_con_rol(validar_entero(id_usuario_operador)), 'POLITICAS_GESTIONAR')
            identificador = validar_entero(identificador)
            if operacion.consultar_politica_prestamo(identificador, bloquear=True) is None:
                raise NoEncontrado('Política inexistente.')
            operacion.eliminar_politica_prestamo(identificador)
