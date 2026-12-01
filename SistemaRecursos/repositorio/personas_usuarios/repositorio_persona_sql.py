from dominio.gestion_personas_usuarios.cuenta import PREFIJO_ACTIVACION
from dominio.gestion_personas_usuarios.persona import CAMPOS_TIPO, Persona
from repositorio.base_datos.base_sql import RepositorioSQL
from repositorio.personas_usuarios.repositorio_cuenta_sql import (
    consultar_cuentas_y_personas_con_bloqueo,
    cerrar_sesiones_de_cuenta,
)

TABLAS_TIPO = {'ESTUDIANTE': 'estudiante', 'DOCENTE': 'docente', 'ADMINISTRATIVO': 'administrativo'}
TIPO_INSTITUCIONAL = '''CASE WHEN e.dni IS NOT NULL THEN 'ESTUDIANTE' WHEN d.dni IS NOT NULL THEN 'DOCENTE'
    WHEN a.dni IS NOT NULL THEN 'ADMINISTRATIVO' END AS tipo'''
PERSONAS_INSTITUCIONALES = '''FROM persona p LEFT JOIN estudiante e ON e.dni=p.dni
    LEFT JOIN docente d ON d.dni=p.dni
    LEFT JOIN administrativo a ON a.dni=p.dni'''
CONSULTA = f'''SELECT p.*,e.cui,e.ciclo,e.estado_matricula,d.codigo_docente,d.departamento_academico,
    d.facultad,d.escuela_profesional,a.codigo_empleado,a.area,{TIPO_INSTITUCIONAL}
    {PERSONAS_INSTITUCIONALES}'''
CONSULTA_PARA_PRESTAMO = f'''SELECT p.dni,p.nombres,p.apellidos,p.estado,e.estado_matricula,{TIPO_INSTITUCIONAL}
    {PERSONAS_INSTITUCIONALES}'''


class RepositorioPersonaSQL(RepositorioSQL):
    def consultar_persona(self, documento: str, bloquear: bool = False) -> dict | None:
        return self.consultar_sql(
            CONSULTA + ' WHERE p.dni=%s' + (' FOR UPDATE' if bloquear else ''),
            (documento,),
            una=True,
        )

    def es_persona_administradora(self, documento: str) -> bool:
        return self.consultar_sql(
            "SELECT 1 FROM usuario_sistema WHERE dni_persona=%s AND rol='ADMINISTRADOR'",
            (documento,), una=True,
        ) is not None

    def consultar_personas(self, filtros: dict) -> dict:
        condiciones, parametros = [], []
        if filtros.get('q'):
            condiciones.append(
                "(listado.dni LIKE %s OR listado.nombres LIKE %s OR listado.apellidos LIKE %s "
                "OR listado.cui LIKE %s OR CONCAT(listado.nombres,' ',listado.apellidos) LIKE %s)"
            )
            parametros.extend([f"%{filtros['q']}%"] * 5)
        if filtros.get('estado'):
            condiciones.append('listado.estado=%s')
            parametros.append(filtros['estado'])
        if filtros.get('tipo'):
            condiciones.append('listado.tipo=%s')
            parametros.append(filtros['tipo'])
        if filtros.get('cuenta'):
            condiciones.append(
                'u.id_usuario IS ' + ('NOT NULL' if filtros['cuenta'] == 'CON_CUENTA' else 'NULL')
            )
        sql = (
            'SELECT listado.*,u.id_usuario,u.estado_cuenta,'
            '(CAST(u.contrasena_hash AS BINARY) LIKE %s) AS activacion_pendiente FROM ('
            + CONSULTA
            + ') listado LEFT JOIN usuario_sistema u ON u.dni_persona=listado.dni'
            + (' WHERE ' + ' AND '.join(condiciones) if condiciones else '')
        )
        parametros = (PREFIJO_ACTIVACION + '%', *parametros)
        resumen = self.consultar_sql(
            "SELECT COUNT(*) AS total,COALESCE(SUM(estado='ACTIVA'),0) AS activas,"
            "COALESCE(SUM(estado='INACTIVA'),0) AS inactivas FROM (" + sql + ') personas',
            parametros,
            una=True,
        )
        total = resumen['total']
        pagina = min(filtros.get('pagina', 1), max(1, (total + 24) // 25))
        filas = self.consultar_sql(
            sql + ' ORDER BY listado.apellidos,listado.nombres,listado.dni LIMIT 25 OFFSET %s',
            (*parametros, (pagina - 1) * 25),
        )
        return {
            'personas': filas,
            'total': total,
            'pagina': pagina,
            'paginas': max(1, (total + 24) // 25),
            'activas': int(resumen['activas']),
            'inactivas': int(resumen['inactivas']),
        }

    @staticmethod
    def _datos_comunes_persona(datos: dict) -> dict:
        comunes = {
            campo: datos[campo] for campo in ('dni', 'nombres', 'apellidos', 'telefono', 'correo', 'estado')
        }
        comunes['correo'] = comunes['correo'] or None
        return comunes

    def _actualizar_datos_comunes(self, documento_anterior: str, datos: dict) -> None:
        comunes = self._datos_comunes_persona(datos)
        self.ejecutar_escritura_sql(
            'UPDATE persona SET ' + ','.join(campo + '=%s' for campo in comunes) + ' WHERE dni=%s',
            (*comunes.values(), documento_anterior),
        )

    def registrar_persona(self, persona: Persona) -> None:
        datos = persona.a_diccionario()
        self.insertar_fila_sql('persona', self._datos_comunes_persona(datos))
        self.insertar_fila_sql(TABLAS_TIPO[persona.tipo], {
            'dni': persona.dni, **{campo: datos[campo] for campo in CAMPOS_TIPO[persona.tipo]}
        })

    def editar_persona(self, documento_anterior: str, persona: Persona) -> None:
        datos = persona.a_diccionario()
        self._actualizar_datos_comunes(documento_anterior, datos)
        especificos = {campo: datos[campo] for campo in CAMPOS_TIPO[persona.tipo]}
        tabla = TABLAS_TIPO[persona.tipo]
        self.ejecutar_escritura_sql(
            f'UPDATE {tabla} SET ' + ','.join(campo + '=%s' for campo in especificos) + ' WHERE dni=%s',
            (*especificos.values(), persona.dni),
        )
        if documento_anterior != persona.dni:
            self.ejecutar_escritura_sql(
                '''UPDATE reserva
                SET participantes=JSON_REPLACE(
                    participantes,JSON_UNQUOTE(JSON_SEARCH(participantes,'one',%s)),%s
                ) WHERE JSON_CONTAINS(participantes,JSON_QUOTE(%s))''',
                (documento_anterior, persona.dni, documento_anterior),
            )

    def consultar_cuentas_con_bloqueo(self) -> list[dict]:
        return consultar_cuentas_y_personas_con_bloqueo(self)

    def cerrar_sesiones_de_cuenta(self, identificador):
        cerrar_sesiones_de_cuenta(self, identificador)

    def cambiar_tipo_persona(self, anterior, persona, motivo, dni_operador):
        tipo_anterior = anterior['tipo']
        datos = persona.a_diccionario()
        if tipo_anterior in TABLAS_TIPO:
            self.ejecutar_escritura_sql(f'DELETE FROM {TABLAS_TIPO[tipo_anterior]} WHERE dni=%s', (persona.dni,))
        self.insertar_fila_sql(TABLAS_TIPO[persona.tipo], {
            'dni': persona.dni, **{campo: datos[campo] for campo in CAMPOS_TIPO[persona.tipo]}
        })
        self.registrar_historial_estado(
            'TIPO_PERSONA', None, tipo_anterior, persona.tipo, dni_operador, motivo,
            dni_objetivo=persona.dni,
            datos={'datos_institucionales': {campo: anterior[campo] for campo in CAMPOS_TIPO.get(tipo_anterior, ())}},
        )
        self._actualizar_datos_comunes(persona.dni, datos)

    def consultar_cambios_tipo_persona(self, documento):
        return self.consultar_sql(
            '''SELECT estado_anterior AS tipo_anterior,estado_nuevo AS tipo_nuevo,
            observacion AS motivo,fecha,dni_responsable FROM historial_estado
            WHERE entidad='TIPO_PERSONA' AND dni_objetivo=%s ORDER BY fecha DESC,id_historial_estado DESC''',
            (documento,),
        )

    def buscar_personas(self, termino: str) -> list[dict]:
        return self.consultar_sql(
            '''SELECT p.dni,p.nombres,p.apellidos,p.estado,e.cui,e.estado_matricula,
            CASE WHEN e.dni IS NOT NULL THEN 'ESTUDIANTE' WHEN d.dni IS NOT NULL THEN 'DOCENTE'
                WHEN a.dni IS NOT NULL THEN 'ADMINISTRATIVO' END AS tipo FROM persona p
            LEFT JOIN estudiante e ON e.dni=p.dni
            LEFT JOIN docente d ON d.dni=p.dni LEFT JOIN administrativo a ON a.dni=p.dni
            WHERE p.dni LIKE %s OR CONCAT(p.nombres,' ',p.apellidos) LIKE %s OR e.cui LIKE %s
            ORDER BY p.apellidos,p.nombres,p.dni LIMIT 20''',
            (f'%{termino}%',) * 3,
        )
