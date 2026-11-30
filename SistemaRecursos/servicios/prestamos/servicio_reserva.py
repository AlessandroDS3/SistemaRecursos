from datetime import datetime
from dataclasses import replace
from typing import Mapping

from dominio.compartido.validacion import Conflicto, NoEncontrado, validar_dni, validar_entero, validar_texto
from dominio.gestion_control.politica_prestamo import ConfiguracionReservas, HorarioAtencion
from dominio.gestion_personas_usuarios.acceso import validar_permiso
from dominio.gestion_prestamos.contratos_prestamos import IRepositorioReserva
from dominio.gestion_prestamos.prestamo import SolicitudPrestamo, TipoPrestamo, validar_cupo_articulos
from dominio.gestion_prestamos.reserva import (
    AccionReserva, ESTADOS_RESERVA, FILTRO_PENDIENTES, LineaReserva, ReservaConsultada,
    LISTA_PARA_RETIRO, Reserva, ReservaEnCola, validar_participante_de_reserva,
    validar_solicitante_y_recurso_para_reserva,
)
from servicios.prestamos.servicio_prestamo import ServicioAplicacionPrestamo

MENSAJE_RESERVA_INEXISTENTE = 'Reserva inexistente.'
MENSAJE_NO_RETIRADO = 'No retiró el bien preparado.'


class ServicioAplicacionReserva:
    def __init__(self, repositorio: IRepositorioReserva) -> None:
        self.repositorio = repositorio

    def consultar_recursos_para_reserva(self, documento: str) -> list[dict]:
        return self.repositorio.consultar_recursos_para_reserva(validar_dni(documento))

    def contar_reservas_pendientes(self, documento: str | None = None) -> int:
        return self.repositorio.contar_reservas_pendientes(documento)

    def consultar_reservas(
        self, documento: str | None = None, filtros: Mapping[str, str] | None = None
    ) -> list[ReservaEnCola]:
        filtros = filtros or {}
        estado = filtros.get('estado', '')
        if estado not in ('', FILTRO_PENDIENTES, *ESTADOS_RESERVA):
            raise ValueError('Estado de reserva inválido.')
        return self.repositorio.consultar_reservas(
            documento, dict(estado=estado, q=validar_texto(filtros.get('q'), 'Búsqueda', 120)),
        )

    def consultar_reserva(self, identificador: int, documento: str, gestionar: bool = False) -> ReservaConsultada:
        fila = self.repositorio.consultar_reserva(validar_entero(identificador))
        if fila is None:
            raise NoEncontrado(MENSAJE_RESERVA_INEXISTENTE)
        lineas = self.repositorio.consultar_detalles_de_reserva(fila['id_reserva'])
        reserva = Reserva.desde_diccionario(fila, lineas)
        if not gestionar and documento not in (reserva.dni_persona, *reserva.participantes):
            raise PermissionError('Solo puedes consultar tus reservas.')
        return dict(
            fila,
            participantes=list(reserva.participantes),
            bienes=lineas,
            historial=self.repositorio.consultar_historial_estado('RESERVA', reserva.identificador),
            ventana_atencion=reserva.calcular_ventana_atencion(self.repositorio.consultar_fecha_actual()),
        )

    def registrar_reserva(self, datos: Mapping, id_usuario_operador: int) -> int:
        id_usuario_operador = validar_entero(id_usuario_operador)
        cuenta = validar_permiso(self.repositorio.consultar_cuenta_con_rol(id_usuario_operador), 'RESERVAS_PROPIAS_GESTIONAR')
        with self.repositorio.transaccion() as op:
            principal = Reserva.crear(dict(datos, salida_solicitada='0'), cuenta['dni_persona'], op.consultar_fecha_actual())
            self._bloquear_recursos_y_personas(op, principal)
            vigente = validar_permiso(op.consultar_cuenta_con_rol(id_usuario_operador), 'RESERVAS_PROPIAS_GESTIONAR')
            if vigente['dni_persona'] != principal.dni_persona:
                raise Conflicto('La cuenta cambió. Vuelve a iniciar sesión.')
            self._validar_cupo_y_recursos_de_reserva(op, principal, nueva=True)
            configuracion = self._consultar_horario_y_plazos_de_reserva(op)
            HorarioAtencion.desde_diccionario(configuracion).obtener_cierre_si_hay_atencion(principal.fecha_requerida)
            limite = self._obtener_configuracion_reservas(configuracion).calcular_vencimiento_de_reserva(
                principal.fecha_requerida, 'espera',
            )
            identificador = op.registrar_reserva(principal.con_plazo_de_espera(limite))
            op.registrar_historial_estado('RESERVA', identificador, None, principal.estado,
                                         principal.dni_persona, 'Solicitud registrada.')
            return identificador

    @staticmethod
    def _bloquear_recursos_y_personas(op: IRepositorioReserva, principal: Reserva, operador: str | None = None):
        personas = {principal.dni_persona, *principal.participantes}
        if operador:
            personas.add(operador)
        for recurso in sorted({linea.id_recurso for linea in principal.detalles}):
            op.bloquear_recurso(recurso)
        for documento in sorted(personas):
            op.bloquear_persona(documento)

    @staticmethod
    def _validar_cupo_y_recursos_de_reserva(op: IRepositorioReserva, principal: Reserva, nueva=False):
        recursos = sorted({detalle.id_recurso for detalle in principal.detalles})
        if not recursos:
            raise Conflicto('La reserva no tiene bienes solicitados.')
        contexto_persona = None
        for recurso in recursos:
            contexto = op.consultar_datos_para_validar_reserva(
                principal.dni_persona, recurso, contexto_persona=contexto_persona,
            )
            contexto_persona = contexto
            # El atributo histórico se conserva, pero la autorización depende de cada política.
            solicitante = validar_solicitante_y_recurso_para_reserva(replace(principal, salida_solicitada=False), contexto, comprobar_duplicada=nueva)
        personas = [solicitante]
        for documento in principal.participantes:
            contexto = op.consultar_datos_para_validar_reserva(documento, recursos[0])
            personas.append(validar_participante_de_reserva(contexto))
        for persona in personas:
            validar_cupo_articulos(
                persona, op.prestamos.consultar_cupo_persona(persona, principal.id_reserva), len(principal.detalles),
            )

    def _consultar_reserva_con_bloqueo(self, op: IRepositorioReserva, identificador: int,
                                         operador: str | None = None) -> tuple[Reserva, list[LineaReserva]]:
        # La lectura para descubrir qué bloquear va aparte de las comprobaciones de la transacción.
        principal = self.repositorio.consultar_reserva(identificador)
        if principal is None:
            raise NoEncontrado(MENSAJE_RESERVA_INEXISTENTE)
        lineas = self.repositorio.consultar_detalles_de_reserva(identificador)
        self._bloquear_recursos_y_personas(op, Reserva.desde_diccionario(principal, lineas), operador)
        principal = op.consultar_reserva(identificador, bloquear=True)
        if principal is None:
            raise NoEncontrado(MENSAJE_RESERVA_INEXISTENTE)
        lineas = op.consultar_detalles_de_reserva(identificador, bloquear=True)
        return Reserva.desde_diccionario(principal, lineas), lineas

    @staticmethod
    def _consultar_horario_y_plazos_de_reserva(op: IRepositorioReserva) -> dict:
        fila = op.consultar_horario_y_plazos_de_reserva()
        if fila is None:
            raise ValueError('Configura los plazos de reserva en Políticas.')
        return fila

    @staticmethod
    def _obtener_configuracion_reservas(fila: dict) -> ConfiguracionReservas:
        return ConfiguracionReservas(**{k: fila[k] for k in ConfiguracionReservas.__dataclass_fields__})

    def preparar_reserva(self, identificador: int, datos: Mapping[str, str], id_usuario_operador: int) -> int | None:
        return self._procesar_accion_reserva(identificador, 'preparar', datos, id_usuario_operador)

    def entregar_reserva(self, identificador: int, datos: Mapping[str, str], id_usuario_operador: int) -> int | None:
        return self._procesar_accion_reserva(identificador, 'entregar', datos, id_usuario_operador)

    def cancelar_reserva(self, identificador: int, datos: Mapping[str, str], id_usuario_operador: int) -> int | None:
        return self._procesar_accion_reserva(identificador, 'cancelar', datos, id_usuario_operador)

    def rechazar_reserva(self, identificador: int, datos: Mapping[str, str], id_usuario_operador: int) -> int | None:
        return self._procesar_accion_reserva(identificador, 'rechazar', datos, id_usuario_operador)

    def expirar_reserva(self, identificador: int, datos: Mapping[str, str], id_usuario_operador: int) -> int | None:
        return self._procesar_accion_reserva(identificador, 'expirar', datos, id_usuario_operador)

    def _asignar_bienes_para_retiro(
        self, op: IRepositorioReserva, principal: Reserva, dni_operador: str, ahora: datetime
    ) -> Reserva:
        self._validar_cupo_y_recursos_de_reserva(op, principal)
        for recurso in sorted({linea.id_recurso for linea in principal.detalles}):
            if op.consultar_primera_reserva_en_espera(recurso, ahora) != principal.identificador:
                raise Conflicto('Atiende primero la reserva anterior de este recurso.')
        plazos = self._obtener_configuracion_reservas(self._consultar_horario_y_plazos_de_reserva(op))
        inicio_retiro = max(ahora, principal.fecha_requerida)
        limite = plazos.calcular_vencimiento_de_reserva(inicio_retiro, 'retiro')
        preparadas = []
        for linea in principal.detalles:
            bien = op.consultar_bien_disponible(linea.id_recurso)
            if bien is None:
                raise Conflicto('Faltan bienes disponibles para preparar la reserva completa.')
            preparadas.append(linea.asignar_bien(bien))
            op.asignar_bien_a_detalle(linea.id_detalle_reserva, bien)
            op.cambiar_estado_bien_reservado(bien, 'RESERVADO', 'DISPONIBLE', dni_operador, principal.identificador)
        return principal.marcar_lista_para_retiro(tuple(preparadas), ahora, limite)

    @staticmethod
    def _registrar_prestamo_de_reserva(
        op: IRepositorioReserva, principal: Reserva, filas: list[LineaReserva],
        dni_operador: str, datos: Mapping[str, str], ahora: datetime,
    ) -> Reserva:
        if datos.get('acepta_condiciones') != '1':
            raise ValueError('Confirma que comunicaste el plazo y las condiciones de entrega.')
        bienes = []
        for linea, fila in zip(principal.detalles, filas):
            if linea.id_bien is None or fila.get('recurso_bien') != linea.id_recurso:
                raise Conflicto('Uno de los bienes asignados no corresponde al recurso reservado.')
            bienes.append(linea.id_bien)
        solicitud = SolicitudPrestamo(
            dni_persona=principal.dni_persona, dni_encargado=dni_operador, bienes=bienes,
            tipo_prestamo=TipoPrestamo.GRUPAL if principal.participantes else TipoPrestamo.INDIVIDUAL,
            participantes=list(principal.participantes),
            observaciones=principal.observaciones, salida_solicitada=False,
        )
        prestamo = ServicioAplicacionPrestamo.registrar_entrega_prestamo_en_transaccion(
            op.prestamos, solicitud, frozenset(bienes), principal.identificador, codigo=datos.get('autorizacion'),
            datos_formulario=datos,
        )
        return principal.marcar_atendida_con_prestamo(prestamo, ahora)

    def _procesar_accion_reserva(
        self, identificador: int, accion: AccionReserva, datos: Mapping[str, str], id_usuario_operador: int
    ) -> int | None:
        identificador, id_usuario_operador = validar_entero(identificador), validar_entero(id_usuario_operador)
        cuenta = self._consultar_cuenta_para_accion(self.repositorio, id_usuario_operador)
        documento = cuenta['dni_persona']
        with self.repositorio.transaccion() as op:
            reserva, filas = self._consultar_reserva_con_bloqueo(op, identificador, documento)
            vigente = self._consultar_cuenta_para_accion(op, id_usuario_operador)
            if vigente['dni_persona'] != documento:
                raise Conflicto('La cuenta cambió. Vuelve a iniciar sesión.')
            gestionar = 'PRESTAMOS_GESTIONAR' in vigente['permisos']
            if not gestionar:
                if accion != 'cancelar':
                    raise PermissionError('La acción requiere gestionar préstamos.')
                if reserva.dni_persona != documento:
                    raise PermissionError('Solo puedes cancelar tus reservas.')
            ahora = op.consultar_fecha_actual()
            reserva.validar_accion_reserva(accion, ahora)
            if accion == 'preparar':
                actualizada = self._asignar_bienes_para_retiro(op, reserva, documento, ahora)
                nota = 'Reserva preparada para retiro.'
            elif accion == 'entregar':
                actualizada = self._registrar_prestamo_de_reserva(op, reserva, filas, documento, datos, ahora)
                nota = f'Préstamo #{actualizada.id_prestamo_ref} entregado.'
            else:
                actualizada = reserva.cerrar_sin_entrega(accion, ahora)
                no_retirado = accion == 'expirar' and reserva.estado == LISTA_PARA_RETIRO
                nota = validar_texto(datos.get('motivo'), 'Motivo', 220 if no_retirado else 255, accion == 'rechazar')
                if accion == 'expirar' and not nota:
                    nota = 'Plazo vencido.'
                if no_retirado:
                    nota = f'{MENSAJE_NO_RETIRADO} {nota}'
                self._liberar_bienes_reservados(op, reserva, documento)
            self._guardar_estado_e_historial_reserva(op, reserva, actualizada, documento, nota)
            return actualizada.id_prestamo_ref if accion == 'entregar' else None

    @staticmethod
    def _consultar_cuenta_para_accion(op: IRepositorioReserva, id_usuario_operador: int):
        cuenta = op.consultar_cuenta_con_rol(id_usuario_operador)
        gestionar = cuenta and 'PRESTAMOS_GESTIONAR' in cuenta['permisos']
        return validar_permiso(cuenta, 'PRESTAMOS_GESTIONAR' if gestionar else 'RESERVAS_PROPIAS_GESTIONAR')

    @staticmethod
    def _guardar_estado_e_historial_reserva(
        op: IRepositorioReserva, anterior: Reserva, actual: Reserva, dni_operador: str | None, nota: str
    ) -> None:
        op.guardar_cambios_reserva(actual)
        op.registrar_historial_estado('RESERVA', anterior.identificador, anterior.estado, actual.estado, dni_operador, nota)

    @staticmethod
    def _liberar_bienes_reservados(op: IRepositorioReserva, reserva: Reserva, dni_operador: str | None) -> None:
        if reserva.estado != LISTA_PARA_RETIRO:
            return
        for linea in reserva.detalles:
            if linea.id_bien is not None:
                op.cambiar_estado_bien_reservado(
                    linea.id_bien, 'DISPONIBLE', 'RESERVADO', dni_operador, reserva.identificador,
                )

    def procesar_reservas_vencidas(self) -> int:
        cantidad = 0
        for identificador in self.repositorio.consultar_reservas_vencidas():
            with self.repositorio.transaccion() as op:
                try:
                    reserva, _ = self._consultar_reserva_con_bloqueo(op, identificador)
                except NoEncontrado:
                    continue
                ahora = op.consultar_fecha_actual()
                if not reserva.puede_expirar(ahora):
                    continue
                expirada = reserva.cerrar_sin_entrega('expirar', ahora)
                self._liberar_bienes_reservados(op, reserva, None)
                nota = MENSAJE_NO_RETIRADO if reserva.estado == LISTA_PARA_RETIRO else 'Plazo vencido.'
                self._guardar_estado_e_historial_reserva(op, reserva, expirada, None, nota)
                cantidad += 1
        return cantidad
