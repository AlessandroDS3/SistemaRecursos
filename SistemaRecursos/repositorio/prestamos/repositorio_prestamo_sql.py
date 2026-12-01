"""Datos de préstamos y sus escrituras atómicas; no decide elegibilidad ni plazos."""

from collections import Counter
import json

from dominio.compartido.validacion import Conflicto
from dominio.gestion_control.politica_prestamo import HorarioAtencion, PoliticaPrestamo
from dominio.gestion_personas_usuarios.persona import PersonaParaPrestamo
from dominio.gestion_prestamos.prestamo import (
    BienParaEntrega, DatosParaValidarPrestamo, CupoArticulos,
    Prestamo, SolicitanteEntrega, SolicitudPrestamo, TipoPrestamo,
)
from dominio.gestion_prestamos.reserva import EN_ESPERA, ESTADOS_PENDIENTES
from dominio.gestion_prestamos.devolucion import EVENTO_DEVOLUCION, EVALUACIONES_DANIO
from dominio.gestion_recursos.bien_material import EstadoBien
from repositorio.base_datos.base_sql import RepositorioSQL
from repositorio.recursos.repositorio_bien_material_sql import RepositorioBienMaterialSQL
from repositorio.personas_usuarios.repositorio_persona_sql import CONSULTA_PARA_PRESTAMO
from repositorio.control.repositorio_sancion_sql import RepositorioSancionSQL

_BLOQUEO_COMPARTIDO = ' FOR SHARE'

ESTADO_SQL = '''CASE
    WHEN NOT EXISTS(SELECT 1 FROM detalle_prestamo e WHERE e.id_prestamo=p.id_prestamo
        AND e.fecha_devolucion IS NULL AND e.fecha_regularizacion IS NULL) THEN CASE WHEN EXISTS(SELECT 1 FROM detalle_prestamo z WHERE z.id_prestamo=p.id_prestamo AND z.fecha_regularizacion IS NOT NULL) THEN 'REGULARIZADO' ELSE 'DEVUELTO' END
    WHEN EXISTS(SELECT 1 FROM detalle_prestamo e WHERE e.id_prestamo=p.id_prestamo
        AND e.fecha_devolucion IS NULL AND e.fecha_regularizacion IS NULL AND e.fecha_limite_devolucion<UTC_TIMESTAMP()) THEN 'VENCIDO'
    WHEN EXISTS(SELECT 1 FROM detalle_prestamo e WHERE e.id_prestamo=p.id_prestamo
        AND (e.fecha_devolucion IS NOT NULL OR e.fecha_regularizacion IS NOT NULL)) THEN 'PARCIALMENTE_DEVUELTO'
    ELSE 'ACTIVO' END'''

SITUACION_BIEN_SQL = """CASE
    WHEN d.fecha_regularizacion IS NOT NULL THEN 'REGULARIZADO'
    WHEN d.fecha_devolucion IS NOT NULL THEN 'DEVUELTO'
    WHEN b.estado='PERDIDO' THEN 'PERDIDO'
    WHEN d.fecha_limite_devolucion<UTC_TIMESTAMP() THEN 'VENCIDO'
    ELSE 'PENDIENTE' END"""

_CONSULTA_EVALUACION_DANIO = """SELECT datos->>'$.evaluacion_danio' AS evaluacion FROM historial_estado
    WHERE entidad='BIEN_MATERIAL' AND id_entidad={bien}
    AND datos->>'$.id_detalle'={detalle} AND datos->>'$.fecha_devolucion'={devolucion}
    ORDER BY id_historial_estado DESC LIMIT 1"""

EVALUACION_DANIO_SQL = '(' + _CONSULTA_EVALUACION_DANIO.format(
    bien='d.id_bien',
    detalle='CAST(d.id_detalle AS CHAR)',
    devolucion="REPLACE(CAST(d.fecha_devolucion AS CHAR), ' ', 'T')",
) + ')'

_PRESTAMOS_RECIENTES_DEL_RECURSO = f"""SELECT b.codigo_inventario,p.fecha_entrega,d.fecha_devolucion,
    CONCAT(per.nombres,' ',per.apellidos) AS solicitante,
    (SELECT COUNT(*) FROM participante_prestamo pp
        WHERE pp.id_prestamo=p.id_prestamo AND pp.dni_persona<>p.dni_persona) AS otros_participantes,
    {SITUACION_BIEN_SQL} AS situacion
    FROM detalle_prestamo d JOIN prestamo p ON p.id_prestamo=d.id_prestamo
    JOIN persona per ON per.dni=p.dni_persona JOIN bien_material b ON b.id_bien=d.id_bien
    WHERE b.id_recurso=%s ORDER BY p.fecha_entrega DESC,d.id_detalle DESC LIMIT %s"""


class RepositorioPrestamoSQL(RepositorioSQL):
    @property
    def bienes(self):
        return RepositorioBienMaterialSQL(self.conexion, self._cursor)

    def consultar_persona_para_prestamo(self, documento):
        return self.consultar_sql(CONSULTA_PARA_PRESTAMO + ' WHERE p.dni=%s', (documento,), una=True)

    @property
    def sanciones(self):
        return RepositorioSancionSQL(self.conexion, self._cursor)

    def consultar_prestamos(self, filtros, documento=None):
        sql = f'''SELECT p.*,CONCAT(per.nombres,' ',per.apellidos) AS solicitante,
            {ESTADO_SQL} AS estado_actual,
            (SELECT COUNT(*) FROM detalle_prestamo d WHERE d.id_prestamo=p.id_prestamo) AS total_bienes,
            (SELECT COUNT(*) FROM detalle_prestamo d WHERE d.id_prestamo=p.id_prestamo AND d.fecha_devolucion IS NOT NULL) AS devueltos,
            (SELECT COUNT(*) FROM detalle_prestamo d WHERE d.id_prestamo=p.id_prestamo AND d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL) AS pendientes,
            (SELECT MIN(d.fecha_limite_devolucion) FROM detalle_prestamo d WHERE d.id_prestamo=p.id_prestamo AND d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL) AS proxima_fecha_limite_devolucion
            FROM prestamo p JOIN persona per ON per.dni=p.dni_persona WHERE 1=1'''
        parametros = []
        if documento:
            sql += ''' AND (p.dni_persona=%s OR EXISTS(SELECT 1 FROM participante_prestamo pp
                WHERE pp.id_prestamo=p.id_prestamo AND pp.dni_persona=%s))'''
            parametros += [documento, documento]
        if filtros.get('q'):
            sql += """ AND (p.dni_persona LIKE %s OR CONCAT(per.nombres,' ',per.apellidos) LIKE %s
                OR EXISTS(SELECT 1 FROM estudiante e WHERE e.dni=per.dni AND e.cui LIKE %s)
                OR p.id_prestamo=%s)"""
            parametros += [
                f"%{filtros['q']}%",
                f"%{filtros['q']}%",
                f"%{filtros['q']}%",
                filtros['q'] if filtros['q'].isdigit() else 0,
            ]
        if filtros.get('estado') == 'PENDIENTES':
            sql += ''' AND EXISTS(SELECT 1 FROM detalle_prestamo e
                WHERE e.id_prestamo=p.id_prestamo AND e.fecha_devolucion IS NULL AND e.fecha_regularizacion IS NULL)'''
        elif filtros.get('estado') == 'PERDIDOS':
            sql += ''' AND EXISTS(SELECT 1 FROM detalle_prestamo e JOIN bien_material b ON b.id_bien=e.id_bien
                WHERE e.id_prestamo=p.id_prestamo AND e.fecha_devolucion IS NULL AND e.fecha_regularizacion IS NULL AND b.estado='PERDIDO')'''
        elif filtros.get('estado'):
            sql += ' AND (' + ESTADO_SQL + ')=%s'
            parametros.append(filtros['estado'])
        return self.consultar_sql(
            sql + ' ORDER BY p.fecha_entrega DESC,p.id_prestamo DESC', parametros
        )

    def consultar_prestamos_recientes_del_recurso(self, id_recurso: int, limite: int) -> list[dict]:
        return self.consultar_sql(_PRESTAMOS_RECIENTES_DEL_RECURSO, (id_recurso, limite))

    def consultar_prestamos_por_marcar_vencidos(self) -> list[int]:
        filas = self.consultar_sql("""SELECT p.id_prestamo FROM prestamo p
            WHERE p.estado IN ('ACTIVO','PARCIALMENTE_DEVUELTO')
              AND EXISTS (SELECT 1 FROM detalle_prestamo d WHERE d.id_prestamo=p.id_prestamo
                AND d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL
                AND d.fecha_limite_devolucion<UTC_TIMESTAMP())
            ORDER BY p.id_prestamo""")
        return [fila['id_prestamo'] for fila in filas]

    def consultar_resumen_prestamos(self, documento=None):
        sql = '''SELECT COALESCE(SUM(d.pendientes>0),0) AS prestamos_pendientes,
            COALESCE(SUM(d.vencidos>0),0) AS prestamos_vencidos FROM prestamo p JOIN (
                SELECT id_prestamo,SUM(fecha_devolucion IS NULL AND fecha_regularizacion IS NULL) AS pendientes,
                SUM(fecha_devolucion IS NULL AND fecha_regularizacion IS NULL AND fecha_limite_devolucion<UTC_TIMESTAMP()) AS vencidos
                FROM detalle_prestamo GROUP BY id_prestamo
            ) d ON d.id_prestamo=p.id_prestamo'''
        parametros: tuple = ()
        if documento is not None:
            sql += ''' WHERE p.dni_persona=%s OR EXISTS(SELECT 1 FROM participante_prestamo pp
                WHERE pp.id_prestamo=p.id_prestamo AND pp.dni_persona=%s)'''
            parametros = (documento, documento)
        return self.consultar_sql(sql, parametros, una=True)

    def consultar_prestamo_operativo_con_bloqueo(self, identificador):
        prestamo = self.consultar_sql(
            'SELECT id_prestamo,dni_persona,estado FROM prestamo WHERE id_prestamo=%s FOR UPDATE',
            (identificador,),
            una=True,
        )
        if prestamo is not None:
            prestamo['detalles'] = self.consultar_sql(
                '''SELECT d.*,b.estado AS estado_bien,b.codigo_inventario FROM detalle_prestamo d
                JOIN bien_material b ON b.id_bien=d.id_bien
                WHERE d.id_prestamo=%s ORDER BY b.id_bien FOR UPDATE''',
                (identificador,),
            )
        return prestamo

    def consultar_prestamo(self, identificador):
        fila = self.consultar_sql(
            f'''SELECT p.*,CONCAT(per.nombres,' ',per.apellidos) AS solicitante,
            {ESTADO_SQL} AS estado_actual FROM prestamo p JOIN persona per ON per.dni=p.dni_persona
            WHERE p.id_prestamo=%s''',
            (identificador,),
            una=True,
        )
        if fila is None:
            return None
        fila['detalles'] = self.consultar_sql(
            f'''SELECT d.*,b.estado AS estado_bien,b.codigo_inventario,
            r.nombre AS recurso,po.plazo_maximo,po.unidad_plazo,po.permite_salida,s.id_sancion,s.estado AS estado_sancion,
            s.gravedad,s.causa AS causa_sancion,s.fecha_fin AS fecha_fin_sancion,
            CASE WHEN d.condicion_devolucion='DANADO' THEN {EVALUACION_DANIO_SQL} END AS evaluacion_danio,
            {SITUACION_BIEN_SQL} AS situacion_detalle,
            ultima.id_historial_estado AS movimiento_id,ultima.estado_anterior AS movimiento_anterior,
            ultima.estado_nuevo AS movimiento_nuevo,ultima.fecha AS movimiento_fecha,ultima.datos AS movimiento_datos
            FROM detalle_prestamo d JOIN bien_material b ON b.id_bien=d.id_bien
            JOIN recurso r ON r.id_recurso=b.id_recurso JOIN politica_prestamo po ON po.id_politica=d.id_politica
            LEFT JOIN sancion s ON s.id_sancion=(SELECT sx.id_sancion FROM sancion sx
                WHERE sx.id_detalle=d.id_detalle
                ORDER BY (sx.estado='ACTIVA') DESC,sx.id_sancion DESC LIMIT 1)
            LEFT JOIN historial_estado ultima ON d.fecha_devolucion IS NOT NULL
                AND ultima.id_historial_estado=(SELECT MAX(h.id_historial_estado) FROM historial_estado h
                    WHERE h.entidad='BIEN_MATERIAL' AND h.id_entidad=d.id_bien)
            WHERE d.id_prestamo=%s ORDER BY b.id_bien''',
            (identificador,),
        )
        fila['participantes'] = self.consultar_sql(
            '''SELECT pp.*,CONCAT(per.nombres,' ',per.apellidos) AS nombre
            FROM participante_prestamo pp JOIN persona per ON per.dni=pp.dni_persona
            WHERE pp.id_prestamo=%s ORDER BY per.apellidos,pp.id_participante''',
            (identificador,),
        )
        return fila

    def es_participante(self, prestamo, documento):
        return self.consultar_sql('''SELECT id_participante FROM participante_prestamo
            WHERE id_prestamo=%s AND dni_persona=%s FOR SHARE''', (prestamo, documento), una=True) is not None

    def es_operador_autorizable(self, documento):
        return self.consultar_sql('''SELECT u.id_usuario FROM usuario_sistema u
            JOIN persona p ON p.dni=u.dni_persona WHERE u.dni_persona=%s AND p.estado='ACTIVA'
            AND u.estado_cuenta='ACTIVA' AND u.rol IN ('ENCARGADO_PRESTAMOS','ADMINISTRADOR') FOR SHARE''',
            (documento,), una=True) is not None

    def guardar_autorizacion_propia(self, datos):
        return self.registrar_historial_estado(
            'AUTORIZACION_PROPIA', datos['id_prestamo_objetivo'], None, 'EMITIDA',
            datos['dni_administrador'], datos['motivo'], dni_objetivo=datos['dni_operador'],
            datos={'accion': datos['accion']},
        )

    def consultar_autorizacion_propia(self, identificador, documento, accion, prestamo):
        return self.consultar_sql('''SELECT a.id_historial_estado AS id_registro,
            a.dni_objetivo AS dni_operador,a.dni_responsable AS dni_administrador,a.observacion AS motivo
            FROM historial_estado a
            JOIN usuario_sistema administrador ON administrador.dni_persona=a.dni_responsable
            JOIN persona p ON p.dni=a.dni_responsable AND p.dni<>a.dni_objetivo
            WHERE a.entidad='AUTORIZACION_PROPIA' AND a.estado_nuevo='EMITIDA' AND a.dni_objetivo=%s
            AND a.id_historial_estado=%s
            AND a.datos->>'$.accion'=%s AND a.id_entidad<=>%s
            AND a.fecha>UTC_TIMESTAMP()-INTERVAL 1 DAY AND administrador.rol='ADMINISTRADOR'
            AND administrador.estado_cuenta='ACTIVA' AND p.estado='ACTIVA' FOR UPDATE OF a''',
            (documento, identificador, accion, prestamo), una=True)

    def consumir_autorizacion_propia(self, identificador, prestamo):
        self.ejecutar_escritura_sql('''UPDATE historial_estado
            SET estado_anterior='EMITIDA',estado_nuevo='UTILIZADA',
                datos=JSON_SET(datos,'$.fecha_uso',UTC_TIMESTAMP(),'$.id_prestamo_uso',%s)
            WHERE id_historial_estado=%s AND entidad='AUTORIZACION_PROPIA' AND estado_nuevo='EMITIDA' ''',
            (prestamo, identificador))
        if self._cursor.rowcount != 1:
            raise Conflicto('La autorización ya se utilizó.')

    def _consultar_bienes_pendientes(self, documentos, bloquear=False):
        pendientes = {documento: {} for documento in documentos}
        marcas = ','.join(['%s'] * len(documentos))
        # La lectura con bloqueo ve entregas confirmadas aunque la transacción ya haya leído al encargado.
        bloqueo = _BLOQUEO_COMPARTIDO if bloquear else ''
        for origen in ('prestamo', 'participante_prestamo'):
            filas = self.consultar_sql(
                f'''SELECT p.dni_persona,d.id_detalle,d.fecha_limite_devolucion<UTC_TIMESTAMP() AS vencido
                FROM {origen} p JOIN detalle_prestamo d ON d.id_prestamo=p.id_prestamo
                WHERE p.dni_persona IN ({marcas}) AND d.fecha_devolucion IS NULL
                AND d.fecha_regularizacion IS NULL''' + bloqueo,
                documentos,
            )
            for fila in filas:
                pendientes[fila['dni_persona']][fila['id_detalle']] = fila['vencido']
        return pendientes

    def _contar_reservas_activas(self, documentos, reserva_origen=None):
        # La creación de reservas bloquea primero a las personas afectadas.
        marcas = ','.join(['%s'] * len(documentos))
        participantes = ' OR '.join('JSON_CONTAINS(re.participantes,JSON_QUOTE(%s))' for _ in documentos)
        sql = f'''SELECT re.dni_persona, re.participantes FROM reserva re
            JOIN detalle_reserva dr ON dr.id_reserva=re.id_reserva
            WHERE (re.dni_persona IN ({marcas}) OR {participantes})
            AND re.estado IN (%s,%s)
            AND (re.fecha_limite_vencimiento IS NULL OR re.fecha_limite_vencimiento>UTC_TIMESTAMP())'''
        parametros = (*documentos, *documentos, *ESTADOS_PENDIENTES)
        if reserva_origen is not None:
            sql += ' AND re.id_reserva<>%s'
            parametros += (reserva_origen,)
        conteo = dict.fromkeys(documentos, 0)
        for fila in self.consultar_sql(sql, parametros):
            participantes = json.loads(fila['participantes'] or '[]')
            for documento in conteo.keys() & {fila['dni_persona'], *participantes}:
                conteo[documento] += 1
        return conteo

    def consultar_cupo_persona(self, persona: PersonaParaPrestamo, reserva_origen: int | None = None) -> CupoArticulos:
        documento = persona['dni']
        limite = self.consultar_sql('SELECT maximo_articulos FROM limite_articulos_prestamo '
                                    'WHERE tipo_persona=%s FOR SHARE', (persona['tipo'],), una=True)
        return CupoArticulos(limite=limite['maximo_articulos'] if limite else None,
                    pendientes=len(self._consultar_bienes_pendientes((documento,), bloquear=True)[documento]),
                    reservas=self._contar_reservas_activas((documento,), reserva_origen)[documento])

    def contar_disponibles_y_reservas_en_espera(self, recurso, solo_en_turno=False) -> tuple[int, int]:
        disponibles = self.consultar_sql(
            "SELECT id_bien FROM bien_material WHERE id_recurso=%s AND estado='DISPONIBLE' FOR SHARE",
            (recurso,),
        )
        esperas = self.consultar_sql(
            '''SELECT re.id_reserva FROM reserva re JOIN detalle_reserva dr ON dr.id_reserva=re.id_reserva
            WHERE dr.id_recurso=%s AND re.estado=%s
            AND (fecha_limite_vencimiento IS NULL OR fecha_limite_vencimiento>UTC_TIMESTAMP())'''
            + (' AND fecha_requerida<=UTC_TIMESTAMP()' if solo_en_turno else '') + _BLOQUEO_COMPARTIDO,
            (recurso, EN_ESPERA),
        )
        return len(disponibles), len(esperas)

    def consultar_datos_para_validar_prestamo(
        self, solicitud: SolicitudPrestamo, reserva_origen: int | None = None,
    ) -> DatosParaValidarPrestamo:
        ids = tuple(sorted(solicitud.bienes))
        marcas_bienes = ','.join(['%s'] * len(ids))
        # Descubrir los recursos aparte mantiene la lectura de cupos posterior a los bloqueos.
        recursos = tuple(sorted({fila['id_recurso'] for fila in RepositorioPrestamoSQL(self.conexion).consultar_sql(
            f'SELECT id_recurso FROM bien_material WHERE id_bien IN ({marcas_bienes})', ids
        )}))
        if recursos:
            marcas_recursos = ','.join(['%s'] * len(recursos))
            self.consultar_sql(f'SELECT id_recurso FROM recurso WHERE id_recurso IN ({marcas_recursos}) '
                               'ORDER BY id_recurso FOR UPDATE', recursos)
        documentos = tuple(sorted({*solicitud.solicitantes, solicitud.dni_encargado}))
        marcas = ','.join(['%s'] * len(documentos))
        personas = {
            p['dni']: p
            for p in self.consultar_sql(
                CONSULTA_PARA_PRESTAMO + f' WHERE p.dni IN ({marcas}) ORDER BY p.dni FOR UPDATE', documentos
            )
        }
        participantes = tuple(sorted(set(solicitud.solicitantes)))
        pendientes = self._consultar_bienes_pendientes(participantes, bloquear=True)
        reservas = self._contar_reservas_activas(participantes, reserva_origen)
        tipo = personas.get(solicitud.dni_persona, {}).get('tipo')
        limites = {
            fila['tipo_persona']: fila['maximo_articulos']
            for fila in self.consultar_sql('SELECT * FROM limite_articulos_prestamo FOR SHARE')
        }
        bienes = self.consultar_sql(
            f'''SELECT b.id_bien,b.id_recurso,b.estado,r.id_categoria FROM bien_material b
            JOIN recurso r ON r.id_recurso=b.id_recurso WHERE b.id_bien IN ({marcas_bienes})
            ORDER BY b.id_bien FOR UPDATE''',
            ids,
        )
        hay_reservas_con_prioridad = False
        if reserva_origen is None:
            for recurso, cantidad in sorted(Counter(bien['id_recurso'] for bien in bienes).items()):
                disponibles, en_espera = self.contar_disponibles_y_reservas_en_espera(recurso, solo_en_turno=True)
                if en_espera and disponibles - cantidad < en_espera:
                    hay_reservas_con_prioridad = True
                    break
        entregas = self.consultar_sql(
            f'''SELECT id_detalle FROM detalle_prestamo
            WHERE id_bien IN ({marcas_bienes}) AND fecha_devolucion IS NULL
            AND fecha_regularizacion IS NULL FOR UPDATE''',
            ids,
        )
        politicas = self.consultar_sql(
            'SELECT * FROM politica_prestamo WHERE tipo_persona=%s AND vigente=TRUE ORDER BY id_politica FOR SHARE',
            (tipo,),
        )
        configuracion = self.consultar_sql(
            'SELECT hora_apertura,hora_cierre,dias_atencion FROM configuracion_general '
            'WHERE id_configuracion=1 FOR SHARE',
            una=True,
        )
        return DatosParaValidarPrestamo(
            solicitantes={documento: SolicitanteEntrega(personas[documento], CupoArticulos(
                limites.get(personas[documento]['tipo']), len(pendientes[documento]), reservas[documento],
            )) for documento in participantes if documento in personas},
            hay_sancion_activa=self.sanciones.existen_sanciones_activas(participantes),
            hay_bienes_vencidos=any(any(bienes.values()) for bienes in pendientes.values()),
            bienes=[BienParaEntrega(b['id_bien'], EstadoBien(b['estado']), b['id_categoria']) for b in bienes],
            hay_entregas_pendientes=bool(entregas),
            hay_reservas_con_prioridad=hay_reservas_con_prioridad,
            politicas={p['id_categoria']: PoliticaPrestamo.desde_diccionario(p) for p in politicas},
            horario=HorarioAtencion(**configuracion) if configuracion else None,
            ahora=self.consultar_fecha_actual(),
        )

    def guardar_entrega_prestamo(
        self, prestamo: Prestamo,
    ) -> int:
        identificador = self.insertar_fila_sql(
            'prestamo',
            {
                'dni_persona': prestamo.dni_persona,
                'dni_encargado': prestamo.dni_encargado,
                'tipo_prestamo': prestamo.tipo_prestamo,
                'fecha_solicitud': prestamo.fecha_solicitud,
                'fecha_entrega': prestamo.fecha_entrega,
                'estado': prestamo.estado,
                'observaciones': prestamo.observaciones,
            },
        )
        for detalle in prestamo.detalles:
            self.insertar_fila_sql('detalle_prestamo', {
                'id_prestamo': identificador,
                'id_bien': detalle.id_bien,
                'id_politica': detalle.id_politica,
                'fecha_limite_devolucion': detalle.fecha_limite_devolucion,
                'condicion_entrega': detalle.condicion_entrega,
                'observaciones_entrega': detalle.observaciones_entrega,
            })
            self.bienes.cambiar_estado_bien_material(
                detalle.id_bien, detalle.estado_bien, EstadoBien.PRESTADO,
                f'Entrega del préstamo #{identificador}.', prestamo.dni_encargado,
            )
        if prestamo.tipo_prestamo is TipoPrestamo.GRUPAL:
            for participante in prestamo.participantes:
                self.insertar_fila_sql(
                    'participante_prestamo',
                    {
                        'id_prestamo': identificador,
                        'dni_persona': participante.dni_persona,
                    },
                )
        self.registrar_historial_estado(
            'PRESTAMO',
            identificador,
            None,
            prestamo.estado,
            prestamo.dni_encargado,
            'Entrega registrada.',
        )
        return identificador

    def consultar_politica_aplicada(self, identificador):
        return self.consultar_sql('SELECT * FROM politica_prestamo WHERE id_politica=%s',
                                  (identificador,), una=True)

    def guardar_devolucion(self, detalle, estado_bien, evaluacion_danio=None):
        self.ejecutar_escritura_sql(
            '''UPDATE detalle_prestamo SET fecha_devolucion=%s,dni_encargado_devolucion=%s,
            condicion_devolucion=%s,observaciones_devolucion=%s WHERE id_detalle=%s
            AND fecha_devolucion IS NULL AND fecha_regularizacion IS NULL''',
            (
                detalle.fecha_devolucion,
                detalle.dni_encargado_devolucion,
                detalle.condicion_devolucion,
                detalle.observaciones_devolucion,
                detalle.id_detalle,
            ),
        )
        if self._cursor.rowcount != 1:
            raise Conflicto('El detalle ya fue recibido.')
        nota = f'Recepción del préstamo #{detalle.id_prestamo}.'
        datos = {
            'evento': EVENTO_DEVOLUCION,
            'id_prestamo': detalle.id_prestamo,
            'id_detalle': detalle.id_detalle,
            'fecha_devolucion': detalle.fecha_devolucion.isoformat(),
        }
        if evaluacion_danio is not None:
            nota = f'{nota} {EVALUACIONES_DANIO[evaluacion_danio]}. {detalle.observaciones_devolucion}'
            datos['evaluacion_danio'] = evaluacion_danio
        self.bienes.cambiar_estado_bien_material(
            detalle.id_bien, detalle.estado_bien, estado_bien, nota[:255],
            detalle.dni_encargado_devolucion, datos=datos,
        )

        self._rechazar_ampliacion_pendiente(detalle.id_detalle, detalle.dni_encargado_devolucion)

    def consultar_evaluacion_danio(self, detalle: dict) -> str | None:
        fila = self.consultar_sql(
            _CONSULTA_EVALUACION_DANIO.format(bien='%s', detalle='%s', devolucion='%s') + _BLOQUEO_COMPARTIDO,
            (detalle['id_bien'], str(detalle['id_detalle']), detalle['fecha_devolucion'].isoformat()),
            una=True,
        )
        return fila['evaluacion'] if fila else None

    def _rechazar_ampliacion_pendiente(self, detalle, dni_operador):
        from repositorio.prestamos.repositorio_ampliacion_prestamo_sql import RepositorioAmpliacionPrestamoSQL

        ampliaciones = RepositorioAmpliacionPrestamoSQL(self.conexion, self._cursor)
        ampliaciones.rechazar_pendiente_del_detalle(detalle, dni_operador)

    def cerrar_detalle_por_reposicion(self, detalle, fecha, dni_operador):
        self.ejecutar_escritura_sql(
            '''UPDATE detalle_prestamo SET fecha_regularizacion=%s
            WHERE id_detalle=%s AND fecha_devolucion IS NULL AND fecha_regularizacion IS NULL''',
            (fecha, detalle),
        )
        if self._cursor.rowcount != 1:
            raise Conflicto('El detalle ya fue recibido o regularizado.')
        self._rechazar_ampliacion_pendiente(detalle, dni_operador)

    def consultar_ultimo_movimiento_bien(self, bien):
        return self.consultar_sql('''SELECT * FROM historial_estado WHERE entidad='BIEN_MATERIAL'
            AND id_entidad=%s ORDER BY id_historial_estado DESC LIMIT 1 FOR SHARE''', (bien,), una=True)

    def rectificar_devolucion(self, detalle, movimiento, motivo, dni_operador):
        if self.consultar_sql('''SELECT id_detalle FROM detalle_prestamo WHERE id_bien=%s
                AND fecha_devolucion IS NULL AND fecha_regularizacion IS NULL LIMIT 1 FOR UPDATE''',
                (detalle['id_bien'],), una=True):
            raise Conflicto('El bien tiene otro préstamo pendiente.')
        self.registrar_historial_estado(
            'RECTIFICACION_DEVOLUCION', detalle['id_detalle'], 'DEVUELTO', 'PENDIENTE', dni_operador, motivo,
            dni_objetivo=detalle['dni_encargado_devolucion'],
            datos={'fecha_devolucion_original': detalle['fecha_devolucion'].isoformat(sep=' '),
                   'condicion_original': detalle['condicion_devolucion'],
                   'observacion_original': detalle['observaciones_devolucion'],
                   'id_movimiento_original': movimiento['id_historial_estado']},
        )
        self.ejecutar_escritura_sql('''UPDATE detalle_prestamo SET fecha_devolucion=NULL,dni_encargado_devolucion=NULL,
            condicion_devolucion=NULL,observaciones_devolucion=NULL WHERE id_detalle=%s''', (detalle['id_detalle'],))
        self.bienes.cambiar_estado_bien_material(
            detalle['id_bien'], detalle['estado_bien'], movimiento['estado_anterior'],
            f'Rectificación: {motivo}'[:255], dni_operador,
        )

    def guardar_estado_prestamo(self, prestamo, nuevo, dni_operador, motivo):
        self.ejecutar_escritura_sql(
            'UPDATE prestamo SET estado=%s WHERE id_prestamo=%s', (nuevo, prestamo['id_prestamo'])
        )
        self.registrar_historial_estado(
            'PRESTAMO', prestamo['id_prestamo'], prestamo['estado'], nuevo, dni_operador, motivo
        )

    def registrar_perdida_bien_material(self, prestamo, detalle, dni_operador, motivo):
        self.bienes.cambiar_estado_bien_material(
            detalle['id_bien'], detalle['estado_bien'], EstadoBien.PERDIDO, motivo, dni_operador,
        )
        self.registrar_historial_estado(
            'PRESTAMO',
            prestamo['id_prestamo'],
            prestamo['estado'],
            prestamo['estado'],
            dni_operador,
            'Pérdida reportada; la devolución continúa pendiente.',
        )
        self._rechazar_ampliacion_pendiente(detalle['id_detalle'], dni_operador)
