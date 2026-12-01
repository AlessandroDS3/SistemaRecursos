from dataclasses import asdict

from dominio.gestion_control.sancion import Sancion
from repositorio.base_datos.base_sql import RepositorioSQL

TABLAS = '''FROM sancion s JOIN detalle_prestamo d ON d.id_detalle=s.id_detalle
    JOIN bien_material b ON b.id_bien=d.id_bien
    JOIN recurso r ON r.id_recurso=b.id_recurso
    JOIN politica_prestamo po ON po.id_politica=d.id_politica
    JOIN prestamo pr ON pr.id_prestamo=d.id_prestamo
    JOIN persona p ON p.dni=pr.dni_persona'''
CAMPOS = '''s.*,d.id_prestamo,d.id_bien,d.id_politica,
    d.fecha_limite_devolucion,d.fecha_devolucion,d.condicion_devolucion,
    d.fecha_regularizacion AS fecha_cierre_regularizacion,b.estado AS estado_bien,
    b.codigo_inventario,b.identificador_sistema,r.nombre AS recurso,r.id_recurso,po.permite_salida,
    pr.dni_persona,CONCAT(p.nombres,' ',p.apellidos) AS solicitante'''

CAMPOS_EDITABLES = (
    'causa', 'gravedad', 'fecha_inicio_nivel', 'fecha_fin', 'motivo', 'estado',
    'fecha_regularizacion', 'tipo_regularizacion', 'dni_regularizacion',
    'observacion_regularizacion', 'id_bien_reposicion', 'fecha_cierre',
    'dni_cierre', 'justificacion_cierre', 'fecha_recuperacion_original',
)

# Una sanción activa ocupa el único lugar del detalle. Un retraso ya tratado
# también cuenta si la sanción cambió de causa o se migró desde una incidencia.
SANCION_QUE_IMPIDE_RETRASO_SQL = """SELECT 1 FROM sancion s WHERE s.id_detalle={detalle} AND (
    s.estado='ACTIVA' OR s.causa='RETRASO'
    OR EXISTS(SELECT 1 FROM historial_estado h WHERE h.entidad='SANCION' AND h.id_entidad=s.id_sancion
        AND (h.datos->>'$.causa'='RETRASO' OR h.datos->>'$.causa_anterior'='RETRASO'
            OR (h.estado_anterior IS NULL AND h.estado_nuevo='ACTIVA'
                AND h.observacion='Aplicación de sanción LEVE: Devolución fuera de plazo')){bloqueo})
    OR EXISTS(SELECT 1 FROM historial_estado h WHERE h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=s.id_detalle
        AND h.datos->>'$.id_sancion'=CAST(s.id_sancion AS CHAR)
        AND h.datos->>'$.causa'='RETRASO'{bloqueo})
)"""


class RepositorioSancionSQL(RepositorioSQL):
    def consultar_configuracion_sanciones(self, bloquear=False):
        return self.consultar_sql(
            '''SELECT dias_leve,dias_grave,dias_espera_perdida
            FROM configuracion_general WHERE id_configuracion=1'''
            + (' FOR UPDATE' if bloquear else ''), una=True,
        )

    def guardar_configuracion_sanciones(self, datos):
        self.ejecutar_escritura_sql(
            '''UPDATE configuracion_general SET dias_leve=%s,dias_grave=%s,
            dias_espera_perdida=%s WHERE id_configuracion=1''',
            tuple(datos[k] for k in ('dias_leve', 'dias_grave', 'dias_espera_perdida')),
        )

    def consultar_detalle_sancion(self, identificador, bloquear=False):
        fila = self.consultar_sql(
            'SELECT ' + CAMPOS + ''', d.dni_encargado_devolucion, reposicion.id_recurso AS id_recurso_reposicion,
            reposicion.codigo_inventario AS codigo_inventario_reposicion,
            reposicion.identificador_sistema AS identificador_sistema_reposicion ''' + TABLAS + '''
            LEFT JOIN bien_material reposicion ON reposicion.id_bien=s.id_bien_reposicion
            WHERE s.id_sancion=%s'''
            + (' FOR UPDATE OF s' if bloquear else ''), (identificador,), una=True,
        )
        if fila is not None and not bloquear:
            fila['participantes'] = self.consultar_sql(
                '''SELECT pp.dni_persona,CONCAT(p.nombres,' ',p.apellidos) AS nombre
                FROM participante_prestamo pp JOIN persona p ON p.dni=pp.dni_persona
                WHERE pp.id_prestamo=%s AND pp.dni_persona<>%s ORDER BY p.apellidos,p.nombres''',
                (fila['id_prestamo'], fila['dni_persona']),
            )
        return fila

    def consultar_sanciones(self, filtros=None):
        filtros = filtros or {}
        sql = 'SELECT ' + CAMPOS + ' ' + TABLAS + ' WHERE 1=1'
        parametros = []
        if filtros.get('estado'):
            sql += ' AND s.estado=%s'
            parametros.append(filtros['estado'])
        if filtros.get('q'):
            consulta = filtros['q']
            busqueda = f'%{consulta}%'
            sql += ''' AND (CONCAT(p.nombres,' ',p.apellidos) LIKE %s OR p.dni LIKE %s OR d.id_prestamo=%s
                OR EXISTS(SELECT 1 FROM participante_prestamo pp JOIN persona participante ON participante.dni=pp.dni_persona
                    WHERE pp.id_prestamo=d.id_prestamo AND (participante.dni LIKE %s
                        OR CONCAT(participante.nombres,' ',participante.apellidos) LIKE %s)))'''
            parametros.extend((busqueda, busqueda, consulta if consulta.isdigit() else 0, busqueda, busqueda))
        return self.consultar_sql(sql + ' ORDER BY s.fecha DESC,s.id_sancion DESC', parametros)

    def consultar_sancion(self, identificador, bloquear=False) -> Sancion | None:
        fila = self.consultar_sql(
            'SELECT * FROM sancion WHERE id_sancion=%s'
            + (' FOR UPDATE' if bloquear else ''),
            (identificador,),
            una=True,
        )
        return Sancion.desde_diccionario(fila) if fila is not None else None

    def existen_sanciones_activas(self, documentos):
        documentos = tuple(sorted(set(documentos)))
        marcas = ','.join(['%s'] * len(documentos))
        if not documentos:
            return False
        filas = self.consultar_sql(
            f'''SELECT s.id_sancion FROM sancion s
            JOIN detalle_prestamo d ON d.id_detalle=s.id_detalle JOIN prestamo pr ON pr.id_prestamo=d.id_prestamo
            WHERE s.estado='ACTIVA' AND (pr.dni_persona IN ({marcas}) OR EXISTS (
                SELECT 1 FROM participante_prestamo pp WHERE pp.id_prestamo=pr.id_prestamo
                AND pp.dni_persona IN ({marcas}))) FOR UPDATE''',
            documentos * 2,
        )
        return bool(filas)

    def consultar_sancion_por_detalle_prestamo(self, detalle, causa=None) -> Sancion | None:
        sql = 'SELECT * FROM sancion WHERE id_detalle=%s'
        parametros = (detalle,)
        if causa is not None:
            sql += ' AND causa=%s'
            parametros += (causa,)
        fila = self.consultar_sql(
            sql + " ORDER BY (estado='ACTIVA') DESC,id_sancion DESC LIMIT 1 FOR UPDATE", parametros,
            una=True,
        )
        return Sancion.desde_diccionario(fila) if fila is not None else None

    def registrar_sancion(self, sancion: Sancion) -> int:
        datos = asdict(sancion)
        datos.pop('id_sancion')
        datos.update(datos.pop('configuracion'))
        return self.insertar_fila_sql('sancion', datos)

    def hay_sancion_que_impide_retraso(self, detalle: int) -> bool:
        sql = SANCION_QUE_IMPIDE_RETRASO_SQL.format(detalle='%s', bloqueo=' FOR SHARE')
        return self.consultar_sql(sql + ' LIMIT 1 FOR UPDATE', (detalle,), una=True) is not None

    def guardar_sancion(self, sancion: Sancion) -> None:
        self.guardar_cambios_sancion(sancion.id_sancion, {k: getattr(sancion, k) for k in CAMPOS_EDITABLES})

    def guardar_cambios_sancion(self, identificador, datos):
        if not datos or set(datos).difference(CAMPOS_EDITABLES):
            raise ValueError('Campos de sanción inválidos.')
        self.ejecutar_escritura_sql('UPDATE sancion SET ' + ','.join(k + '=%s' for k in datos)
                      + ' WHERE id_sancion=%s', (*datos.values(), identificador))

    def consultar_detalles_de_prestamo_vencidos(self):
        sanciones = SANCION_QUE_IMPIDE_RETRASO_SQL.format(detalle='d.id_detalle', bloqueo='')
        return self.consultar_sql(f'''SELECT d.id_detalle,d.id_prestamo FROM detalle_prestamo d
            WHERE d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL
            AND d.fecha_limite_devolucion<UTC_TIMESTAMP()
            AND NOT EXISTS({sanciones})
            ORDER BY d.id_prestamo,d.id_detalle LIMIT 100''')

    def consultar_sanciones_para_registrar_cumplimiento(self):
        return self.consultar_sql('''SELECT d.id_prestamo,s.id_sancion FROM sancion s
            JOIN detalle_prestamo d ON d.id_detalle=s.id_detalle
            WHERE s.estado='ACTIVA' AND s.gravedad<>'MUY_GRAVE'
            AND s.fecha_regularizacion IS NOT NULL AND s.fecha_fin<=UTC_TIMESTAMP()
            ORDER BY s.id_sancion LIMIT 100''')

    @property
    def prestamos(self):
        from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL
        return RepositorioPrestamoSQL(self.conexion, self._cursor)

    @property
    def bienes(self):
        from repositorio.recursos.repositorio_bien_material_sql import RepositorioBienMaterialSQL
        return RepositorioBienMaterialSQL(self.conexion, self._cursor)
