from mysql.connector import IntegrityError

from dominio.compartido.validacion import Conflicto
from dominio.gestion_recursos.bien_material import generar_identificador_sistema
from repositorio.base_datos.base_sql import RepositorioSQL


INTENTOS_IDENTIFICADOR = 8


class RepositorioBienMaterialSQL(RepositorioSQL):

    # REGISTRO DE BIENES

    def registrar_bien_material(self, bien) -> int:
        if bien.id_bien is not None:
            raise ValueError('El bien ya tiene un identificador.')

        self._validar_recurso_y_serie(bien)

        anio = self.consultar_fecha_actual().year

        for _ in range(INTENTOS_IDENTIFICADOR):
            identificador_sistema = generar_identificador_sistema(anio)

            try:
                bien.id_bien = self.ejecutar_escritura_sql(
                    '''INSERT INTO bien_material
                    (id_recurso, codigo_inventario, identificador_sistema,
                     numero_serie, fecha_adquisicion, ubicacion, descripcion_bien)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)''',
                    (
                        bien.id_recurso, bien.codigo_inventario,
                        identificador_sistema, bien.numero_serie,
                        bien.fecha_adquisicion, bien.ubicacion,
                        bien.descripcion_bien,
                    ),
                )

                return bien.id_bien

            except IntegrityError as error:
                if error.errno != 1062 or 'identificador_sistema' not in (error.msg or ''):
                    raise

        raise RuntimeError('No se pudo generar un identificador único para el bien.')

    # CONSULTA DE BIENES

    def consultar_bien_material(
        self, identificador: int, bloquear: bool = False
    ) -> dict | None:
        sql = '''SELECT b.*, r.nombre AS recurso,
                    r.id_categoria, c.nombre AS categoria
                FROM bien_material b
                JOIN recurso r ON r.id_recurso = b.id_recurso
                JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
                WHERE b.id_bien = %s'''

        if bloquear:
            sql += ' FOR UPDATE'

        return self.consultar_sql(sql, (identificador,), una=True)

    def consultar_bienes_materiales(self, filtros: dict) -> list[dict]:
        condiciones, parametros = [], []

        if filtros.get('id_recurso'):
            condiciones.append('b.id_recurso = %s')
            parametros.append(filtros['id_recurso'])

        if filtros.get('estado'):
            condiciones.append('b.estado = %s')
            parametros.append(filtros['estado'])

        if filtros.get('id_categoria'):
            condiciones.append('r.id_categoria = %s')
            parametros.append(filtros['id_categoria'])

        if filtros.get('solo_disponibles'):
            condiciones.append("b.estado = 'DISPONIBLE'")

        if filtros.get('q'):
            condiciones.append(
                '''(b.codigo_inventario LIKE %s
                OR b.identificador_sistema LIKE %s
                OR b.numero_serie LIKE %s
                OR r.nombre LIKE %s
                OR r.marca LIKE %s
                OR r.modelo LIKE %s)'''
            )
            parametros.extend([f"%{filtros['q']}%"] * 6)

        sql = '''SELECT b.*, r.nombre AS recurso, r.id_categoria
                FROM bien_material b
                JOIN recurso r ON r.id_recurso = b.id_recurso'''

        if condiciones:
            sql += ' WHERE ' + ' AND '.join(condiciones)

        sql += ' ORDER BY r.nombre, b.codigo_inventario'

        return self.consultar_sql(sql, parametros)

    # EDICION DE BIENES

    def editar_bien_material(self, bien) -> int:
        if bien.id_bien is None:
            raise ValueError('El bien todavía no está registrado.')

        if bien.numero_serie:
            self._validar_recurso_y_serie(bien)

        self.ejecutar_escritura_sql(
            '''UPDATE bien_material
            SET codigo_inventario = %s,
                numero_serie = %s,
                fecha_adquisicion = %s,
                ubicacion = %s,
                descripcion_bien = %s
            WHERE id_bien = %s''',
            (
                bien.codigo_inventario, bien.numero_serie,
                bien.fecha_adquisicion, bien.ubicacion,
                bien.descripcion_bien, bien.id_bien,
            ),
        )

        return bien.id_bien

    def guardar_bien_material(self, bien) -> int:
        if bien.id_bien is None:
            return self.registrar_bien_material(bien)

        return self.editar_bien_material(bien)

    # VALIDACION DEL RECURSO Y NUMERO DE SERIE

    def _validar_recurso_y_serie(self, bien) -> None:
        if not bien.numero_serie:
            self._consultar_recurso_para_bien(bien.id_recurso, bloquear=True)
            return

        recursos = self.bloquear_recursos_para_serie(bien.id_recurso)
        self._comprobar_serie_unica(
            bien.numero_serie, recursos, id_bien_excluido=bien.id_bien,
        )

    def _consultar_recurso_para_bien(self, identificador: int, *, bloquear=False) -> dict:
        recurso = self.consultar_sql(
            'SELECT marca, modelo FROM recurso WHERE id_recurso = %s'
            + (' FOR SHARE' if bloquear else ''),
            (identificador,), una=True,
        )
        if recurso is None:
            raise Conflicto('El recurso seleccionado ya no existe. Elige otro recurso.')
        return recurso

    def bloquear_recursos_para_serie(self, identificador: int) -> list[int]:
        previo = self._consultar_recurso_para_bien(identificador)
        if previo['marca'] and previo['modelo']:
            # El grupo completo se bloquea en el mismo orden, sin retener antes
            # un bloqueo individual del recurso elegido por cada operación.
            recursos = self._bloquear_recursos_del_modelo(previo['marca'], previo['modelo'])
            if identificador in recursos:
                return recursos
        else:
            actual = self._consultar_recurso_para_bien(identificador, bloquear=True)
            if not actual['marca'] or not actual['modelo']:
                return []
        raise Conflicto('La marca o el modelo del recurso cambiaron. Recarga e intenta nuevamente.')

    def _bloquear_recursos_del_modelo(self, marca, modelo) -> list[int]:
        filas = self.consultar_sql(
            '''SELECT id_recurso
            FROM recurso
            WHERE marca = %s AND modelo = %s
            ORDER BY id_recurso FOR UPDATE''',
            (marca, modelo),
        )
        return [fila['id_recurso'] for fila in filas]

    def validar_serie_unica_por_marca_y_modelo(
        self, numero_serie, marca, modelo, *, id_bien_excluido
    ):
        recursos = self._bloquear_recursos_del_modelo(marca, modelo)
        self._comprobar_serie_unica(numero_serie, recursos, id_bien_excluido=id_bien_excluido)

    def _comprobar_serie_unica(self, numero_serie, recursos, *, id_bien_excluido) -> None:
        if not recursos:
            return
        marcas = ', '.join(['%s'] * len(recursos))
        repetido = self.consultar_sql(
            f'''SELECT id_bien
            FROM bien_material
            WHERE id_recurso IN ({marcas})
                AND numero_serie = %s
                AND NOT (id_bien <=> %s)
            LIMIT 1 FOR SHARE''',
            (*recursos, numero_serie, id_bien_excluido), una=True,
        )
        if repetido:
            raise Conflicto(
                'Ese número de serie ya está registrado para la misma marca y modelo.'
            )

    # CAMBIO DE ESTADO

    def cambiar_estado_bien_material(
        self, identificador, anterior, nuevo, motivo,
        dni_operador, *, datos=None
    ) -> None:
        self.ejecutar_escritura_sql(
            '''UPDATE bien_material
            SET estado = %s
            WHERE id_bien = %s AND estado = %s''',
            (nuevo, identificador, anterior),
        )

        if self._cursor.rowcount != 1:
            raise Conflicto(
                'El estado del bien cambió. Recarga e intenta nuevamente.'
            )

        self.registrar_historial_estado(
            'BIEN_MATERIAL', identificador, anterior, nuevo,
            dni_operador, motivo, datos=datos,
        )

    # CONSULTA DE RELACIONES

    def consultar_prestamo_pendiente(
        self, identificador: int, bloquear=True
    ) -> dict | None:
        sql = '''SELECT id_prestamo
                FROM detalle_prestamo
                WHERE id_bien = %s
                    AND fecha_devolucion IS NULL
                    AND fecha_regularizacion IS NULL
                LIMIT 1'''

        if bloquear:
            sql += ' FOR UPDATE'

        return self.consultar_sql(sql, (identificador,), una=True)

    def consultar_relaciones_bien_material(
        self, identificador: int, bloquear=True
    ) -> dict:
        bloqueo = ' FOR UPDATE' if bloquear else ''

        prestamos = self.consultar_sql(
            '''SELECT id_detalle
            FROM detalle_prestamo
            WHERE id_bien = %s LIMIT 1''' + bloqueo,
            (identificador,),
            una=True,
        )

        reservas = self.consultar_sql(
            '''SELECT id_reserva
            FROM detalle_reserva
            WHERE id_bien = %s LIMIT 1''' + bloqueo,
            (identificador,),
            una=True,
        )

        historial = self.consultar_sql(
            '''SELECT id_historial_estado
            FROM historial_estado
            WHERE entidad = 'BIEN_MATERIAL'
                AND id_entidad = %s LIMIT 1''' + bloqueo,
            (identificador,),
            una=True,
        )

        return {
            'prestamos': prestamos is not None,
            'reservas': reservas is not None,
            'historial': historial is not None,
        }

    def consultar_danio_pendiente(
        self, identificador: int, bloquear=False
    ) -> dict | None:
        sql = '''SELECT s.id_sancion
                FROM detalle_prestamo d
                JOIN sancion s ON s.id_detalle = d.id_detalle
                WHERE d.id_bien = %s
                    AND s.causa = 'DANIO'
                    AND s.estado = 'ACTIVA'
                    AND s.fecha_regularizacion IS NULL
                ORDER BY s.id_sancion DESC
                LIMIT 1'''

        if bloquear:
            sql += ' FOR UPDATE OF s'

        return self.consultar_sql(sql, (identificador,), una=True)

    def consultar_recuperacion_pendiente_del_original(
        self, identificador: int, bloquear=False
    ) -> dict | None:
        sql = '''SELECT s.id_sancion
                FROM detalle_prestamo d
                JOIN sancion s ON s.id_detalle = d.id_detalle
                WHERE d.id_bien = %s
                    AND s.causa = 'PERDIDA'
                    AND s.id_bien_reposicion IS NOT NULL
                    AND s.fecha_recuperacion_original IS NULL
                ORDER BY s.id_sancion DESC
                LIMIT 1'''

        if bloquear:
            sql += ' FOR SHARE OF s'

        return self.consultar_sql(sql, (identificador,), una=True)

    # ELIMINACION DE BIENES

    def eliminar_bien_material(self, identificador: int) -> None:
        self.ejecutar_escritura_sql(
            'DELETE FROM bien_material WHERE id_bien = %s',
            (identificador,),
        )
