from datetime import datetime
import json
from typing import Mapping

from dominio.gestion_prestamos.reserva import (
    DatosParaValidarReserva,
    LineaReserva,
    ResumenReserva,
    EN_ESPERA,
    ESTADOS_PENDIENTES,
    FILTRO_PENDIENTES,
    Reserva,
    ReservaEnCola,
)
from repositorio.base_datos.base_sql import RepositorioSQL
from repositorio.recursos.repositorio_bien_material_sql import RepositorioBienMaterialSQL
from repositorio.personas_usuarios.repositorio_persona_sql import CONSULTA_PARA_PRESTAMO, PERSONAS_INSTITUCIONALES
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL

MARCAS_PENDIENTES = ','.join(['%s'] * len(ESTADOS_PENDIENTES))
RESERVAS_PENDIENTES_SQL = f'''re.estado IN ({MARCAS_PENDIENTES})
    AND (re.fecha_limite_vencimiento IS NULL OR re.fecha_limite_vencimiento>UTC_TIMESTAMP())'''
ORDEN_DE_PREPARACION = '''(re.fecha_requerida>{ahora}),
    CASE WHEN re.fecha_requerida>{ahora} THEN re.fecha_requerida ELSE re.fecha_solicitud END,
    re.fecha_solicitud, re.id_reserva'''


class RepositorioReservaSQL(RepositorioSQL):
    @property
    def bienes(self):
        return RepositorioBienMaterialSQL(self.conexion, self._cursor)

    def consultar_recursos_para_reserva(self, documento):
        persona = self.consultar_sql(CONSULTA_PARA_PRESTAMO + ' WHERE p.dni=%s', (documento,), una=True)
        return self.consultar_sql(
            '''SELECT r.id_recurso,r.nombre,p.plazo_maximo,p.unidad_plazo,p.permite_salida,
            c.hora_apertura,c.hora_cierre,c.dias_atencion
            FROM recurso r LEFT JOIN politica_prestamo p ON p.id_categoria=r.id_categoria
            AND p.tipo_persona=%s AND p.vigente=TRUE
            LEFT JOIN configuracion_general c ON c.id_configuracion=1 ORDER BY r.nombre''',
            (persona['tipo'] if persona else None,),
        )

    def buscar_participantes(self, documento: str, termino: str) -> list[dict]:
        patrones = [
            '%' + palabra.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
            for palabra in termino.split()
        ]
        coincidencias = ' AND '.join(
            "(p.dni LIKE %s ESCAPE '!' OR CONCAT(p.nombres,' ',p.apellidos) LIKE %s ESCAPE '!')"
            for _ in patrones
        )
        return self.consultar_sql(
            f'''SELECT p.dni,CONCAT(p.nombres,' ',p.apellidos) AS nombre_completo
            {PERSONAS_INSTITUCIONALES}
            WHERE p.dni<>%s AND p.estado='ACTIVA'
            AND (e.estado_matricula='VIGENTE' OR
                (e.dni IS NULL AND (d.dni IS NOT NULL OR a.dni IS NOT NULL)))
            AND {coincidencias}
            ORDER BY p.dni=%s DESC,p.apellidos,p.nombres,p.dni LIMIT 20''',
            (documento, *(valor for patron in patrones for valor in (patron, patron)), termino),
        )

    @property
    def prestamos(self):
        return RepositorioPrestamoSQL(self.conexion, self._cursor)

    def contar_reservas_pendientes(self, documento: str | None = None) -> int:
        sql = 'SELECT COUNT(*) AS total FROM reserva re WHERE ' + RESERVAS_PENDIENTES_SQL
        parametros = ESTADOS_PENDIENTES
        if documento is not None:
            sql += ' AND (re.dni_persona=%s OR JSON_CONTAINS(re.participantes,JSON_QUOTE(%s)))'
            parametros += (documento, documento)
        return self.consultar_sql(sql, parametros, una=True)['total']

    def consultar_reservas(
        self, documento: str | None = None, filtros: Mapping[str, str] | None = None
    ) -> list[ReservaEnCola]:
        filtros = filtros or {}
        orden = ORDEN_DE_PREPARACION.format(ahora='UTC_TIMESTAMP()')
        sql = f'''WITH cola_preparacion AS (
            SELECT DISTINCT re.id_reserva, linea.id_recurso,
                DENSE_RANK() OVER (PARTITION BY linea.id_recurso ORDER BY {orden}) AS posicion
            FROM reserva re JOIN detalle_reserva linea ON linea.id_reserva=re.id_reserva WHERE re.estado=%s
            AND (fecha_limite_vencimiento IS NULL OR fecha_limite_vencimiento>UTC_TIMESTAMP())
            ), contenido AS (
            SELECT linea.id_reserva, MIN(linea.id_detalle_reserva) AS id_primero,
                COUNT(*) AS cantidad_bienes, GROUP_CONCAT(DISTINCT recurso.nombre ORDER BY recurso.nombre SEPARATOR ', ') AS recursos
            FROM detalle_reserva linea JOIN recurso ON recurso.id_recurso=linea.id_recurso
            GROUP BY linea.id_reserva
            )
            SELECT re.*, primero.id_recurso, primero.id_bien,r.nombre AS recurso,
            CONCAT(p.nombres,' ',p.apellidos) AS solicitante,
            cola.posicion, contenido.cantidad_bienes, contenido.recursos
            FROM reserva re
            JOIN persona p ON p.dni=re.dni_persona
            JOIN contenido ON contenido.id_reserva=re.id_reserva
            JOIN detalle_reserva primero ON primero.id_detalle_reserva=contenido.id_primero
            JOIN recurso r ON r.id_recurso=primero.id_recurso
            LEFT JOIN cola_preparacion cola ON cola.id_reserva=re.id_reserva AND cola.id_recurso=primero.id_recurso
            WHERE 1=1'''
        parametros = [EN_ESPERA]
        if documento:
            sql += ' AND (re.dni_persona=%s OR JSON_CONTAINS(re.participantes,JSON_QUOTE(%s)))'
            parametros.extend((documento, documento))
        estado = filtros.get('estado')
        if estado == FILTRO_PENDIENTES:
            sql += ' AND ' + RESERVAS_PENDIENTES_SQL
            parametros.extend(ESTADOS_PENDIENTES)
        elif estado:
            sql += ' AND re.estado=%s'
            parametros.append(estado)
        if filtros.get('q'):
            sql += " AND (re.dni_persona LIKE %s OR contenido.recursos LIKE %s OR CONCAT(p.nombres,' ',p.apellidos) LIKE %s)"
            parametros += [f"%{filtros['q']}%"] * 3
        return self.consultar_sql(
            sql + ' ORDER BY re.fecha_solicitud DESC,re.id_reserva DESC', parametros
        )

    def consultar_reserva(
        self, identificador: int, bloquear: bool = False
    ) -> ResumenReserva | None:
        return self.consultar_sql(
            '''SELECT re.*,CONCAT(p.nombres,' ',p.apellidos) AS solicitante
            FROM reserva re JOIN persona p ON p.dni=re.dni_persona WHERE re.id_reserva=%s'''
            + (' FOR UPDATE OF re' if bloquear else ''),
            (identificador,),
            una=True,
        )

    def consultar_detalles_de_reserva(self, identificador: int, bloquear: bool = False) -> list[LineaReserva]:
        return self.consultar_sql(
            '''SELECT d.*,r.nombre AS recurso,b.codigo_inventario,b.identificador_sistema,
            politica.plazo_maximo AS plazo_maximo_aplicado, politica.unidad_plazo AS unidad_plazo_aplicada,
            politica.permite_salida AS permite_salida_aplicada,
            b.estado AS estado_bien,b.id_recurso AS recurso_bien FROM detalle_reserva d
            JOIN recurso r ON r.id_recurso=d.id_recurso LEFT JOIN bien_material b ON b.id_bien=d.id_bien
            JOIN reserva re ON re.id_reserva=d.id_reserva
            LEFT JOIN detalle_prestamo dp ON dp.id_prestamo=re.id_prestamo_ref AND dp.id_bien=d.id_bien
            LEFT JOIN politica_prestamo politica ON politica.id_politica=dp.id_politica
            WHERE d.id_reserva=%s ORDER BY d.id_detalle_reserva'''
            + (' FOR UPDATE OF d' if bloquear else ''),
            (identificador,),
        )

    def consultar_datos_para_validar_reserva(self, documento: str, recurso: int, *, contexto_persona=None) -> DatosParaValidarReserva:
        fila = self.consultar_sql(
            'SELECT id_categoria FROM recurso WHERE id_recurso=%s FOR UPDATE', (recurso,), una=True
        )
        persona = contexto_persona.persona if contexto_persona is not None else self.consultar_sql(
            CONSULTA_PARA_PRESTAMO + ' WHERE p.dni=%s FOR UPDATE', (documento,), una=True
        )
        politica = self.consultar_sql(
            '''SELECT permite_salida FROM politica_prestamo
            WHERE tipo_persona=%s AND id_categoria=%s AND vigente=TRUE FOR SHARE''',
            (persona['tipo'] if persona else None, fila['id_categoria'] if fila else None),
            una=True,
        )
        if contexto_persona is None:
            vencido = self.consultar_sql(
                '''SELECT d.id_detalle FROM detalle_prestamo d
                JOIN prestamo p ON p.id_prestamo=d.id_prestamo WHERE d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL
                AND d.fecha_limite_devolucion<UTC_TIMESTAMP() AND (p.dni_persona=%s OR EXISTS(
                    SELECT 1 FROM participante_prestamo pp WHERE pp.id_prestamo=p.id_prestamo
                    AND pp.dni_persona=%s)) LIMIT 1''',
                (documento, documento),
            )
        duplicada = self.consultar_sql(
            f'''SELECT re.id_reserva FROM reserva re JOIN detalle_reserva d ON d.id_reserva=re.id_reserva
            WHERE re.dni_persona=%s AND d.id_recurso=%s AND re.estado IN ({MARCAS_PENDIENTES})
            AND (re.fecha_limite_vencimiento IS NULL OR re.fecha_limite_vencimiento>%s) LIMIT 1''',
            (documento, recurso, *ESTADOS_PENDIENTES, self.consultar_fecha_actual()),
        )
        bloqueado = (contexto_persona.bloqueado if contexto_persona is not None else
                     bool(vencido) or self.prestamos.sanciones.existen_sanciones_activas([documento]))
        return DatosParaValidarReserva(
            persona=persona,
            existe_recurso=fila is not None,
            permite_salida=bool(politica['permite_salida']) if politica else None,
            bloqueado=bloqueado,
            duplicada=bool(duplicada),
        )

    def consultar_horario_y_plazos_de_reserva(self):
        return self.consultar_sql(
            'SELECT * FROM configuracion_general WHERE id_configuracion=1 FOR SHARE', una=True
        )

    def registrar_reserva(self, reserva: Reserva) -> int:
        identificador = self.insertar_fila_sql('reserva', dict(
            dni_persona=reserva.dni_persona,
            fecha_solicitud=reserva.fecha_solicitud, fecha_requerida=reserva.fecha_requerida,
            observaciones=reserva.observaciones,
            salida_solicitada=reserva.salida_solicitada, fecha_limite_vencimiento=reserva.fecha_limite_vencimiento,
            participantes=json.dumps(reserva.participantes) if reserva.participantes else None,
            estado=reserva.estado,
        ))
        for detalle in reserva.detalles:
            self.insertar_fila_sql('detalle_reserva', dict(id_reserva=identificador, id_recurso=detalle.id_recurso))
        return identificador

    def guardar_estado_reserva(self, reserva: Reserva) -> None:
        self.ejecutar_escritura_sql(
            '''UPDATE reserva SET estado=%s,fecha_preparacion=%s,
            fecha_limite_vencimiento=%s,id_prestamo_ref=%s WHERE id_reserva=%s''',
            (reserva.estado, reserva.fecha_preparacion,
             reserva.fecha_limite_vencimiento, reserva.id_prestamo_ref, reserva.identificador),
        )

    def asignar_bien_a_detalle(self, identificador: int, bien: int) -> None:
        self.ejecutar_escritura_sql(
            'UPDATE detalle_reserva SET id_bien=%s WHERE id_detalle_reserva=%s', (bien, identificador),
        )

    def bloquear_recurso(self, identificador):
        return self.consultar_sql(
            'SELECT id_recurso FROM recurso WHERE id_recurso=%s FOR UPDATE',
            (identificador,),
            una=True,
        )

    def bloquear_persona(self, documento: str) -> None:
        self.consultar_sql('SELECT dni FROM persona WHERE dni=%s FOR UPDATE', (documento,), una=True)

    def consultar_primera_reserva_en_espera(self, recurso: int, ahora: datetime) -> int | None:
        # Las líneas de una reserva tienen la misma prioridad y quedan juntas en cada cola.
        orden = ORDEN_DE_PREPARACION.format(ahora='%s')
        fila = self.consultar_sql(
            f'''SELECT re.id_reserva FROM reserva re JOIN detalle_reserva d ON d.id_reserva=re.id_reserva
            WHERE d.id_recurso=%s AND re.estado=%s
            AND (re.fecha_limite_vencimiento IS NULL OR re.fecha_limite_vencimiento>%s)
            ORDER BY {orden} LIMIT 1 FOR UPDATE''',
            (recurso, EN_ESPERA, ahora, ahora, ahora),
            una=True,
        )
        return fila['id_reserva'] if fila else None

    def consultar_bien_disponible(self, recurso: int) -> int | None:
        fila = self.consultar_sql(
            '''SELECT b.id_bien FROM bien_material b WHERE b.id_recurso=%s
            AND b.estado='DISPONIBLE' AND NOT EXISTS(SELECT 1 FROM detalle_prestamo d
                WHERE d.id_bien=b.id_bien AND d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL)
            ORDER BY b.id_bien LIMIT 1 FOR UPDATE''',
            (recurso,),
            una=True,
        )
        return fila['id_bien'] if fila else None

    def cambiar_estado_bien_reservado(self, bien, estado, esperado, dni_operador, reserva):
        self.bienes.cambiar_estado_bien_material(
            bien, esperado, estado, f'Reserva #{reserva}.', dni_operador,
        )

    def consultar_reservas_vencidas(self) -> list[int]:
        filas = self.consultar_sql(
            f'''SELECT id_reserva FROM reserva WHERE estado IN ({MARCAS_PENDIENTES})
            AND fecha_limite_vencimiento<=UTC_TIMESTAMP()
            ORDER BY id_reserva LIMIT 100''',
            ESTADOS_PENDIENTES,
        )
        return [fila['id_reserva'] for fila in filas]
