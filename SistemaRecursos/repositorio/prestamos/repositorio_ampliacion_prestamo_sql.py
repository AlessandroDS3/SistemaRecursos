from datetime import datetime

from dominio.compartido.validacion import Conflicto
from dominio.gestion_control.politica_prestamo import HorarioAtencion, PoliticaPrestamo
from dominio.gestion_prestamos.ampliacion_prestamo import (
    DatosParaValidarAmpliacion, RestriccionesAmpliacion,
)
from dominio.gestion_prestamos.prestamo import DetallePrestamo, Prestamo
from dominio.gestion_prestamos.solicitud_ampliacion import SolicitudAmpliacion
from repositorio.base_datos.base_sql import RepositorioSQL
from repositorio.personas_usuarios.repositorio_persona_sql import CONSULTA_PARA_PRESTAMO
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL


class RepositorioAmpliacionPrestamoSQL(RepositorioSQL):
    def consultar_datos_para_ampliar(self, prestamo: int, detalle: int) -> DatosParaValidarAmpliacion:
        recurso = self.consultar_sql(
            '''SELECT b.id_recurso FROM detalle_prestamo d JOIN bien_material b ON b.id_bien=d.id_bien
            WHERE d.id_prestamo=%s AND d.id_detalle=%s''', (prestamo, detalle), una=True,
        )
        if recurso:
            self.consultar_sql('SELECT id_recurso FROM recurso WHERE id_recurso=%s FOR UPDATE',
                               (recurso['id_recurso'],), una=True)
        cabecera = self.consultar_sql(
            'SELECT id_prestamo,dni_persona,estado FROM prestamo WHERE id_prestamo=%s FOR UPDATE',
            (prestamo,), una=True,
        )
        if cabecera is None:
            return DatosParaValidarAmpliacion()
        cabecera = Prestamo.desde_diccionario(cabecera)
        fila = self.consultar_sql(
            '''SELECT d.*,b.estado AS estado_bien,b.id_recurso FROM detalle_prestamo d
            JOIN bien_material b ON b.id_bien=d.id_bien WHERE d.id_prestamo=%s AND d.id_detalle=%s FOR UPDATE''',
            (prestamo, detalle),
            una=True,
        )
        if fila is None:
            return DatosParaValidarAmpliacion(prestamo=cabecera)
        politica = self.consultar_sql(
            'SELECT * FROM politica_prestamo WHERE id_politica=%s FOR UPDATE',
            (fila['id_politica'],),
            una=True,
        )
        horario = self.consultar_sql(
            'SELECT hora_apertura,hora_cierre,dias_atencion FROM configuracion_general '
            'WHERE id_configuracion=1 FOR UPDATE',
            una=True,
        )
        bien = DetallePrestamo.desde_diccionario(fila)
        return DatosParaValidarAmpliacion(
            prestamo=cabecera, detalle=bien, politica=PoliticaPrestamo.desde_diccionario(politica) if politica else None,
            horario=HorarioAtencion.desde_diccionario(horario) if horario else None,
        )

    def consultar_restricciones_ampliacion(
        self, prestamo: Prestamo, recurso: int,
    ) -> RestriccionesAmpliacion:
        documentos = {prestamo.dni_persona}
        documentos.update(fila['dni_persona'] for fila in self.consultar_sql(
            'SELECT dni_persona FROM participante_prestamo WHERE id_prestamo=%s FOR SHARE',
            (prestamo.id_prestamo,),
        ))
        documentos = tuple(sorted(documentos))
        marcas = ','.join(['%s'] * len(documentos))
        personas = self.consultar_sql(
            CONSULTA_PARA_PRESTAMO + f' WHERE p.dni IN ({marcas}) ORDER BY p.dni FOR SHARE', documentos,
        )
        prestamos = RepositorioPrestamoSQL(self.conexion, self._cursor)
        disponibles, en_espera = prestamos.contar_disponibles_y_reservas_en_espera(recurso)
        return RestriccionesAmpliacion(
            personas=personas, sancion=prestamos.sanciones.existen_sanciones_activas(documentos),
            reservas_sin_bien=en_espera > disponibles,
        )

    # Solicitudes del usuario (AMP-01)

    def es_participante(self, prestamo: int, documento: str) -> bool:
        return RepositorioPrestamoSQL(self.conexion, self._cursor).es_participante(prestamo, documento)

    def registrar_solicitud_ampliacion(self, solicitud: SolicitudAmpliacion) -> int:
        return self.ejecutar_escritura_sql(
            '''INSERT INTO solicitud_ampliacion(id_prestamo,id_detalle,dni_solicitante,cantidad,
            unidad,motivo,fecha_solicitud,fecha_limite_anterior)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s)''',
            (solicitud.id_prestamo, solicitud.id_detalle, solicitud.dni_solicitante,
             solicitud.cantidad, solicitud.unidad, solicitud.motivo,
             solicitud.fecha_solicitud, solicitud.fecha_limite_anterior),
        )

    def consultar_solicitud_ampliacion(self, identificador, bloquear=False):
        return self.consultar_sql(
            'SELECT s.*,d.id_prestamo FROM solicitud_ampliacion s '
            'JOIN detalle_prestamo d ON d.id_detalle=s.id_detalle WHERE s.id_solicitud=%s'
            + (' FOR UPDATE' if bloquear else ''),
            (identificador,),
            una=True,
        )

    def consultar_solicitud_pendiente_del_detalle(self, detalle: int) -> dict | None:
        return self.consultar_sql(
            'SELECT s.*,d.id_prestamo FROM solicitud_ampliacion s '
            'JOIN detalle_prestamo d ON d.id_detalle=s.id_detalle '
            'WHERE s.id_detalle=%s AND s.pendiente=1 FOR UPDATE',
            (detalle,), una=True,
        )

    def consultar_solicitudes_ampliacion(self, estado=None, prestamo=None, *, dni_operador=None):
        condiciones, parametros = [], []
        participacion = 'FALSE'
        if dni_operador is not None:
            participacion = '''(prestamo.dni_persona=%s OR EXISTS (
                SELECT 1 FROM participante_prestamo pp
                WHERE pp.id_prestamo=prestamo.id_prestamo AND pp.dni_persona=%s
            ))'''
            parametros.extend((dni_operador, dni_operador))
        if estado:
            condiciones.append('s.estado=%s')
            parametros.append(estado)
        if prestamo:
            condiciones.append('d.id_prestamo=%s')
            parametros.append(prestamo)
        sql = f'''SELECT s.*,d.id_prestamo,b.codigo_inventario,r.nombre AS recurso,d.fecha_limite_devolucion,
            d.fecha_devolucion,d.fecha_regularizacion,
            {participacion} AS operador_participa,
            CONCAT(p.nombres,' ',p.apellidos) AS solicitante,
            CONCAT(pr.nombres,' ',pr.apellidos) AS resuelto_por
            FROM solicitud_ampliacion s
            JOIN detalle_prestamo d ON d.id_detalle=s.id_detalle
            JOIN prestamo prestamo ON prestamo.id_prestamo=d.id_prestamo
            JOIN bien_material b ON b.id_bien=d.id_bien
            JOIN recurso r ON r.id_recurso=b.id_recurso
            JOIN persona p ON p.dni=s.dni_solicitante
            LEFT JOIN persona pr ON pr.dni=s.dni_resolucion'''
        if condiciones:
            sql += ' WHERE ' + ' AND '.join(condiciones)
        sql += " ORDER BY s.estado<>'PENDIENTE', s.fecha_solicitud DESC, s.id_solicitud DESC"
        if prestamo is None:
            sql += ' LIMIT 200'
        return self.consultar_sql(sql, parametros)

    def contar_solicitudes_ampliacion_pendientes(self) -> int:
        fila = self.consultar_sql(
            "SELECT COUNT(*) AS total FROM solicitud_ampliacion WHERE estado='PENDIENTE'", una=True,
        )
        return fila['total']

    def resolver_solicitud_ampliacion(self, solicitud: SolicitudAmpliacion) -> None:
        self.ejecutar_escritura_sql(
            """UPDATE solicitud_ampliacion SET estado=%s,fecha_resolucion=%s,
            dni_resolucion=%s,fecha_limite_nueva=%s,observacion_resolucion=%s
            WHERE id_solicitud=%s AND estado='PENDIENTE'""",
            (solicitud.estado, solicitud.fecha_resolucion, solicitud.dni_resolucion,
             solicitud.fecha_limite_nueva, solicitud.observacion_resolucion, solicitud.id_solicitud),
        )
        if self._cursor.rowcount != 1:
            raise Conflicto('La solicitud ya fue resuelta. Recarga la lista.')

    def consultar_detalles_con_solicitudes_improcedentes(self, prestamo: int | None = None) -> list[int]:
        sql = '''SELECT s.id_detalle FROM solicitud_ampliacion s
            JOIN detalle_prestamo d ON d.id_detalle=s.id_detalle
            JOIN bien_material b ON b.id_bien=d.id_bien WHERE s.estado='PENDIENTE' AND (
            d.fecha_limite_devolucion<=UTC_TIMESTAMP() OR d.ampliado OR d.fecha_devolucion IS NOT NULL
            OR d.fecha_regularizacion IS NOT NULL OR b.estado='PERDIDO')'''
        parametros = ()
        if prestamo is not None:
            sql += ' AND d.id_prestamo=%s'
            parametros = (prestamo,)
        filas = self.consultar_sql(sql + ' ORDER BY s.id_solicitud LIMIT 200', parametros)
        return [fila['id_detalle'] for fila in filas]

    def rechazar_pendiente_del_detalle(self, identificador: int, dni_operador: str | None = None) -> bool:
        detalle = self.consultar_sql(
            '''SELECT d.*,b.estado AS estado_bien FROM detalle_prestamo d
            JOIN bien_material b ON b.id_bien=d.id_bien WHERE d.id_detalle=%s FOR UPDATE''',
            (identificador,), una=True,
        )
        if detalle is None:
            return False
        fila = self.consultar_solicitud_pendiente_del_detalle(identificador)
        if fila is None:
            return False
        solicitud = SolicitudAmpliacion.desde_diccionario(fila)
        ahora = self.consultar_fecha_actual()
        motivo = solicitud.causa_de_rechazo(DetallePrestamo.desde_diccionario(detalle), ahora)
        if motivo is None:
            return False
        self.resolver_solicitud_ampliacion(solicitud.rechazar(ahora, motivo, dni_operador))
        self.registrar_historial_estado(
            'PRESTAMO', solicitud.id_prestamo, None, 'SOLICITUD_RECHAZADA', dni_operador,
            f'Solicitud de ampliación #{solicitud.id_solicitud} rechazada automáticamente. {motivo}',
            datos=dict(evento='RECHAZO_AUTOMATICO_AMPLIACION', id_solicitud=solicitud.id_solicitud,
                       id_detalle=identificador, motivo=motivo),
        )
        return True

    def guardar_ampliacion_detalle(self, detalle: DetallePrestamo, anterior: datetime) -> None:
        self.ejecutar_escritura_sql(
            '''UPDATE detalle_prestamo SET fecha_limite_devolucion=%s,ampliado=%s
            WHERE id_detalle=%s AND fecha_limite_devolucion=%s
            AND fecha_limite_devolucion>UTC_TIMESTAMP()
            AND fecha_devolucion IS NULL AND fecha_regularizacion IS NULL AND ampliado=FALSE''',
            (detalle.fecha_limite_devolucion, detalle.ampliado, detalle.id_detalle, anterior),
        )
        if self._cursor.rowcount != 1:
            raise Conflicto('La fecha límite de devolución cambió. Recarga el préstamo.')
