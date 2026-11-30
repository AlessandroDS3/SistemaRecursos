"""Lecturas del historial. Cada consulta conserva el alcance exacto del sujeto."""

from dominio.compartido.validacion import NoEncontrado
from repositorio.base_datos.base_sql import RepositorioSQL
from repositorio.prestamos.repositorio_prestamo_sql import ESTADO_SQL, EVALUACION_DANIO_SQL, SITUACION_BIEN_SQL

TABLAS_DETALLE = '''FROM detalle_prestamo d
    JOIN prestamo p ON p.id_prestamo=d.id_prestamo
    JOIN persona per ON per.dni=p.dni_persona
    JOIN bien_material b ON b.id_bien=d.id_bien
    JOIN recurso r ON r.id_recurso=b.id_recurso'''
CONTEXTO_DETALLE = '''p.id_prestamo,p.dni_persona,p.tipo_prestamo,
    CONCAT(per.nombres,' ',per.apellidos) AS solicitante,
    b.codigo_inventario,r.nombre AS recurso'''
ALCANCE_PERSONA = '''(p.dni_persona=%s OR EXISTS (
    SELECT 1 FROM participante_prestamo pp
    WHERE pp.id_prestamo=p.id_prestamo AND pp.dni_persona=%s))'''


class RepositorioHistorialSQL(RepositorioSQL):
    def _buscar_personas_o_bienes_del_historial(self, filtro):
        termino = f'%{filtro.q}%'
        if filtro.tipo == 'historial_bien':
            return self.consultar_sql(
                '''SELECT b.codigo_inventario,b.estado,b.ubicacion,
                r.nombre AS recurso,c.nombre AS categoria
                FROM bien_material b JOIN recurso r ON r.id_recurso=b.id_recurso
                JOIN categoria_recurso c ON c.id_categoria=r.id_categoria
                WHERE b.codigo_inventario LIKE %s OR r.nombre LIKE %s
                ORDER BY r.nombre,b.codigo_inventario LIMIT 50''',
                (termino, termino),
            )
        return self.consultar_sql(
            '''SELECT p.dni,p.nombres,p.apellidos,p.estado,e.cui,
            CONCAT(p.nombres,' ',p.apellidos) AS nombre_completo
            FROM persona p LEFT JOIN estudiante e ON e.dni=p.dni
            WHERE p.dni LIKE %s OR e.cui LIKE %s
                OR CONCAT(p.nombres,' ',p.apellidos) LIKE %s
                OR CONCAT(p.apellidos,' ',p.nombres) LIKE %s
            ORDER BY p.apellidos,p.nombres,p.dni LIMIT 50''',
            (termino,) * 4,
        )

    def consultar_historial(self, filtro, solo_prestamos=False):
        resultado = dict(
            sujeto=None,
            coincidencias=[],
            prestamos=[],
            historial_prestamos=[],
            rectificaciones_devolucion=[],
            historial_bienes=[],
            incidencias_historicas=[],
            sanciones=[],
            historial_sanciones=[],
            ampliaciones=[],
            otros_eventos=[],
            reservas=[],
            historial_reservas=[],
        )
        por_bien = filtro.tipo == 'historial_bien'
        valor = filtro.codigo_inventario if por_bien else filtro.dni_persona
        if not valor:
            if filtro.q and not solo_prestamos:
                resultado['coincidencias'] = self._buscar_personas_o_bienes_del_historial(filtro)
            return resultado
        if por_bien:
            sujeto = self.consultar_sql(
                '''SELECT b.*,r.nombre AS recurso,c.nombre AS categoria
                FROM bien_material b JOIN recurso r ON r.id_recurso=b.id_recurso
                JOIN categoria_recurso c ON c.id_categoria=r.id_categoria
                WHERE b.codigo_inventario=%s''',
                (valor,),
                una=True,
            )
        else:
            sujeto = self.consultar_sql(
                '''SELECT p.dni,p.nombres,p.apellidos,p.estado,e.cui,
                CONCAT(p.nombres,' ',p.apellidos) AS nombre_completo
                FROM persona p LEFT JOIN estudiante e ON e.dni=p.dni
                WHERE p.dni=%s''',
                (valor,),
                una=True,
            )
        if sujeto is None:
            raise NoEncontrado('No se encontró el bien o la persona seleccionada.')
        resultado['sujeto'] = sujeto
        resultado['dni_consultado'] = valor if not por_bien and not solo_prestamos else None
        if por_bien:
            alcance, parametros = 'd.id_bien=%s', (sujeto['id_bien'],)
            alcance_prestamo = '''EXISTS (SELECT 1 FROM detalle_prestamo dp
                WHERE dp.id_prestamo=p.id_prestamo AND dp.id_bien=%s)'''
        else:
            alcance, parametros = ALCANCE_PERSONA, (valor, valor)
            alcance_prestamo = alcance

        alcance_personal, parametros_personales = alcance, parametros
        if not por_bien and not solo_prestamos:
            alcance = f"""({ALCANCE_PERSONA} OR p.dni_encargado=%s
                OR EXISTS (SELECT 1 FROM detalle_prestamo x WHERE x.id_prestamo=p.id_prestamo
                    AND x.dni_encargado_devolucion=%s)
                OR EXISTS (SELECT 1 FROM solicitud_ampliacion a JOIN detalle_prestamo x ON x.id_detalle=a.id_detalle
                    WHERE x.id_prestamo=p.id_prestamo AND a.dni_resolucion=%s))"""
            parametros = (valor,) * 5
            alcance_prestamo = alcance

        resultado['prestamos'] = self.consultar_sql(
            f'''SELECT d.*,p.fecha_entrega,
            (SELECT GROUP_CONCAT(pp.dni_persona) FROM participante_prestamo pp WHERE pp.id_prestamo=p.id_prestamo) AS participantes_dni,
            p.observaciones AS observaciones_prestamo,p.dni_encargado,
            {CONTEXTO_DETALLE},{ESTADO_SQL} AS estado_prestamo_actual,b.estado AS estado_bien,
            recepcion.estado_anterior AS estado_anterior_devolucion,
            recepcion.estado_nuevo AS estado_nuevo_devolucion,
            CONCAT(ent.nombres,' ',ent.apellidos) AS entregado_por,
            CONCAT(dev.nombres,' ',dev.apellidos) AS recibido_por,
            {SITUACION_BIEN_SQL} AS situacion,{EVALUACION_DANIO_SQL} AS evaluacion_danio
            {TABLAS_DETALLE}
            LEFT JOIN historial_estado recepcion ON recepcion.id_historial_estado=(
                SELECT MAX(m.id_historial_estado) FROM historial_estado m
                WHERE m.entidad='BIEN_MATERIAL' AND m.id_entidad=d.id_bien
                AND m.datos->>'$.evento'='DEVOLUCION'
                AND m.datos->>'$.id_prestamo'=CAST(p.id_prestamo AS CHAR)
                AND m.datos->>'$.id_detalle'=CAST(d.id_detalle AS CHAR)
                AND m.datos->>'$.fecha_devolucion'=REPLACE(CAST(d.fecha_devolucion AS CHAR),' ','T')
            )
            LEFT JOIN persona ent ON ent.dni=p.dni_encargado
            LEFT JOIN persona dev ON dev.dni=d.dni_encargado_devolucion
            WHERE {alcance} ORDER BY p.fecha_entrega DESC,p.id_prestamo DESC,d.id_detalle''',
            parametros,
        )

        alcance_evento, parametros_evento = (alcance_prestamo if por_bien else alcance_personal), parametros_personales
        if not por_bien and not solo_prestamos:
            alcance_evento = f'({alcance_personal} OR h.dni_responsable=%s OR h.dni_objetivo=%s)'
            parametros_evento += (valor, valor)
        resultado['historial_prestamos'] = self.consultar_sql(
            f'''SELECT h.*,
            p.id_prestamo,p.dni_persona,p.tipo_prestamo,
            solicitud.id_detalle AS id_detalle_solicitud,
            CONCAT(per.nombres,' ',per.apellidos) AS solicitante,
            CONCAT(reg.nombres,' ',reg.apellidos) AS registrado_por
            FROM historial_estado h JOIN prestamo p ON p.id_prestamo=h.id_entidad
            JOIN persona per ON per.dni=p.dni_persona
            LEFT JOIN persona reg ON reg.dni=h.dni_responsable
            LEFT JOIN solicitud_ampliacion solicitud
                ON h.estado_nuevo='SOLICITUD_RECHAZADA' AND h.datos->>'$.id_detalle' IS NULL
                AND EXISTS (SELECT 1 FROM detalle_prestamo origen
                    WHERE origen.id_detalle=solicitud.id_detalle AND origen.id_prestamo=p.id_prestamo)
                AND solicitud.id_solicitud=CAST(REGEXP_SUBSTR(REGEXP_SUBSTR(h.observacion, '^Solicitud( de ampliación)? #[0-9]+'), '[0-9]+$') AS UNSIGNED)
            WHERE h.entidad='PRESTAMO' AND {alcance_evento}
            ORDER BY h.fecha,h.id_historial_estado''',
            parametros_evento,
        )

        alcance_evento, parametros_evento = alcance_personal, parametros_personales
        if not por_bien and not solo_prestamos:
            alcance_evento = f'({alcance_personal} OR h.dni_responsable=%s OR h.dni_objetivo=%s)'
            parametros_evento += (valor, valor)
        resultado['rectificaciones_devolucion'] = self.consultar_sql(
            f'''SELECT h.*,d.id_detalle,{CONTEXTO_DETALLE},
            CONCAT(reg.nombres,' ',reg.apellidos) AS registrado_por,
            CONCAT(rec.nombres,' ',rec.apellidos) AS receptor_original
            {TABLAS_DETALLE}
            JOIN historial_estado h ON h.entidad='RECTIFICACION_DEVOLUCION' AND h.id_entidad=d.id_detalle
            LEFT JOIN persona reg ON reg.dni=h.dni_responsable
            LEFT JOIN persona rec ON rec.dni=h.dni_objetivo
            WHERE {alcance_evento} ORDER BY h.fecha,h.id_historial_estado''',
            parametros_evento,
        )

        alcance_evento, parametros_evento = alcance_personal, parametros_personales
        if not por_bien and not solo_prestamos:
            alcance_evento = f'({alcance_personal} OR h.dni_responsable=%s OR h.dni_objetivo=%s)'
            parametros_evento += (valor, valor)
        resultado['incidencias_historicas'] = self.consultar_sql(
            f'''SELECT h.*,{CONTEXTO_DETALLE},
            h.datos->>'$.id_incidencia' AS id_incidencia,h.datos->>'$.causa' AS causa,
            CONCAT(reg.nombres,' ',reg.apellidos) AS registrado_por
            {TABLAS_DETALLE} JOIN historial_estado h ON h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=d.id_detalle
            LEFT JOIN persona reg ON reg.dni=h.dni_responsable
            WHERE {alcance_evento} ORDER BY h.fecha,h.id_historial_estado''',
            parametros_evento,
        )
        resultado['sanciones'] = self.consultar_sql(
            f'''SELECT s.*,{CONTEXTO_DETALLE},
            CONCAT(lev.nombres,' ',lev.apellidos) AS cerrado_por
            {TABLAS_DETALLE} JOIN sancion s ON s.id_detalle=d.id_detalle
            LEFT JOIN persona lev ON lev.dni=s.dni_cierre
            WHERE {alcance_personal} ORDER BY s.fecha,s.id_sancion''',
            parametros_personales,
        )
        resultado['sanciones_administradas'] = []
        if not por_bien and not solo_prestamos:
            resultado['sanciones_administradas'] = self.consultar_sql(
                f"""SELECT s.*,{CONTEXTO_DETALLE},
                CONCAT(lev.nombres,' ',lev.apellidos) AS cerrado_por,
                CONCAT(reg.nombres,' ',reg.apellidos) AS regularizado_por
                {TABLAS_DETALLE} JOIN sancion s ON s.id_detalle=d.id_detalle
                LEFT JOIN persona lev ON lev.dni=s.dni_cierre
                LEFT JOIN persona reg ON reg.dni=s.dni_regularizacion
                WHERE s.dni_regularizacion=%s OR s.dni_cierre=%s""", (valor, valor))
        alcance_evento, parametros_evento = alcance_personal, parametros_personales
        if not por_bien and not solo_prestamos:
            alcance_evento = f'({alcance_personal} OR h.dni_responsable=%s OR h.dni_objetivo=%s)'
            parametros_evento += (valor, valor)
        resultado['historial_sanciones'] = self.consultar_sql(
            f'''SELECT h.*,
            s.id_sancion,{CONTEXTO_DETALLE},
            CONCAT(reg.nombres,' ',reg.apellidos) AS registrado_por
            {TABLAS_DETALLE} JOIN sancion s ON s.id_detalle=d.id_detalle
            JOIN historial_estado h ON h.entidad='SANCION' AND h.id_entidad=s.id_sancion
            LEFT JOIN persona reg ON reg.dni=h.dni_responsable
            WHERE {alcance_evento} ORDER BY h.fecha,h.id_historial_estado''',
            parametros_evento,
        )

        # Un usuario solo ve eventos de sus préstamos. Los cambios generales del
        # bien podrían pertenecer a otra persona y no forman parte de esta lectura.
        if por_bien:
            resultado['historial_bienes'] = self.consultar_sql(
                '''SELECT h.*,
                h.datos->>'$.entregado_a' AS entregado_a,
                b.codigo_inventario,r.nombre AS recurso,
                CONCAT(reg.nombres,' ',reg.apellidos) AS registrado_por
                FROM historial_estado h JOIN bien_material b ON b.id_bien=h.id_entidad
                JOIN recurso r ON r.id_recurso=b.id_recurso
                LEFT JOIN persona reg ON reg.dni=h.dni_responsable
                WHERE h.entidad='BIEN_MATERIAL' AND b.id_bien=%s
                ORDER BY h.fecha,h.id_historial_estado''',
                parametros,
            )
        if not solo_prestamos:
            condicion = ('linea.id_bien=%s' if por_bien else
                         '(re.dni_persona=%s OR JSON_CONTAINS(re.participantes,JSON_QUOTE(%s)))')
            seleccion = (sujeto['id_bien'],) if por_bien else (valor, valor)
            if not por_bien:
                condicion = f"({condicion} OR EXISTS (SELECT 1 FROM historial_estado h WHERE h.entidad='RESERVA' AND h.id_entidad=re.id_reserva AND (h.dni_responsable=%s OR h.dni_objetivo=%s)))"
                seleccion += (valor, valor)
            tablas_reserva = '''FROM reserva re
                JOIN detalle_reserva linea ON linea.id_reserva=re.id_reserva
                JOIN persona per ON per.dni=re.dni_persona
                JOIN recurso r ON r.id_recurso=linea.id_recurso
                LEFT JOIN bien_material b ON b.id_bien=linea.id_bien'''
            resultado['reservas'] = self.consultar_sql(
                f'''SELECT re.id_reserva,re.dni_persona,re.participantes,
                re.fecha_solicitud,re.fecha_requerida,re.estado,re.observaciones,
                CONCAT(per.nombres,' ',per.apellidos) AS solicitante,
                r.nombre AS recurso,b.codigo_inventario
                {tablas_reserva} WHERE {condicion}
                ORDER BY re.fecha_solicitud,re.id_reserva,linea.id_detalle_reserva''',
                seleccion,
            )
            condicion_historial = ('EXISTS(SELECT 1 FROM detalle_reserva d WHERE d.id_reserva=re.id_reserva '
                                   'AND d.id_bien=%s)' if por_bien else condicion)
            resultado['historial_reservas'] = self.consultar_sql(
                f'''SELECT h.*,
                re.id_reserva,re.dni_persona,re.participantes,
                CONCAT(per.nombres,' ',per.apellidos) AS solicitante,
                CONCAT(reg.nombres,' ',reg.apellidos) AS registrado_por
                FROM reserva re JOIN persona per ON per.dni=re.dni_persona
                JOIN historial_estado h ON h.entidad='RESERVA' AND h.id_entidad=re.id_reserva
                LEFT JOIN persona reg ON reg.dni=h.dni_responsable
                WHERE {condicion_historial} ORDER BY h.fecha,h.id_historial_estado''',
                seleccion,
            )
        if not solo_prestamos:
            condicion_ampliacion = 'd.id_bien=%s' if por_bien else f'({ALCANCE_PERSONA} OR a.dni_solicitante=%s OR a.dni_resolucion=%s)'
            resultado['ampliaciones'] = self.consultar_sql(
                f"""SELECT a.*, {CONTEXTO_DETALLE},
                CONCAT(res.nombres,' ',res.apellidos) AS resuelto_por
                {TABLAS_DETALLE} JOIN solicitud_ampliacion a ON a.id_detalle=d.id_detalle
                LEFT JOIN persona res ON res.dni=a.dni_resolucion
                WHERE {condicion_ampliacion} ORDER BY a.fecha_solicitud,a.id_solicitud""",
                (sujeto['id_bien'],) if por_bien else (valor,) * 4,
            )
            if not por_bien:
                resultado['otros_eventos'] = self.consultar_sql(
                    """SELECT h.*, CONCAT(reg.nombres,' ',reg.apellidos) AS registrado_por
                    FROM historial_estado h LEFT JOIN persona reg ON reg.dni=h.dni_responsable
                    WHERE (h.dni_responsable=%s OR h.dni_objetivo=%s)
                    AND h.entidad NOT IN ('PRESTAMO','RESERVA','SANCION','RECTIFICACION_DEVOLUCION','INCIDENCIA_HISTORICA')
                    ORDER BY h.fecha,h.id_historial_estado""", (valor, valor))
        return resultado
