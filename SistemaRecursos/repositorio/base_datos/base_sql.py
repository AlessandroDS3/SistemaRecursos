"""Operaciones SQL comunes. Las operaciones de una transacción comparten el mismo cursor."""

from contextlib import contextmanager
import json
import re
from mysql.connector import IntegrityError

from dominio.compartido.codigos import Codigo
from dominio.compartido.contratos import FilaHistorialEstado
from dominio.compartido.validacion import Conflicto
from dominio.gestion_personas_usuarios.rol import obtener_permisos_del_rol

from repositorio.base_datos.conexion_mysql import MySQLConnection

MENSAJES_DUPLICADOS = {
    'detalle_prestamo.uq_bien_pendiente': 'El bien ya tiene un préstamo pendiente.',
    'reserva.uq_reserva_prestamo': 'El préstamo ya está asociado a otra reserva.',
    'persona.PRIMARY': 'Ya existe una persona con ese DNI.',
    'persona.uq_persona_correo': 'Ese correo ya está registrado.',
    'estudiante.uq_estudiante_cui': 'Ese CUI ya está registrado.',
    'docente.codigo_docente': 'Ese código docente ya está registrado.',
    'administrativo.codigo_empleado': 'Ese código de empleado ya está registrado.',
    'usuario_sistema.dni_persona': 'La persona ya tiene una cuenta de acceso.',
    'usuario_sistema.nombre_usuario': 'Ese nombre de usuario ya está registrado.',
    'bien_material.codigo_inventario': 'Ya existe un bien con ese código de inventario.',
    'categoria_recurso.nombre': 'Ya existe una categoría con ese nombre.',
    'politica_prestamo.uq_politica_persona_categoria_vigente': 'Ya existe una política vigente para ese tipo de persona y categoría.',
    'solicitud_ampliacion.uq_solicitud_pendiente': 'Ya existe una solicitud de ampliación pendiente para ese bien.',
    'sancion.uq_sancion_activa_detalle': 'Ya existe una sanción activa para ese detalle.',
}


class RepositorioSQL:
    def __init__(self, conexion=None, cursor=None):
        self.conexion = conexion or MySQLConnection()
        self._cursor = cursor

    @contextmanager
    def transaccion(self):
        if self._cursor is not None:
            yield self
        else:
            with self.conexion.abrir_sesion(guardar_cambios=True) as ejecutor_sql:
                repositorio_en_transaccion = type(self)(self.conexion, ejecutor_sql)
                yield repositorio_en_transaccion

    def consultar_sql(self, sql, parametros=(), una=False):
        parametros_sql = tuple(
            parametro.value if isinstance(parametro, Codigo) else parametro
            for parametro in parametros
        )

        if self._cursor is not None:
            self._cursor.execute(sql, parametros_sql)
            if una:
                return self._cursor.fetchone()
            return self._cursor.fetchall()

        with self.conexion.abrir_sesion() as ejecutor_sql:
            ejecutor_sql.execute(sql, parametros_sql)
            if una:
                return ejecutor_sql.fetchone()
            return ejecutor_sql.fetchall()

    def ejecutar_escritura_sql(self, sql, parametros=()):
        if self._cursor is None:
            raise RuntimeError('Una escritura requiere una transacción del servicio.')
        try:
            self._cursor.execute(sql, tuple(p.value if isinstance(p, Codigo) else p for p in parametros))
        except IntegrityError as error:
            # MySQL identifica el índice al final del error; no mostramos valores ni SQL.
            indice = (error.msg or '').rsplit('for key ', 1)[-1].strip("'`")
            if error.errno == 1062 and indice in MENSAJES_DUPLICADOS:
                raise Conflicto(MENSAJES_DUPLICADOS[indice]) from None
            raise
        return self._cursor.lastrowid

    def insertar_fila_sql(self, tabla, datos):
        # Tabla y columnas solo se suministran desde métodos del repositorio.
        nombres = [tabla, *datos]
        if not all(re.fullmatch(r'[a-z_]+', n) for n in nombres):
            raise ValueError('Identificador SQL inválido.')
        columnas = ','.join(datos)
        marcas = ','.join(['%s'] * len(datos))
        return self.ejecutar_escritura_sql(
            f'INSERT INTO {tabla} ({columnas}) VALUES ({marcas})', tuple(datos.values())
        )

    def consultar_fecha_actual(self):
        return self.consultar_sql('SELECT UTC_TIMESTAMP() AS fecha', una=True)['fecha']

    def consultar_cuenta_con_rol(self, identificador):
        """Devuelve la cuenta, su rol y sus permisos, o None si la cuenta no existe."""
        cuenta = self.consultar_sql(
            '''SELECT u.id_usuario,u.dni_persona,u.rol,u.estado_cuenta,u.debe_cambiar_clave,
            p.estado AS estado_persona FROM usuario_sistema u JOIN persona p ON p.dni=u.dni_persona
            WHERE u.id_usuario=%s''',
            (identificador,),
            una=True,
        )
        if cuenta:
            cuenta['permisos'] = obtener_permisos_del_rol(cuenta['rol'])
        return cuenta

    def registrar_historial_estado(
        self, entidad, identificador, anterior, nuevo, dni_responsable, observacion, *, dni_objetivo=None, datos=None
    ):
        datos_json = None
        if datos is not None:
            datos_json = json.dumps(datos, ensure_ascii=False)
        return self.ejecutar_escritura_sql(
            '''INSERT INTO historial_estado (
                entidad, id_entidad, estado_anterior, estado_nuevo, fecha,
                dni_responsable, observacion, dni_objetivo, datos
            ) VALUES (%s, %s, %s, %s, UTC_TIMESTAMP(), %s, %s, %s, %s)''',
            (entidad, identificador, anterior, nuevo, dni_responsable, observacion, dni_objetivo, datos_json),
        )

    def consultar_historial_estado(self, entidad: str, identificador: int) -> list[FilaHistorialEstado]:
        return self.consultar_sql(
            '''SELECT h.*,CONCAT(p.nombres,' ',p.apellidos) AS registrado_por
            FROM historial_estado h LEFT JOIN persona p ON p.dni=h.dni_responsable
            WHERE h.entidad=%s AND h.id_entidad=%s ORDER BY h.fecha DESC,h.id_historial_estado DESC''',
            (entidad, identificador),
        )
