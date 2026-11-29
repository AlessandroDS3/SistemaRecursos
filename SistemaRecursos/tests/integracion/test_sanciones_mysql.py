"""Reglas puras, permisos HTTP e integración con una base MySQL exclusiva de pruebas.

Para integración: TEST_MYSQL_PORT y opcionalmente TEST_MYSQL_PASSWORD.
Cada caso crea una base pruebas_sanciones_* y la elimina al terminar.
"""

from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, redirect_stderr
from csv import DictReader
from io import StringIO
from pathlib import Path
import os
from secrets import token_hex
from threading import Barrier
import unittest
from unittest.mock import patch

import mysql.connector

from app import create_app
from dominio.compartido.validacion import Conflicto
from repositorio.base_datos.conexion_mysql import MySQLConnection
from repositorio.control.repositorio_sancion_sql import RepositorioSancionSQL
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL
from servicios.control.servicio_sancion import ServicioAplicacionSancion
from servicios.prestamos.servicio_prestamo import ServicioAplicacionPrestamo
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba


@unittest.skipUnless(os.getenv('TEST_MYSQL_PORT'), 'Requiere TEST_MYSQL_PORT')
class BaseMySQLTest(unittest.TestCase):
    archivo_sql = 'schema.sql'
    base_en_archivo_sql = 'prestamos_escuela'

    def setUp(self):
        self.nombre_base = 'pruebas_sanciones_' + token_hex(6)
        servidor = dict(host='127.0.0.1', port=int(os.environ['TEST_MYSQL_PORT']), user='root',
                        password=os.getenv('TEST_MYSQL_PASSWORD', ''), use_pure=True)
        def eliminar_base_temporal_de_pruebas():
            with mysql.connector.connect(**servidor) as c:
                with c.cursor() as cur:
                    cur.execute('DROP DATABASE IF EXISTS `' + self.nombre_base + '`')
        self.addCleanup(eliminar_base_temporal_de_pruebas)

        archivo = Path(__file__).parents[2] / 'sql' / self.archivo_sql
        sql = archivo.read_text(encoding='utf-8').replace(self.base_en_archivo_sql, self.nombre_base)
        with mysql.connector.connect(**servidor) as conexion:
            with conexion.cursor(buffered=True) as cursor:
                cursor.execute('SET SESSION sql_safe_updates = 1')
                cursor.execute(sql)
                while cursor.nextset():
                    pass
            conexion.commit()
        self.config = dict(servidor, database=self.nombre_base)
        self.conexion = MySQLConnection(self.config)

    def ejecutar_sql_de_prueba(self, sql, parametros=()):
        with self.conexion.abrir_sesion(guardar_cambios=True) as cur:
            cur.execute(sql, parametros)
            return cur.fetchall() if cur.with_rows else []


class SancionesMySQLTest(BaseMySQLTest):
    def setUp(self):
        super().setUp()
        self.repo = RepositorioSancionSQL(self.conexion)
        self.servicio = ServicioAplicacionSancion(self.repo)
        self.prestamos_repo = RepositorioPrestamoSQL(self.conexion)
        self.prestamos = ServicioAplicacionPrestamo(self.prestamos_repo)
        self.ahora = self.repo.consultar_fecha_actual()
        with self.conexion.abrir_sesion(guardar_cambios=True) as cur:
            for documento, nombre in (('10000001', 'Admin'), ('10000002', 'Encargado'),
                                      ('20000001', 'Estudiante'), ('20000002', 'Integrante')):
                cur.execute('INSERT INTO persona(dni,nombres,apellidos,estado,correo) VALUES(%s,%s,%s,%s,%s)',
                            (documento, nombre, 'Prueba', 'ACTIVA', f'{documento}@example.org'))
            for identificador, rol, documento in ((1, 'ADMINISTRADOR', '10000001'),
                                                  (2, 'ENCARGADO_PRESTAMOS', '10000002'),
                                                  (3, 'USUARIO', '20000001')):
                cur.execute('''INSERT INTO usuario_sistema(id_usuario,dni_persona,nombre_usuario,
                    contrasena_hash,rol) VALUES(%s,%s,%s,'pruebas',%s)''',
                    (identificador, documento, rol.lower(), rol))
            cur.execute("INSERT INTO estudiante(dni,cui) VALUES('20000001','20000001'),('20000002','20000002')")
            cur.execute("INSERT INTO categoria_recurso(id_categoria,nombre) VALUES(1,'Equipos')")
            cur.execute("INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(1,1,'Laptop de pruebas')")
            cur.execute("INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,identificador_sistema,estado) VALUES(1,1,'ORIGINAL','SR-TEST-ORIGINAL','PRESTADO'),(2,1,'OTRO','SR-TEST-OTRO','DISPONIBLE')")
            cur.execute("INSERT INTO politica_prestamo(id_politica,tipo_persona,id_categoria,plazo_maximo,unidad_plazo) VALUES(1,'ESTUDIANTE',1,3,'HORAS')")
            cur.execute("INSERT INTO limite_articulos_prestamo VALUES('ESTUDIANTE',3)")
            cur.execute("INSERT INTO configuracion_general(id_configuracion,hora_apertura,hora_cierre,plazo_espera,plazo_retiro) VALUES(1,'08:00','16:00',2,24)")
            cur.execute("INSERT INTO prestamo(id_prestamo,dni_persona,dni_encargado,fecha_solicitud,fecha_entrega) VALUES(1,'20000001','10000002',%s,%s)",
                        (self.ahora - timedelta(hours=2), self.ahora - timedelta(hours=2)))
            cur.execute('INSERT INTO detalle_prestamo(id_detalle,id_prestamo,id_bien,id_politica,fecha_limite_devolucion) VALUES(1,1,1,1,%s)',
                        (self.ahora - timedelta(minutes=20),))

    def consultar_sancion_de_prueba(self):
        return self.repo.consultar_sanciones()[0]

    def registrar_devolucion_del_bien_de_prueba(self, condicion='BUENO', *, evaluacion='ATRIBUIBLE'):
        self.prestamos.registrar_devolucion(1, dict(detalles=['1'], condicion_1=condicion,
                                                  observacion_1='Verificación física del bien',
                                                  evaluacion_danio_1=evaluacion if condicion == 'DANADO' else None), 2)

    def test_desgaste_deja_el_bien_danado_y_regulariza_el_retraso_sin_sancionar_por_danio(self):
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        pantalla = cliente.get('/prestamos/1')
        self.assertEqual(pantalla.status_code, 200)
        self.assertIn(b'name="evaluacion_danio_1"', pantalla.data)
        respuesta = cliente.post('/prestamos/1/devolver', data=dict(
            csrf_token='token', detalles=['1'], condicion_1='DANADO', observacion_1='Batería agotada por desgaste.',
            evaluacion_danio_1='NO_ATRIBUIBLE',
        ))
        self.assertEqual(respuesta.status_code, 302)
        sanciones = self.repo.consultar_sanciones()
        self.assertEqual([s['causa'] for s in sanciones], ['RETRASO'])
        self.assertIsNotNone(sanciones[0]['fecha_regularizacion'])
        self.assertEqual(sanciones[0]['tipo_regularizacion'], 'DEVOLUCION')
        self.assertEqual(sanciones[0]['estado_bien'], 'DANADO')
        evaluacion = self.ejecutar_sql_de_prueba("""SELECT datos->>'$.evaluacion_danio' AS evaluacion,
            dni_responsable,observacion FROM historial_estado WHERE entidad='BIEN_MATERIAL' AND estado_nuevo='DANADO'""")[0]
        self.assertEqual((evaluacion['evaluacion'], evaluacion['dni_responsable']), ('NO_ATRIBUIBLE', '10000002'))
        self.assertIn('Batería agotada por desgaste', evaluacion['observacion'])
        with self.assertRaisesRegex(Conflicto, 'no atribuible'):
            self.servicio.reevaluar_sancion(sanciones[0]['id_sancion'], dict(
                causa='DANIO', gravedad='GRAVE', motivo='Revisión posterior.', confirma_danio_atribuible='1',
            ), 2)
        self.assertIn('Daño no atribuible al usuario', cliente.get('/reportes?tipo=devoluciones').get_data(as_text=True))
        devoluciones = cliente.get('/reportes/exportar.csv?tipo=devoluciones')
        fila = next(DictReader(StringIO(devoluciones.data.decode('utf-8-sig')), delimiter=';'))
        self.assertEqual(fila['evaluacion_danio'], 'NO_ATRIBUIBLE')
        self.assertEqual(fila['observaciones_devolucion'], 'Batería agotada por desgaste.')
        with patch('reportlab.rl_config.pageCompression', 0):
            pdf = cliente.get('/reportes/exportar.pdf?tipo=devoluciones')
        self.assertIn(b'atribuible', pdf.data)
        self.assertIn(b'desgaste', pdf.data)

        historial = '/reportes?tipo=historial_persona&dni_persona=20000001'
        self.assertIn('Daño no atribuible al usuario', cliente.get(historial).get_data(as_text=True))
        usuario = self.crear_cliente_para_rol('USUARIO')
        csv = usuario.get('/reportes/mi-historial/exportar.csv').get_data(as_text=True)
        self.assertIn('Daño no atribuible al usuario · Batería agotada por desgaste.', csv)

    def test_danio_preexistente_admite_confirmar_despues_un_danio_adicional(self):
        self.ejecutar_sql_de_prueba("""UPDATE detalle_prestamo SET
            condicion_entrega='DANADO',observaciones_entrega='Rayón previo en la carcasa.',
            fecha_limite_devolucion=UTC_TIMESTAMP()+INTERVAL 1 HOUR""")
        self.prestamos.registrar_devolucion(1, dict(
            detalles=['1'], condicion_1='DANADO', observacion_1='Además del rayón, el puerto quedó roto.',
        ), 2)
        self.assertEqual(self.repo.consultar_sanciones(), [])
        detalle = self.prestamos_repo.consultar_prestamo(1)['detalles'][0]
        self.assertEqual(self.prestamos_repo.consultar_evaluacion_danio(detalle), 'SIN_DETERMINAR')
        self.assertEqual(detalle['observaciones_entrega'], 'Rayón previo en la carcasa.')
        datos = dict(causa='DANIO', gravedad='GRAVE', motivo='El usuario confirmó que forzó el conector.')
        with self.assertRaisesRegex(ValueError, 'atribuible'):
            self.servicio.evaluar_falta_en_detalle_prestamo(1, 1, datos, 2)
        identificador = self.servicio.evaluar_falta_en_detalle_prestamo(1, 1, dict(datos, confirma_danio_atribuible='1'), 2)
        sancion = self.repo.consultar_sancion(identificador)
        self.assertEqual((sancion.id_detalle, sancion.causa, sancion.estado), (1, 'DANIO', 'ACTIVA'))


    def reportar_perdida_del_bien_de_prueba(self):
        self.prestamos.registrar_perdida_bien_material(1, 1, 'Pérdida confirmada por el solicitante', 2)

    def registrar_reposicion_del_bien_de_prueba(self, identificador=None, codigo='REPOSICION'):
        self.servicio.regularizar_sancion(identificador or self.consultar_sancion_de_prueba()['id_sancion'], dict(
            tipo_regularizacion='REPOSICION', codigo_inventario=codigo,
            observacion='Se verificó equivalencia técnica y buen estado', acepta_equivalencia='1',
        ), 2)

    def crear_cliente_para_rol(self, rol):
        with patch('app.obtener_clave_de_sesion_flask', return_value='pruebas-sanciones'):
            app = create_app(dict(TESTING=True, MYSQL_CONFIG=self.config))
        identificador, documento = {'ADMINISTRADOR': (1, '10000001'),
                                    'ENCARGADO_PRESTAMOS': (2, '10000002'),
                                    'USUARIO': (3, '20000001')}[rol]
        cuenta = crear_cuenta_de_prueba(
            rol, identificador=identificador, dni=documento, nombres='Prueba', apellidos='Persona',
        )
        return crear_cliente_con_sesion_simulada(self, app, cuenta, identificador)

    def test_retraso_inmediato_sin_duplicados_y_bloqueo_grupal(self):
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 1 SECOND)')
        self.ejecutar_sql_de_prueba("UPDATE prestamo SET tipo_prestamo='GRUPAL'")
        self.ejecutar_sql_de_prueba("INSERT INTO participante_prestamo(id_prestamo,dni_persona) VALUES(1,'20000002')")
        self.assertEqual(self.servicio.procesar_sanciones_por_vencimiento(), 1)
        self.assertEqual(self.servicio.procesar_sanciones_por_vencimiento(), 0)
        s = self.consultar_sancion_de_prueba()
        self.assertEqual(s['gravedad'], 'LEVE')
        self.assertEqual(s['fecha_fin'], s['fecha_limite_devolucion'] + timedelta(days=14))
        for documento in ('20000001', '20000002'):
            self.assertTrue(self.repo.existen_sanciones_activas([documento]))

    def test_busca_sancion_grupal_por_nombre_y_dni_sin_duplicarla(self):
        self.ejecutar_sql_de_prueba('''INSERT INTO persona(dni,nombres,apellidos,estado,correo)
            VALUES('20000003','Segundo','Integrante','ACTIVA','segundo-integrante@example.org')''')
        self.ejecutar_sql_de_prueba("UPDATE prestamo SET tipo_prestamo='GRUPAL' WHERE id_prestamo=1")
        self.ejecutar_sql_de_prueba('''INSERT INTO participante_prestamo(id_prestamo,dni_persona)
            VALUES(1,'20000002'),(1,'20000003')''')
        self.reportar_perdida_del_bien_de_prueba()
        identificador = self.consultar_sancion_de_prueba()['id_sancion']
        for consulta in ('20000001', 'Estudiante Prueba', '20000002', 'Integrante Prueba', 'Integrante', '1'):
            with self.subTest(consulta=consulta):
                filas = self.servicio.consultar_sanciones(dict(q=consulta, estado='ACTIVA'))
                self.assertEqual([s['id_sancion'] for s in filas], [identificador])
        self.assertEqual(self.servicio.consultar_sanciones(dict(q='Integrante', estado='ANULADA')), [])

    def test_custodia_anulada_no_impide_un_retraso_posterior(self):
        self.ejecutar_sql_de_prueba("""UPDATE detalle_prestamo
            SET fecha_limite_devolucion=UTC_TIMESTAMP()+INTERVAL 1 HOUR""")
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='PRESTADO' WHERE id_bien=2")
        self.ejecutar_sql_de_prueba("""INSERT INTO detalle_prestamo
            (id_detalle,id_prestamo,id_bien,id_politica,fecha_limite_devolucion)
            VALUES(2,1,2,1,UTC_TIMESTAMP()+INTERVAL 1 HOUR)""")
        for detalle in (1, 2):
            sancion = self.servicio.evaluar_falta_en_detalle_prestamo(1, detalle, dict(
                causa='CUSTODIA', gravedad='GRAVE', motivo='Evaluación inicial de custodia.',
            ), 2)
            self.servicio.anular_sancion(sancion, 'El hecho fue descartado.', 1)
        self.ejecutar_sql_de_prueba("""UPDATE detalle_prestamo
            SET fecha_limite_devolucion=UTC_TIMESTAMP()-INTERVAL 1 SECOND WHERE id_detalle=1""")
        self.assertEqual(self.servicio.procesar_sanciones_por_vencimiento(), 1)
        self.assertEqual(self.servicio.procesar_sanciones_por_vencimiento(), 0)
        self.ejecutar_sql_de_prueba("""UPDATE detalle_prestamo
            SET fecha_limite_devolucion=UTC_TIMESTAMP()-INTERVAL 1 SECOND WHERE id_detalle=2""")
        self.prestamos.registrar_devolucion(1, dict(detalles=['1', '2'], condicion_1='BUENO', condicion_2='BUENO'), 2)
        filas = self.ejecutar_sql_de_prueba('SELECT causa,estado,tipo_regularizacion FROM sancion ORDER BY id_sancion')
        self.assertEqual(filas, [
            dict(causa='CUSTODIA', estado='ANULADA', tipo_regularizacion=None),
            dict(causa='CUSTODIA', estado='ANULADA', tipo_regularizacion=None),
            dict(causa='RETRASO', estado='ACTIVA', tipo_regularizacion='DEVOLUCION'),
            dict(causa='RETRASO', estado='ACTIVA', tipo_regularizacion='DEVOLUCION'),
        ])

    def test_retraso_reevaluado_y_anulado_no_se_registra_de_nuevo(self):
        self.assertEqual(self.servicio.procesar_sanciones_por_vencimiento(), 1)
        anterior = self.consultar_sancion_de_prueba()['id_sancion']
        self.assertEqual(self.servicio.evaluar_falta_en_detalle_prestamo(1, 1, dict(
            causa='CUSTODIA', gravedad='GRAVE', motivo='El caso se reevaluó.',
        ), 2), anterior)
        self.servicio.anular_sancion(anterior, 'Se anuló el registro anterior.', 1)
        self.ejecutar_sql_de_prueba("""DELETE FROM historial_estado WHERE entidad='SANCION' AND id_entidad=%s
            AND datos->>'$.evento'='APLICACION_SANCION'""", (anterior,))
        self.assertEqual(self.servicio.procesar_sanciones_por_vencimiento(), 0)
        self.registrar_devolucion_del_bien_de_prueba()
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT causa,estado FROM sancion'),
                         [dict(causa='CUSTODIA', estado='ANULADA')])

    def test_eliminar_politica_usada_muestra_conflicto_y_conserva_prestamo(self):
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        respuesta = cliente.post('/politicas/1/eliminar', data=dict(csrf_token='token'))
        self.assertEqual(respuesta.status_code, 409)
        self.assertIn('tiene préstamos asociados', respuesta.get_data(as_text=True))
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_politica FROM detalle_prestamo'), [{'id_politica': 1}])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_politica FROM politica_prestamo'), [{'id_politica': 1}])

    def test_dos_revisiones_crean_una_sola_sancion_y_mysql_protege_la_unicidad(self):
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=UTC_TIMESTAMP()-INTERVAL 1 SECOND')
        barrera = Barrier(2, timeout=10)

        def revisar(_):
            barrera.wait()
            return self.servicio.procesar_sanciones_por_vencimiento()

        with ThreadPoolExecutor(max_workers=2) as hilos:
            self.assertCountEqual(hilos.map(revisar, range(2)), (0, 1))
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_detalle,causa,estado FROM sancion'),
                         [dict(id_detalle=1, causa='RETRASO', estado='ACTIVA')])
        self.assertEqual(self.ejecutar_sql_de_prueba("""SELECT COUNT(*) AS total FROM historial_estado
            WHERE entidad='SANCION' AND estado_nuevo='ACTIVA'"""), [dict(total=1)])
        with self.assertRaises(mysql.connector.IntegrityError):
            self.ejecutar_sql_de_prueba("""INSERT INTO sancion(id_detalle,causa,motivo,fecha,gravedad)
                VALUES(1,'PERDIDA','Prueba de unicidad',UTC_TIMESTAMP(),'GRAVE')""")

    def test_reparacion_pendiente_remite_a_sancion_y_regulariza_el_bien(self):
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        sancion = self.consultar_sancion_de_prueba()
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        respuesta = cliente.get('/bienes/1')
        self.assertIn(f'/sanciones/{sancion["id_sancion"]}', respuesta.get_data(as_text=True))
        respuesta = cliente.post('/bienes/1/estado', data=dict(
            csrf_token='token', estado='DISPONIBLE', estado_esperado='DANADO', motivo='Reparación',
        ))
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(self.consultar_sancion_de_prueba()['estado_bien'], 'DANADO')
        self.servicio.regularizar_sancion(
            sancion['id_sancion'], dict(tipo_regularizacion='REPARACION', observacion='Verificado'), 2,
        )
        actual = self.consultar_sancion_de_prueba()
        self.assertEqual((actual['estado_bien'], actual['tipo_regularizacion']), ('DISPONIBLE', 'REPARACION'))

    def test_acepta_reparacion_registrada_previamente_desde_inventario(self):
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        sancion = self.consultar_sancion_de_prueba()
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='DISPONIBLE' WHERE id_bien=1")
        self.servicio.regularizar_sancion(
            sancion['id_sancion'], dict(tipo_regularizacion='REPARACION', observacion='Verificado'), 2,
        )
        self.assertEqual(self.consultar_sancion_de_prueba()['tipo_regularizacion'], 'REPARACION')

    def test_reporte_e_historial_coinciden_en_bien_perdido(self):
        from repositorio.reportes.repositorio_reporte_sql import RepositorioReporteSQL
        from servicios.reportes.servicio_reporte import ServicioAplicacionReporte

        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=DATE_ADD(UTC_TIMESTAMP(),INTERVAL 1 HOUR)')
        self.reportar_perdida_del_bien_de_prueba()
        reportes = ServicioAplicacionReporte(RepositorioReporteSQL(self.conexion))
        reporte = reportes.consultar_reporte_filtrado(dict(tipo='prestamos'))
        historial = reportes.consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario='ORIGINAL'))
        self.assertEqual(reporte['filas'][0]['situacion'], 'PERDIDO')
        self.assertEqual(historial['prestamos_agrupados'][0]['detalles'][0]['situacion'], 'PERDIDO')

    def test_posicion_reserva_coincide_con_orden_de_atencion(self):
        from repositorio.prestamos.repositorio_reserva_sql import RepositorioReservaSQL

        repo = RepositorioReservaSQL(self.conexion)
        for identificador, (orden, requerida, vence) in enumerate(
            ((4, 60, 180), (3, -120, -60), (2, -30, 60), (1, -15, 60), (1, 30, 180)), 1
        ):
            self.ejecutar_sql_de_prueba('''INSERT INTO reserva(id_reserva,dni_persona,fecha_solicitud,
                fecha_requerida,fecha_limite_vencimiento) VALUES(%s,'20000001',%s,%s,%s)''',
                (identificador, self.ahora - timedelta(days=orden), self.ahora + timedelta(minutes=requerida),
                 self.ahora + timedelta(minutes=vence)))
            self.ejecutar_sql_de_prueba('INSERT INTO detalle_reserva(id_reserva,id_recurso) VALUES(%s,1)',
                                       (identificador,))
        self.assertEqual({r['id_reserva']: r['posicion'] for r in repo.consultar_reservas()},
                         {1: 4, 2: None, 3: 1, 4: 2, 5: 3})
        with repo.transaccion() as op:
            self.assertEqual(op.consultar_primera_reserva_en_espera(1, self.ahora), 3)
        self.ejecutar_sql_de_prueba("UPDATE reserva SET estado='CANCELADA' WHERE id_reserva IN (3,4)")
        with repo.transaccion() as op:
            self.assertEqual(op.consultar_primera_reserva_en_espera(1, self.ahora), 5)

    def test_reservas_cerradas_conservan_historial_del_bien_liberado(self):
        from repositorio.prestamos.repositorio_reserva_sql import RepositorioReservaSQL
        from repositorio.reportes.repositorio_reporte_sql import RepositorioReporteSQL
        from servicios.prestamos.servicio_reserva import ServicioAplicacionReserva
        from servicios.reportes.servicio_reporte import ServicioAplicacionReporte

        repositorio = RepositorioReservaSQL(self.conexion)
        reservas = ServicioAplicacionReserva(repositorio)
        reportes = ServicioAplicacionReporte(RepositorioReporteSQL(self.conexion))
        for accion, estado in (('cancelar', 'CANCELADA'), ('rechazar', 'RECHAZADA'),
                               ('expirar', 'EXPIRADA'), ('automatica', 'EXPIRADA')):
            with self.subTest(accion=accion):
                self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='RESERVADO' WHERE id_bien=2")
                self.ejecutar_sql_de_prueba('''INSERT INTO reserva(dni_persona,fecha_solicitud,
                    fecha_requerida,fecha_preparacion,fecha_limite_vencimiento,estado)
                    VALUES('20000001',%s,%s,%s,%s,'LISTA_PARA_RETIRO')''',
                    (self.ahora - timedelta(days=2), self.ahora - timedelta(days=1),
                     self.ahora - timedelta(hours=2), self.ahora - timedelta(minutes=1)))
                identificador = self.ejecutar_sql_de_prueba('SELECT MAX(id_reserva) AS id FROM reserva')[0]['id']
                self.ejecutar_sql_de_prueba('INSERT INTO detalle_reserva(id_reserva,id_recurso,id_bien) VALUES(%s,1,2)',
                                           (identificador,))
                if accion == 'automatica':
                    self.assertEqual(reservas.procesar_reservas_vencidas(), 1)
                    self.assertEqual(reservas.procesar_reservas_vencidas(), 0)
                else:
                    getattr(reservas, accion + '_reserva')(identificador, {'motivo': 'Cierre de prueba'}, 2)
                reserva = repositorio.consultar_reserva(identificador)
                self.assertEqual(reserva['estado'], estado)
                self.assertEqual(repositorio.consultar_detalles_de_reserva(identificador)[0]['id_bien'], 2)
                with repositorio.transaccion() as op:
                    self.assertEqual(op.consultar_bien_disponible(1), 2)
                historial = reportes.consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario='OTRO'))
                self.assertIn(identificador, [r['id_reserva'] for r in historial['reservas']])
                self.assertTrue(any(h['id_reserva'] == identificador and h['estado_nuevo'] == estado
                                    for h in historial['historial_reservas']))
                fila = next(f for f in historial['filas'] if f['evento'] == 'Estado de solicitud'
                            and f['referencia'] == f'Solicitud #{identificador}')
                self.assertEqual((fila['codigo_inventario'], fila['recurso']), ('OTRO', 'Laptop de pruebas'))
                persona = reportes.consultar_reporte_filtrado(dict(tipo='historial_persona', dni_persona='20000001'))
                fila = next(f for f in persona['filas'] if f['evento'] == 'Estado de solicitud'
                            and f['referencia'] == f'Solicitud #{identificador}')
                self.assertEqual((fila['codigo_inventario'], fila['recurso']), ('OTRO', 'Laptop de pruebas'))

    def test_plazos_de_sancion_requieren_administrador_y_version_vigente(self):
        self.servicio.procesar_sanciones_por_vencimiento()
        config, version = self.servicio.consultar_configuracion_sanciones()
        nuevos = dict(dias_leve=5, dias_grave=45, dias_espera_perdida=2)
        with self.assertRaises(PermissionError):
            self.servicio.guardar_configuracion_sanciones(nuevos, version, 2)
        self.servicio.guardar_configuracion_sanciones(nuevos, version, 1)
        with self.assertRaises(Conflicto):
            self.servicio.guardar_configuracion_sanciones(config, version, 1)
        self.assertEqual(self.consultar_sancion_de_prueba()['dias_leve'], 14)
        self.assertEqual(self.servicio.consultar_configuracion_sanciones()[0]['dias_leve'], 5)
        self.assertEqual(len(self.repo.consultar_historial_estado('CONFIGURACION_SANCIONES', 1)), 1)
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='PRESTADO' WHERE id_bien=2")
        self.ejecutar_sql_de_prueba('''INSERT INTO detalle_prestamo(id_detalle,id_prestamo,id_bien,id_politica,fecha_limite_devolucion)
            VALUES(2,1,2,1,DATE_SUB(UTC_TIMESTAMP(),INTERVAL 1 MINUTE))''')
        self.servicio.procesar_sanciones_por_vencimiento()
        nueva = next(s for s in self.repo.consultar_sanciones() if s['id_detalle'] == 2)
        self.assertEqual((nueva['dias_leve'], nueva['dias_grave'], nueva['dias_espera_perdida']), (5, 45, 2))

    def test_devolucion_puntual_danada_aplica_grave(self):
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=DATE_ADD(UTC_TIMESTAMP(),INTERVAL 1 HOUR)')
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        s = self.consultar_sancion_de_prueba()
        self.assertEqual((s['gravedad'], s['causa']), ('GRAVE', 'DANIO'))
        self.assertEqual(s['fecha_fin'], s['fecha_inicio_nivel'] + timedelta(days=180))
        self.assertIsNone(s['fecha_regularizacion'])
        with self.assertRaises(Conflicto):
            self.servicio.levantar_sancion(s['id_sancion'], 'Devuelto', 1)

    def test_retraso_y_danio_elevan_el_mismo_incidente(self):
        self.servicio.procesar_sanciones_por_vencimiento()
        anterior = self.consultar_sancion_de_prueba()
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        actual = self.consultar_sancion_de_prueba()
        self.assertEqual(actual['id_sancion'], anterior['id_sancion'])
        self.assertEqual(actual['fecha'], anterior['fecha'])
        self.assertEqual(actual['gravedad'], 'GRAVE')
        self.assertEqual(len(self.repo.consultar_sanciones()), 1)

    def test_perdida_y_reposicion_cierran_pendiente_sin_fingir_devolucion(self):
        from repositorio.reportes.repositorio_reporte_sql import RepositorioReporteSQL
        from servicios.reportes.servicio_reporte import ServicioAplicacionReporte

        self.reportar_perdida_del_bien_de_prueba()
        self.registrar_reposicion_del_bien_de_prueba()
        s = self.consultar_sancion_de_prueba()
        self.assertEqual(s['estado_bien'], 'PERDIDO')
        self.assertIsNone(s['fecha_devolucion'])
        self.assertIsNotNone(s['fecha_cierre_regularizacion'])
        self.assertIsNotNone(s['id_bien_reposicion'])
        self.assertEqual(s['estado'], 'ACTIVA')
        self.assertEqual(self.prestamos_repo.consultar_prestamo(1)['estado_actual'], 'REGULARIZADO')
        self.assertEqual(self.prestamos_repo.consultar_resumen_prestamos()['prestamos_pendientes'], 0)
        self.assertTrue(self.repo.existen_sanciones_activas(['20000001']))
        reporte = ServicioAplicacionReporte(RepositorioReporteSQL(self.conexion))
        perdidas = reporte.consultar_reporte_filtrado(dict(tipo='danos_perdidas', estado='PERDIDO'))['filas']
        self.assertEqual([r['codigo_inventario'] for r in perdidas], ['ORIGINAL'])
        self.assertNotIn('Repuesto por bien', perdidas[0]['observacion'])
        with self.assertRaises(Conflicto):
            self.registrar_devolucion_del_bien_de_prueba()

    def test_reposicion_parcial_conserva_los_otros_bienes_pendientes(self):
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='PRESTADO' WHERE id_bien=2")
        self.ejecutar_sql_de_prueba('''INSERT INTO detalle_prestamo(id_detalle,id_prestamo,id_bien,id_politica,fecha_limite_devolucion)
            VALUES(2,1,2,1,DATE_ADD(UTC_TIMESTAMP(),INTERVAL 1 HOUR))''')
        self.reportar_perdida_del_bien_de_prueba()
        self.registrar_reposicion_del_bien_de_prueba()
        self.assertEqual(self.prestamos_repo.consultar_prestamo(1)['estado_actual'], 'PARCIALMENTE_DEVUELTO')
        self.assertEqual(self.prestamos_repo.consultar_resumen_prestamos()['prestamos_pendientes'], 1)
        self.prestamos.registrar_devolucion(1, dict(detalles=['2'], condicion_2='BUENO'), 2)
        self.assertEqual(self.prestamos_repo.consultar_prestamo(1)['estado_actual'], 'REGULARIZADO')

    def test_recuperacion_original_conserva_el_periodo_grave(self):
        self.reportar_perdida_del_bien_de_prueba()
        fin = self.consultar_sancion_de_prueba()['fecha_fin']
        self.servicio.regularizar_sancion(self.consultar_sancion_de_prueba()['id_sancion'], dict(
            tipo_regularizacion='RECUPERACION', codigo_recibido='ORIGINAL', observacion='Original recuperado en buen estado'), 2)
        s = self.consultar_sancion_de_prueba()
        self.assertIsNotNone(s['fecha_devolucion'])
        self.assertEqual((s['tipo_regularizacion'], s['estado'], s['fecha_fin']), ('RECUPERACION', 'ACTIVA', fin))
        self.assertEqual(s['estado_bien'], 'DISPONIBLE')

    def test_admin_anula_sancion_sin_borrar_el_pendiente(self):
        self.reportar_perdida_del_bien_de_prueba()
        sancion = self.consultar_sancion_de_prueba()['id_sancion']
        with self.assertRaises(PermissionError):
            self.servicio.anular_sancion(sancion, 'Aplicada por error', 2)
        self.servicio.anular_sancion(sancion, 'Aplicada por error', 1)
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ANULADA')
        self.assertEqual(self.prestamos_repo.consultar_resumen_prestamos()['prestamos_pendientes'], 1)
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        filas = {s['causa']: s['estado'] for s in self.repo.consultar_sanciones()}
        self.assertEqual(filas, {'DANIO': 'ACTIVA', 'PERDIDA': 'ANULADA'})

    def test_historial_conserva_el_levantamiento_y_muestra_una_sola_anulacion(self):
        from repositorio.reportes.repositorio_reporte_sql import RepositorioReporteSQL
        from servicios.reportes.servicio_reporte import ServicioAplicacionReporte

        self.registrar_devolucion_del_bien_de_prueba()
        sancion = self.consultar_sancion_de_prueba()['id_sancion']
        self.servicio.levantar_sancion(sancion, 'Demora del encargado al recibir', 2)
        self.servicio.anular_sancion(sancion, 'Registro aplicado por error', 1)
        self.ejecutar_sql_de_prueba('''INSERT INTO historial_estado(entidad,id_entidad,estado_anterior,estado_nuevo,
            fecha,observacion) VALUES('SANCION',%s,'ANULADA','ANULADA',UTC_TIMESTAMP(),'Nota posterior')''', (sancion,))
        reportes = ServicioAplicacionReporte(RepositorioReporteSQL(self.conexion))
        cierres = {
            'Levantamiento de sanción': ('LEVANTADA', '10000002', 'Demora del encargado al recibir'),
            'Anulación de sanción': ('ANULADA', '10000001', 'Registro aplicado por error'),
        }
        for formato in ('actual', 'historico'):
            with self.subTest(formato=formato):
                historial = reportes.consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario='ORIGINAL'))
                for evento, datos in cierres.items():
                    self.assertEqual([
                        (fila['estado_nuevo'], fila['dni_registrador'], fila['observacion'])
                        for fila in historial['filas'] if fila['evento'] == evento
                    ], [datos])
            if formato == 'actual':
                self.ejecutar_sql_de_prueba('''DELETE FROM historial_estado WHERE entidad='SANCION' AND id_entidad=%s
                    AND estado_anterior='LEVANTADA' AND estado_nuevo='ANULADA' ''', (sancion,))

    def test_historial_distingue_cumplimiento_automatico_sin_duplicar_el_motivo(self):
        self.registrar_devolucion_del_bien_de_prueba()
        self.ejecutar_sql_de_prueba(
            'UPDATE sancion SET fecha_fin=UTC_TIMESTAMP()-INTERVAL 1 SECOND'
        )
        self.servicio.procesar_sanciones_por_vencimiento()
        sancion = self.consultar_sancion_de_prueba()
        self.assertEqual(sancion['estado'], 'CUMPLIDA')

        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        consulta = '?tipo=historial_bien&codigo_inventario=ORIGINAL'
        respuesta = cliente.get('/reportes' + consulta)
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.get_data(as_text=True)
        tabla = html.split('<section id="sanciones-historial">', 1)[1].split('</section>', 1)[0]
        self.assertIn('<small>Cumplida:', tabla)
        self.assertNotIn('<small>Levantada:', tabla)
        self.assertEqual(tabla.count(sancion['motivo']), 1)
        self.assertIn('Cumplimiento de sanción', html)
        self.assertTrue(cliente.get('/reportes/exportar.pdf' + consulta).data.startswith(b'%PDF'))

    def test_encargado_integrante_no_puede_adjudicar_sancion_propia(self):
        self.ejecutar_sql_de_prueba("INSERT INTO participante_prestamo(id_prestamo,dni_persona) VALUES(1,'10000002')")
        with self.assertRaises(PermissionError):
            self.reportar_perdida_del_bien_de_prueba()
        self.prestamos.registrar_perdida_bien_material(1, 1, 'Pérdida comprobada', 1)
        sancion = self.consultar_sancion_de_prueba()['id_sancion']
        with self.assertRaises(PermissionError):
            self.servicio.levantar_sancion(sancion, 'Intento de levantamiento propio', 2)
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')

    def test_original_recuperado_despues_de_reponer_va_a_revision(self):
        self.ejecutar_sql_de_prueba("""INSERT INTO solicitud_ampliacion
            (id_detalle,dni_solicitante,cantidad,unidad,motivo,fecha_solicitud,fecha_limite_anterior)
            SELECT 1,'20000001',1,'HORAS','Terminar la práctica',UTC_TIMESTAMP(),fecha_limite_devolucion
            FROM detalle_prestamo WHERE id_detalle=1""")
        self.reportar_perdida_del_bien_de_prueba()
        self.registrar_reposicion_del_bien_de_prueba()
        fila = self.ejecutar_sql_de_prueba('SELECT estado,observacion_resolucion FROM solicitud_ampliacion')[0]
        self.assertEqual(fila['estado'], 'RECHAZADA')
        self.assertIn('pérdida', fila['observacion_resolucion'])
        anterior = self.consultar_sancion_de_prueba()
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        ficha = f'/sanciones/{anterior["id_sancion"]}'
        inventario = cliente.get('/bienes/1').get_data(as_text=True)
        self.assertIn(f'href="{ficha}"', inventario)
        self.assertNotIn('action="/bienes/1/estado"', inventario)
        for estado in ('DISPONIBLE', 'DANADO'):
            with self.subTest(estado=estado):
                rechazo = cliente.post('/bienes/1/estado', data=dict(
                    csrf_token='token', estado_esperado='PERDIDO', estado=estado, motivo='Encontrado en almacén',
                ))
                self.assertEqual(rechazo.status_code, 409)
        self.assertEqual(self.consultar_sancion_de_prueba()['estado_bien'], 'PERDIDO')
        self.assertIn('name="entregado_a"', cliente.get(ficha).get_data(as_text=True))
        recuperada = cliente.post(ficha + '/recuperar-original', data=dict(
            csrf_token='token', motivo='Encontrado en almacén', entregado_a='Taller escolar',
        ))
        self.assertEqual((recuperada.status_code, recuperada.location), (302, ficha))
        sancion = self.consultar_sancion_de_prueba()
        self.assertEqual(sancion['id_bien_reposicion'], anterior['id_bien_reposicion'])
        self.assertEqual(sancion['estado_bien'], 'MANTENIMIENTO')
        self.assertIsNotNone(sancion['fecha_recuperacion_original'])
        self.assertEqual(self.prestamos_repo.consultar_prestamo(1)['estado_actual'], 'REGULARIZADO')
        self.assertIn('Recibir de mantenimiento', cliente.get('/bienes/1').get_data(as_text=True))
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='PERDIDO' WHERE id_bien=2")
        cambio_normal = cliente.post('/bienes/2/estado', data=dict(
            csrf_token='token', estado_esperado='PERDIDO', estado='DISPONIBLE', motivo='Hallado en el inventario',
        ))
        self.assertEqual(cambio_normal.status_code, 302)

    def test_plazo_cumplido_sin_reponer_no_libera_y_reposicion_posterior_cumple(self):
        self.reportar_perdida_del_bien_de_prueba()
        self.ejecutar_sql_de_prueba('UPDATE sancion SET fecha_fin=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 1 DAY)')
        self.servicio.procesar_sanciones_por_vencimiento()
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')
        self.assertTrue(self.servicio.consultar_sancion(self.consultar_sancion_de_prueba()['id_sancion'])['revision_administrador'])
        self.registrar_reposicion_del_bien_de_prueba()
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'CUMPLIDA')
        self.assertFalse(self.repo.existen_sanciones_activas(['20000001']))

    def test_muy_grave_solo_admin_sin_cierre_automatico(self):
        self.reportar_perdida_del_bien_de_prueba()
        s = self.consultar_sancion_de_prueba()
        datos = dict(causa='PERDIDA', gravedad='MUY_GRAVE', motivo='Evaluación administrativa del caso')
        with self.assertRaises(PermissionError):
            self.servicio.reevaluar_sancion(s['id_sancion'], datos, 2)
        self.assertEqual(self.consultar_sancion_de_prueba()['gravedad'], 'GRAVE')
        self.servicio.reevaluar_sancion(s['id_sancion'], datos, 1)
        self.assertIsNone(self.consultar_sancion_de_prueba()['fecha_fin'])
        self.registrar_reposicion_del_bien_de_prueba()
        self.servicio.procesar_sanciones_por_vencimiento()
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')
        with self.assertRaises(PermissionError):
            self.servicio.levantar_sancion(s['id_sancion'], 'Reposición comprobada', 2)
        self.servicio.levantar_sancion(s['id_sancion'], 'Rehabilitación autorizada', 1)
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'LEVANTADA')

    def test_elevar_no_borra_una_reposicion_ya_aceptada(self):
        self.reportar_perdida_del_bien_de_prueba()
        self.registrar_reposicion_del_bien_de_prueba()
        original = self.consultar_sancion_de_prueba()
        self.servicio.reevaluar_sancion(original['id_sancion'], dict(
            causa='PERDIDA', gravedad='MUY_GRAVE', motivo='Evaluación del impacto del incidente'), 1)
        actual = self.consultar_sancion_de_prueba()
        self.assertEqual(actual['fecha_regularizacion'], original['fecha_regularizacion'])
        self.assertEqual(actual['id_bien_reposicion'], original['id_bien_reposicion'])
        self.assertIsNone(actual['fecha_fin'])

    def test_encargado_puede_recibir_original_danado_con_muy_grave(self):
        self.reportar_perdida_del_bien_de_prueba()
        self.servicio.reevaluar_sancion(self.consultar_sancion_de_prueba()['id_sancion'], dict(
            causa='PERDIDA', gravedad='MUY_GRAVE', motivo='Evaluación administrativa'), 1)
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        s = self.consultar_sancion_de_prueba()
        self.assertEqual((s['gravedad'], s['causa']), ('MUY_GRAVE', 'DANIO'))
        self.assertIsNotNone(s['fecha_devolucion'])
        self.assertIsNone(s['fecha_regularizacion'])
        self.servicio.regularizar_sancion(s['id_sancion'], dict(
            tipo_regularizacion='REPARACION', observacion='Reparación comprobada'), 2)
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')

    def test_dos_procesadores_no_duplican_sancion(self):
        with ThreadPoolExecutor(max_workers=2) as procesos:
            resultados = list(procesos.map(lambda _: self.servicio.procesar_sanciones_por_vencimiento(), range(2)))
        self.assertEqual(sum(resultados), 1)
        self.assertEqual(len(self.repo.consultar_sanciones()), 1)

    def test_devolucion_leve_no_perdona_automaticamente_y_encargado_decide(self):
        self.registrar_devolucion_del_bien_de_prueba()
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')
        with self.assertRaises(ValueError):
            self.servicio.levantar_sancion(self.consultar_sancion_de_prueba()['id_sancion'], '', 2)
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        ficha = f'/sanciones/{self.consultar_sancion_de_prueba()["id_sancion"]}'
        self.assertIn('name="origen" value="prestamo"', cliente.get(ficha + '?origen=prestamo').get_data(as_text=True))
        cierre = cliente.post(ficha + '/levantar', data=dict(
            csrf_token='token', justificacion='Demora del encargado al recibir', origen='prestamo',
        ))
        self.assertEqual((cierre.status_code, cierre.location), (302, '/prestamos/1#devolucion'))
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'LEVANTADA')

    def test_solo_administrador_levanta_grave_regularizada_antes_del_plazo(self):
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        identificador = self.consultar_sancion_de_prueba()['id_sancion']
        ficha = f'/sanciones/{identificador}'
        accion = ficha + '/levantar'
        admin = self.crear_cliente_para_rol('ADMINISTRADOR')
        encargado = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        datos = dict(csrf_token='token', justificacion='Reparación verificada')
        self.assertEqual(admin.post(accion, data=datos).status_code, 409)
        self.assertNotIn(f'action="{accion}"', admin.get(ficha).get_data(as_text=True))
        self.servicio.regularizar_sancion(identificador, dict(
            tipo_regularizacion='REPARACION', observacion='Reparación comprobada',
        ), 2)
        anterior = self.consultar_sancion_de_prueba()
        self.assertNotIn(f'action="{accion}"', encargado.get(ficha).get_data(as_text=True))
        self.assertEqual(encargado.post(accion, data=datos).status_code, 403)
        self.ejecutar_sql_de_prueba("INSERT INTO participante_prestamo(id_prestamo,dni_persona) VALUES (1,'10000001')")
        self.assertEqual(admin.post(accion, data=datos).status_code, 403)
        self.ejecutar_sql_de_prueba("DELETE FROM participante_prestamo WHERE id_prestamo=1 AND dni_persona='10000001'")
        for justificacion in ('', ' ', 'x' * 256):
            with self.subTest(longitud=len(justificacion)):
                respuesta = admin.post(accion, data=dict(datos, justificacion=justificacion))
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn(f'action="{accion}"', respuesta.get_data(as_text=True))
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')
        filtros = '?estado=ACTIVA&q=original'
        cierre = admin.post(accion + filtros, data=datos)
        self.assertEqual((cierre.status_code, cierre.location), (302, ficha + filtros))
        actual = self.consultar_sancion_de_prueba()
        self.assertEqual((actual['estado'], actual['dni_cierre']), ('LEVANTADA', '10000001'))
        self.assertLess(actual['fecha_cierre'], actual['fecha_fin'])
        self.assertEqual(actual['fecha_fin'], anterior['fecha_fin'])
        self.assertEqual(actual['fecha_regularizacion'], anterior['fecha_regularizacion'])
        self.assertIn('Levantada', admin.get(cierre.location).get_data(as_text=True))
        self.assertEqual(admin.post(accion, data=datos).status_code, 409)
        historial = self.repo.consultar_historial_estado('SANCION', identificador)
        self.assertEqual([h['observacion'] for h in historial if h['estado_nuevo'] == 'LEVANTADA'], [datos['justificacion']])

    def test_cumplimiento_y_levantamiento_concurrentes_registran_un_cierre(self):
        self.reportar_perdida_del_bien_de_prueba()
        self.registrar_reposicion_del_bien_de_prueba()
        identificador = self.consultar_sancion_de_prueba()['id_sancion']
        self.ejecutar_sql_de_prueba('UPDATE sancion SET fecha_fin=UTC_TIMESTAMP()-INTERVAL 1 SECOND')
        inicio = Barrier(2)

        def levantar():
            inicio.wait(timeout=10)
            try:
                self.servicio.levantar_sancion(identificador, 'Reposición aceptada', 1)
            except Conflicto as error:
                self.assertIn('ya no está activa', str(error))

        def procesar():
            inicio.wait(timeout=10)
            self.servicio.procesar_sanciones_por_vencimiento()

        with ThreadPoolExecutor(max_workers=2) as procesos:
            levantamiento = procesos.submit(levantar)
            cumplimiento = procesos.submit(procesar)
            levantamiento.result(timeout=15)
            cumplimiento.result(timeout=15)
        estado = self.consultar_sancion_de_prueba()['estado']
        self.assertIn(estado, ('LEVANTADA', 'CUMPLIDA'))
        historial = self.repo.consultar_historial_estado('SANCION', identificador)
        self.assertEqual([h['estado_nuevo'] for h in historial if h['estado_nuevo'] in ('LEVANTADA', 'CUMPLIDA')], [estado])

    def test_leve_cumple_solo_despues_de_devolver(self):
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 16 DAY)')
        self.servicio.procesar_sanciones_por_vencimiento()
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')
        self.registrar_devolucion_del_bien_de_prueba()
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'CUMPLIDA')

    def test_posible_perdida_es_solo_alerta(self):
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 22 DAY)')
        self.servicio.procesar_sanciones_por_vencimiento()
        s = self.servicio.consultar_sancion(self.consultar_sancion_de_prueba()['id_sancion'])
        self.assertTrue(s['posible_perdida'])
        self.assertEqual((s['gravedad'], s['estado_bien']), ('LEVE', 'PRESTADO'))

    def test_reparacion_no_acorta_sancion_grave(self):
        self.registrar_devolucion_del_bien_de_prueba('DANADO')
        self.servicio.regularizar_sancion(self.consultar_sancion_de_prueba()['id_sancion'], dict(
            tipo_regularizacion='REPARACION', observacion='Reparación comprobada y funcionamiento verificado'), 2)
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'ACTIVA')
        self.assertEqual(self.consultar_sancion_de_prueba()['estado_bien'], 'DISPONIBLE')
        self.ejecutar_sql_de_prueba('UPDATE sancion SET fecha_fin=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 1 SECOND)')
        self.servicio.procesar_sanciones_por_vencimiento()
        self.assertEqual(self.consultar_sancion_de_prueba()['estado'], 'CUMPLIDA')

    def test_reposicion_invalida_revierte_toda_la_operacion(self):
        self.reportar_perdida_del_bien_de_prueba()
        with self.assertRaises(ValueError):
            self.registrar_reposicion_del_bien_de_prueba(codigo='ORIGINAL')
        s = self.consultar_sancion_de_prueba()
        self.assertIsNone(s['fecha_regularizacion'])
        self.assertIsNone(s['fecha_cierre_regularizacion'])
        self.assertEqual(len(self.ejecutar_sql_de_prueba('SELECT * FROM bien_material')), 2)

    def test_salida_sin_permiso_exige_evaluacion_y_respeta_politica_aplicada(self):
        datos = dict(causa='SALIDA_NO_AUTORIZADA', gravedad='GRAVE', motivo='Retiro del equipo verificado')
        cliente = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        self.ejecutar_sql_de_prueba('UPDATE politica_prestamo SET permite_salida=1')
        vista = cliente.get('/prestamos/1').get_data(as_text=True)
        self.assertIn('Reportar pérdida', vista)
        self.assertNotIn('Evaluar falta', vista)
        with self.assertRaises(Conflicto):
            self.servicio.evaluar_falta_en_detalle_prestamo(1, 1, datos, 2)
        self.assertFalse(self.repo.consultar_sanciones())
        self.ejecutar_sql_de_prueba('UPDATE politica_prestamo SET permite_salida=0')
        vista = cliente.get('/prestamos/1').get_data(as_text=True)
        self.assertIn('<option value="SALIDA_NO_AUTORIZADA">', vista)
        self.assertNotIn('<option value="PERDIDA">', vista)
        self.assertNotIn('<option value="DANIO">', vista)
        self.registrar_devolucion_del_bien_de_prueba()
        self.servicio.reevaluar_sancion(self.consultar_sancion_de_prueba()['id_sancion'], datos, 2)
        self.assertEqual(self.consultar_sancion_de_prueba()['gravedad'], 'GRAVE')
        self.assertIsNotNone(self.consultar_sancion_de_prueba()['fecha_regularizacion'])

    def test_pantallas_de_sancion_exigen_permiso_y_token_csrf(self):
        self.reportar_perdida_del_bien_de_prueba()
        identificador = self.consultar_sancion_de_prueba()['id_sancion']
        admin = self.crear_cliente_para_rol('ADMINISTRADOR')
        self.assertEqual(admin.get('/sanciones').status_code, 200)
        self.assertIn('Configurar plazos', admin.get('/sanciones').get_data(as_text=True))
        detalle = admin.get(f'/sanciones/{identificador}')
        self.assertEqual(detalle.status_code, 200)
        self.assertIn('Reposición equivalente', detalle.get_data(as_text=True))
        self.assertEqual(admin.get('/prestamos/1').status_code, 200)
        self.assertEqual(admin.post(f'/sanciones/{identificador}/regularizar', data={}).status_code, 400)
        encargado = self.crear_cliente_para_rol('ENCARGADO_PRESTAMOS')
        self.assertNotIn('Configurar plazos', encargado.get('/sanciones').get_data(as_text=True))
        self.assertEqual(encargado.post('/sanciones/configuracion', data=dict(
            csrf_token='token', dias_leve=14, dias_grave=180, dias_espera_perdida=7,
        )).status_code, 403)
        self.assertEqual(encargado.post(f'/sanciones/{identificador}/evaluar', data=dict(
            csrf_token='token', causa='PERDIDA', gravedad='MUY_GRAVE', motivo='Intento no autorizado',
        )).status_code, 403)
        usuario = self.crear_cliente_para_rol('USUARIO')
        self.assertEqual(usuario.get('/sanciones').status_code, 403)
        self.assertEqual(usuario.post(f'/sanciones/{identificador}/levantar', data=dict(
            csrf_token='token', justificacion='Intento no autorizado',
        )).status_code, 403)

    def test_reportes_exportan_gravedad_y_distinguen_reposicion_de_devolucion(self):
        self.reportar_perdida_del_bien_de_prueba()
        self.registrar_reposicion_del_bien_de_prueba()
        cliente = self.crear_cliente_para_rol('ADMINISTRADOR')
        reporte = cliente.get('/reportes?tipo=prestamos')
        self.assertEqual(reporte.status_code, 200)
        self.assertIn('Regularizado', reporte.get_data(as_text=True))
        csv = cliente.get('/reportes/exportar.csv?tipo=sanciones')
        self.assertEqual(csv.status_code, 200)
        self.assertIn('gravedad', csv.get_data(as_text=True))
        self.assertIn('GRAVE', csv.get_data(as_text=True))
        self.assertIn('REPOSICION', csv.get_data(as_text=True))
        pdf = cliente.get('/reportes/exportar.pdf?tipo=sanciones')
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.data.startswith(b'%PDF'))
        historial = cliente.get('/reportes?tipo=historial_persona&dni_persona=20000001')
        self.assertEqual(historial.status_code, 200)
        self.assertIn('Regularización por reposición', historial.get_data(as_text=True))


class InstalacionDatosPruebaMySQLTest(BaseMySQLTest):
    archivo_sql = 'datos_prueba.sql'
    base_en_archivo_sql = 'prestamos_escuela_pruebas'

    def test_instalacion_desde_datos_prueba_carga_el_esquema_y_los_ejemplos(self):
        bienes = self.ejecutar_sql_de_prueba('''SELECT COUNT(*) total,
            COUNT(DISTINCT identificador_sistema) identificadores FROM bien_material''')[0]
        self.assertEqual(bienes, dict(total=121, identificadores=121))
        columnas = self.ejecutar_sql_de_prueba('SHOW COLUMNS FROM solicitud_ampliacion')
        self.assertNotIn('id_prestamo', [columna['Field'] for columna in columnas])
        resumen = self.ejecutar_sql_de_prueba('''SELECT
            (SELECT COUNT(*) FROM usuario_sistema WHERE estado_cuenta='ACTIVA') AS cuentas,
            (SELECT COUNT(*) FROM solicitud_ampliacion a JOIN detalle_prestamo d USING (id_detalle)
             WHERE a.estado='APROBADA' AND d.ampliado=TRUE) AS ampliaciones,
            (SELECT COUNT(*) FROM sancion WHERE fecha_recuperacion_original IS NOT NULL) AS recuperaciones,
            (SELECT COUNT(*) FROM historial_estado WHERE entidad='INCIDENCIA_HISTORICA') AS incidencias_archivadas,
            (SELECT COUNT(*) FROM historial_estado WHERE entidad='RECTIFICACION_DEVOLUCION'
             AND datos IS NOT NULL) AS rectificaciones''')[0]
        self.assertEqual(resumen, dict(cuentas=12, ampliaciones=1, recuperaciones=1, rectificaciones=1,
                                       incidencias_archivadas=9))


class AltaInicialMySQLTest(BaseMySQLTest):
    def ejecutar_alta(self, argumentos):
        from herramientas.crear_administrador import ejecutar_desde_consola

        entorno = dict(DB_HOST='127.0.0.1', DB_PORT=str(self.config['port']),
                       DB_NAME=self.nombre_base, DB_USER='root', DB_PASSWORD=self.config['password'])
        salida, errores = StringIO(), StringIO()
        with patch.dict(os.environ, entorno), redirect_stdout(salida), redirect_stderr(errores):
            resultado = ejecutar_desde_consola(argumentos)
        return resultado, salida.getvalue(), errores.getvalue()

    def test_alta_inicial_en_base_vacia(self):
        args = ['--dni', '10000001', '--nombres', 'Ana', '--apellidos', 'Prueba',
                '--correo', 'ana@example.edu', '--codigo-empleado', 'ADM001',
                '--area', 'Administración', '--usuario', 'ana']
        resultado, salida, errores = self.ejecutar_alta(args)
        self.assertEqual(resultado, 0, errores)
        args[1] = '10000002'
        self.assertEqual(self.ejecutar_alta(args)[0], 1)
        codigo = salida.splitlines()[1].split(': ', 1)[1]
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni FROM persona'), [{'dni': '10000001'}])
        with patch('app.obtener_clave_de_sesion_flask', return_value='prueba-alta-inicial'):
            app = create_app(dict(TESTING=True, MYSQL_CONFIG=self.config))
        cliente = app.test_client()
        self.assertEqual(cliente.get('/cuentas/activar').status_code, 200)
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        clave = 'UnaClaveNueva2026!'
        respuesta = cliente.post('/cuentas/activar', data=dict(csrf_token=csrf, usuario='ana', codigo=codigo,
                                                              clave_nueva=clave, confirmacion=clave))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.location, '/login')
        cliente.get('/login')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        self.assertEqual(cliente.post('/login', data=dict(csrf_token=csrf, usuario='ana', clave=clave)).location, '/')
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT rol FROM usuario_sistema'), [{'rol': 'ADMINISTRADOR'}])

    def test_alta_inicial_con_dni_conserva_los_datos_del_estudiante(self):
        with self.conexion.abrir_sesion(guardar_cambios=True) as cursor:
            cursor.execute("""INSERT INTO persona(dni,nombres,apellidos,correo)
                VALUES('20000001','Ana','Prueba','ana@example.edu')""")
            cursor.execute("INSERT INTO estudiante(dni,cui) VALUES('20000001','20100001')")

        args = ['--dni', '20000001', '--usuario', 'ana']
        resultado, _, error = self.ejecutar_alta([
            *args, '--nombres', 'Otro', '--apellidos', 'Nombre', '--correo', 'otro@example.edu',
            '--codigo-empleado', 'ADM001', '--area', 'Administración',
        ])
        self.assertEqual(resultado, 1)
        self.assertIn('El DNI ya está registrado', error)

        resultado, salida, errores = self.ejecutar_alta(args)
        self.assertEqual(resultado, 0, errores)
        self.assertIn('Código de activación:', salida)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni_persona,nombre_usuario,rol FROM usuario_sistema'),
                         [dict(dni_persona='20000001', nombre_usuario='ana', rol='ADMINISTRADOR')])
        self.assertEqual(self.ejecutar_sql_de_prueba('''SELECT p.nombres,p.apellidos,p.correo,e.cui FROM persona p
            JOIN estudiante e ON e.dni=p.dni'''),
            [dict(nombres='Ana', apellidos='Prueba', correo='ana@example.edu', cui='20100001')])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni FROM administrativo'), [])

    def test_alta_inicial_con_dni_rechaza_personas_inactivas_o_inexistentes(self):
        self.ejecutar_sql_de_prueba("""INSERT INTO persona(dni,nombres,apellidos,estado,correo)
            VALUES('20000001','Ana','Prueba','INACTIVA','ana@example.org')""")
        for dni, mensaje in (('20000001', 'La persona debe estar activa'), ('20000002', 'El DNI no está registrado')):
            with self.subTest(dni=dni):
                resultado, _, error = self.ejecutar_alta(['--dni', dni, '--usuario', 'ana'])
                self.assertEqual(resultado, 1)
                self.assertIn(mensaje, error)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_usuario FROM usuario_sistema'), [])

    def test_alta_inicial_registra_estudiante_nuevo(self):
        args = [
            '--tipo', 'ESTUDIANTE', '--dni', '20000001', '--usuario', 'ana',
            '--nombres', 'Ana', '--apellidos', 'Prueba', '--cui', '20100001',
        ]
        resultado, _, errores = self.ejecutar_alta(args)
        self.assertEqual(resultado, 1)
        self.assertIn('Correo: obligatorio', errores)
        resultado, _, errores = self.ejecutar_alta([*args, '--correo', 'ana@example.edu'])
        self.assertEqual(resultado, 0, errores)
        self.assertEqual(self.ejecutar_sql_de_prueba('''SELECT e.dni,e.cui,e.estado_matricula,u.rol
            FROM estudiante e JOIN usuario_sistema u ON u.dni_persona=e.dni'''),
            [dict(dni='20000001', cui='20100001', estado_matricula='VIGENTE', rol='ADMINISTRADOR')])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni FROM administrativo'), [])

    def test_alta_inicial_registra_docente_nuevo(self):
        args = [
            '--tipo', 'docente', '--dni', '10000001', '--usuario', 'ana',
            '--nombres', 'Ana', '--apellidos', 'Prueba', '--correo', 'ana@example.edu',
            '--codigo-docente', 'DOC001', '--departamento-academico', 'Ingeniería',
            '--facultad', 'Ingeniería', '--escuela-profesional', 'Sistemas',
        ]
        with self.assertRaises(SystemExit) as salida:
            self.ejecutar_alta([*args, '--codigo-empleado', 'ADM001'])
        self.assertEqual(salida.exception.code, 2)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni FROM persona'), [])

        resultado, _, errores = self.ejecutar_alta(args)
        self.assertEqual(resultado, 0, errores)
        self.assertEqual(self.ejecutar_sql_de_prueba('''SELECT d.dni,d.codigo_docente,d.escuela_profesional,u.rol
            FROM docente d JOIN usuario_sistema u ON u.dni_persona=d.dni'''),
            [dict(dni='10000001', codigo_docente='DOC001', escuela_profesional='Sistemas', rol='ADMINISTRADOR')])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni FROM administrativo'), [])


if __name__ == '__main__':
    unittest.main()
