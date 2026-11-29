"""Integración con MySQL del cierre de pendientes del informe.

Cubre SEG-01, SEG-02, SEG-03, AUT-01, AUT-02, MAN-01, AMP-01, OPE-01 y casos de
PRU-01 y PRU-03. Usa la misma base exclusiva de pruebas que test_sanciones_mysql:
requiere TEST_MYSQL_PORT (y TEST_MYSQL_PASSWORD si corresponde); cada caso crea y borra
su propia base, nunca la de la aplicación.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import re
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

from werkzeug.security import generate_password_hash

from app import create_app, crear_servicios, procesar_vencimientos
from dominio.compartido.validacion import LIMA, Conflicto
from dominio.gestion_control.politica_prestamo import PoliticaPrestamo
from dominio.gestion_prestamos.prestamo import Prestamo
from dominio.gestion_prestamos.solicitud_ampliacion import SolicitudAmpliacion
from herramientas.migrar_mantenimiento import migrar_mantenimiento
from herramientas.migrar_prestamos import migrar_prestamos
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL
from servicios.control.servicio_procesador import ServicioAplicacionProcesador
from tests.integracion.test_sanciones_mysql import BaseMySQLTest
from tests.soporte_roles import crear_cliente_con_sesion_simulada

CLAVE = 'ClavePrueba2026!'


def capturar_resultado_o_excepcion(funcion, *args):
    try:
        return 'ok', funcion(*args)
    except Exception as error:  # Las pruebas comparan qué operaciones fallaron.
        return 'error', error


class CierreMySQLTest(BaseMySQLTest):
    def setUp(self):
        super().setUp()
        clave = generate_password_hash(CLAVE, method='pbkdf2:sha256:1000')
        with self.conexion.abrir_sesion(guardar_cambios=True) as cur:
            for documento, nombre in (('10000001', 'Admin'), ('10000002', 'Encargado'),
                                      ('20000001', 'Lucia'), ('20000002', 'Diego')):
                cur.execute('INSERT INTO persona(dni,nombres,apellidos,estado,correo) VALUES(%s,%s,%s,%s,%s)',
                            (documento, nombre, 'Prueba', 'ACTIVA', f'{documento}@example.org'))
            for identificador, rol, documento, usuario in (
                (1, 'ADMINISTRADOR', '10000001', 'admin'),
                (2, 'ENCARGADO_PRESTAMOS', '10000002', 'encargado'),
                (3, 'USUARIO', '20000001', 'lucia'),
                (4, 'USUARIO', '20000002', 'diego'),
            ):
                cur.execute('''INSERT INTO usuario_sistema(id_usuario,dni_persona,nombre_usuario,
                    contrasena_hash,rol) VALUES(%s,%s,%s,%s,%s)''',
                            (identificador, documento, usuario, clave, rol))
            cur.execute("INSERT INTO estudiante(dni,cui) VALUES('20000001','20000001'),('20000002','20000002')")
            cur.execute("INSERT INTO categoria_recurso(id_categoria,nombre) VALUES(1,'Equipos')")
            cur.execute("INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(1,1,'Laptop')")
            cur.execute("""INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,estado)
                VALUES(1,1,'LAP-1','DISPONIBLE'),(2,1,'LAP-2','DISPONIBLE'),(3,1,'LAP-3','DISPONIBLE')""")
            cur.execute("""INSERT INTO politica_prestamo(id_politica,tipo_persona,id_categoria,
                plazo_maximo,unidad_plazo) VALUES(1,'ESTUDIANTE',1,3,'DIAS')""")
            cur.execute("INSERT INTO limite_articulos_prestamo VALUES('ESTUDIANTE',3)")
            cur.execute("""INSERT INTO configuracion_general(id_configuracion,hora_apertura,hora_cierre,
                dias_atencion,plazo_espera,plazo_retiro) VALUES(1,'00:00','23:59',127,2,24)""")
        self.servicios = crear_servicios(self.conexion)

    # Utilidades

    def registrar_prestamo_de_prueba(self, bienes=(1,), persona='20000001', participantes=(), actor=2, autorizacion=None):
        return self.servicios['prestamos'].registrar_prestamo(dict(
            dni_persona=persona, bienes=[str(b) for b in bienes], acepta_condiciones='1',
            tipo_prestamo='GRUPAL' if participantes else 'INDIVIDUAL', participantes=participantes,
            autorizacion=autorizacion,
        ), actor)

    def consultar_detalle_por_prestamo_y_bien(self, prestamo, bien):
        return self.ejecutar_sql_de_prueba('SELECT * FROM detalle_prestamo WHERE id_prestamo=%s AND id_bien=%s',
                             (prestamo, bien))[0]

    def crear_aplicacion_de_prueba(self):
        with patch('app.obtener_clave_de_sesion_flask', return_value='pruebas-cierre'):
            return create_app(dict(TESTING=True, MYSQL_CONFIG=self.config))

    def enviar_formulario_de_inicio_de_sesion(self, aplicacion, usuario, clave=CLAVE, origen='10.0.0.1'):
        cliente = aplicacion.test_client()
        with cliente.session_transaction() as sesion:
            sesion['csrf'] = 'token'
        respuesta = cliente.post('/login', data=dict(csrf_token='token', usuario=usuario, clave=clave),
                                 environ_base={'REMOTE_ADDR': origen})
        return cliente, respuesta

    def test_registrar_y_editar_categoria_desde_los_formularios(self):
        cliente, sesion_iniciada = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        self.assertEqual(sesion_iniciada.status_code, 302)
        categorias = '/recursos/categorias'
        listado = cliente.get(categorias)
        self.assertEqual(listado.status_code, 200)
        self.assertIn(f'action="{categorias}"', listado.get_data(as_text=True))

        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        alta = cliente.post(categorias, data=dict(csrf_token=csrf, nombre='Proyectores'))
        self.assertEqual((alta.status_code, alta.location), (302, categorias))
        fila = self.ejecutar_sql_de_prueba("SELECT id_categoria FROM categoria_recurso WHERE nombre='Proyectores'")[0]
        identificador = fila['id_categoria']
        version = self.servicios['recursos'].consultar_categoria(identificador)['version']
        cambio = cliente.post(categorias, data=dict(
            csrf_token=csrf, id_categoria=identificador, version=version, nombre='Proyectores y pantallas',
        ))
        self.assertEqual((cambio.status_code, cambio.location), (302, categorias))
        self.assertIn('Proyectores y pantallas', cliente.get(categorias).get_data(as_text=True))
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT nombre FROM categoria_recurso WHERE id_categoria=%s', (identificador,)),
                         [dict(nombre='Proyectores y pantallas')])

    # SEG-01

    def test_login_bloquea_intentos_por_cuenta(self):
        aplicacion = self.crear_aplicacion_de_prueba()
        for _ in range(5):
            _, respuesta = self.enviar_formulario_de_inicio_de_sesion(aplicacion, 'lucia', 'incorrecta')
            self.assertEqual(respuesta.status_code, 401)
        _, respuesta = self.enviar_formulario_de_inicio_de_sesion(aplicacion, 'lucia')
        self.assertEqual(respuesta.status_code, 429, 'la clave correcta también espera el bloqueo')
        self.assertIn('Demasiados intentos', respuesta.get_data(as_text=True))
        _, respuesta = self.enviar_formulario_de_inicio_de_sesion(aplicacion, 'diego')
        self.assertEqual(respuesta.status_code, 302, 'otra cuenta del mismo origen sigue entrando')

    def test_login_limita_intentos_de_cuenta_inexistente(self):
        aplicacion = self.crear_aplicacion_de_prueba()
        for _ in range(5):
            self.enviar_formulario_de_inicio_de_sesion(aplicacion, 'no-existe', 'x', origen='10.0.0.9')
        _, respuesta = self.enviar_formulario_de_inicio_de_sesion(aplicacion, 'no-existe', 'x', origen='10.0.0.9')
        self.assertEqual(respuesta.status_code, 429)

    # SEG-02

    def test_cerrar_sesion_invalida_la_cookie_copiada(self):
        aplicacion = self.crear_aplicacion_de_prueba()
        cliente, respuesta = self.enviar_formulario_de_inicio_de_sesion(aplicacion, 'lucia')
        self.assertEqual(respuesta.status_code, 302)
        cookie = cliente.get_cookie('recursos_rehecho').value
        self.assertEqual(cliente.get('/').status_code, 200)
        with cliente.session_transaction() as sesion:
            sesion['csrf'] = 'token'
        cookie = cliente.get_cookie('recursos_rehecho').value
        cliente.post('/logout', data=dict(csrf_token='token'))
        copia = aplicacion.test_client()
        copia.set_cookie('recursos_rehecho', cookie)
        respuesta = copia.get('/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('/login', respuesta.headers['Location'])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT COUNT(*) n FROM sesion_usuario WHERE fecha_cierre IS NULL')[0]['n'], 0)

    def test_sesion_vence_por_inactividad_o_duracion_maxima(self):
        acceso = self.servicios['acceso']
        token = acceso.registrar_sesion(3)
        self.assertTrue(acceso.validar_sesion(token, 3))
        self.assertFalse(acceso.validar_sesion(token, 4), 'el token pertenece a otra cuenta')
        self.ejecutar_sql_de_prueba('UPDATE sesion_usuario SET ultima_actividad=UTC_TIMESTAMP()-INTERVAL 31 MINUTE')
        self.assertFalse(acceso.validar_sesion(token, 3))
        self.assertIsNotNone(self.ejecutar_sql_de_prueba('SELECT fecha_cierre FROM sesion_usuario')[0]['fecha_cierre'])
        otra = acceso.registrar_sesion(3)
        self.ejecutar_sql_de_prueba('''UPDATE sesion_usuario SET fecha_inicio=UTC_TIMESTAMP()-INTERVAL 9 HOUR
            WHERE fecha_cierre IS NULL''')
        self.assertFalse(acceso.validar_sesion(otra, 3))

    def test_desactivar_cuenta_cierra_el_acceso_de_inmediato(self):
        aplicacion = self.crear_aplicacion_de_prueba()
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(aplicacion, 'lucia')
        self.assertEqual(cliente.get('/').status_code, 200)
        self.ejecutar_sql_de_prueba("UPDATE usuario_sistema SET estado_cuenta='INACTIVA' WHERE id_usuario=3")
        self.assertEqual(cliente.get('/').status_code, 302)

    def test_restablecer_acceso_auditado_con_codigo_de_un_solo_uso(self):
        app = self.crear_aplicacion_de_prueba()
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'lucia')
        admin, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'admin')
        encargado, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'encargado')
        version = self.servicios['cuentas'].consultar_cuenta('20000001')['version']
        with encargado.session_transaction() as sesion:
            formulario = dict(csrf_token=sesion['csrf'], motivo='Solicitud verificada', version=version)
        self.assertEqual(encargado.post('/cuentas/20000001/restablecer', data=formulario).status_code, 403)
        with admin.session_transaction() as sesion:
            formulario['csrf_token'] = sesion['csrf']
        self.assertEqual(admin.post('/cuentas/10000001/restablecer', data=formulario).status_code, 403)
        respuesta = admin.post('/cuentas/20000001/restablecer', data=formulario)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(admin.post('/cuentas/20000001/restablecer', data=formulario).status_code, 409)
        self.assertIn('no-store', respuesta.headers['Cache-Control'])
        codigo = re.search(r'<code>([A-Za-z0-9_-]{43})</code>', respuesta.get_data(as_text=True))[1]
        self.assertEqual(cliente.get('/').location, '/login')
        self.assertEqual(self.enviar_formulario_de_inicio_de_sesion(app, 'lucia', codigo)[1].status_code, 401)
        self.assertEqual(self.enviar_formulario_de_inicio_de_sesion(app, 'lucia')[1].status_code, 401)
        cliente.get('/cuentas/activar')
        with cliente.session_transaction() as datos:
            csrf = datos['csrf']
        clave = 'OtraClaveSegura2026!'
        datos_publicos = dict(csrf_token=csrf, usuario='lucia', codigo=codigo, clave_nueva=clave, confirmacion=clave)
        self.assertEqual(cliente.post('/cuentas/activar', data=datos_publicos).location, '/login')
        cliente.get('/cuentas/activar')
        with cliente.session_transaction() as datos:
            datos_publicos['csrf_token'] = datos['csrf']
        self.assertEqual(cliente.post('/cuentas/activar', data=datos_publicos).status_code, 400)
        self.assertEqual(self.enviar_formulario_de_inicio_de_sesion(app, 'lucia', clave)[1].location, '/')
        filas = self.ejecutar_sql_de_prueba("SELECT observacion,dni_responsable FROM historial_estado WHERE entidad='CUENTA' AND estado_nuevo='RESTABLECIDA'")
        self.assertEqual(filas, [dict(observacion='Solicitud verificada', dni_responsable='10000001')])

    def test_cambios_simultaneos_conservan_un_administrador_activo(self):
        self.ejecutar_sql_de_prueba("UPDATE usuario_sistema SET rol='ADMINISTRADOR',debe_cambiar_clave=FALSE WHERE id_usuario=2")
        cuentas = self.servicios['cuentas']
        barrera = Barrier(2)

        def desactivar_cuenta_en_simultaneo(par):
            documento, actor = par
            datos = dict(version=cuentas.consultar_cuenta(documento)['version'], estado_cuenta='INACTIVA')
            barrera.wait(timeout=10)
            return capturar_resultado_o_excepcion(cuentas.editar_cuenta, documento, datos, actor)

        with ThreadPoolExecutor(max_workers=2) as hilos:
            resultados = list(hilos.map(desactivar_cuenta_en_simultaneo, [('10000001', 2), ('10000002', 1)]))
        self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1)
        self.assertIsInstance(next(error for estado, error in resultados if estado == 'error'), PermissionError)
        self.assertEqual(self.ejecutar_sql_de_prueba("SELECT COUNT(*) n FROM usuario_sistema WHERE rol='ADMINISTRADOR' AND estado_cuenta='ACTIVA'")[0]['n'], 1)

    def test_alta_de_cuentas_elige_correo_cui_o_nombre_manual(self):
        for documento, correo in [('30000001', 'lucia@unsa.edu.pe'),
                                   ('30000002', 'estudiante@example.org'), ('30000003', 'invitada@example.org')]:
            self.ejecutar_sql_de_prueba("INSERT INTO persona(dni,nombres,apellidos,correo) VALUES(%s,'Persona','Prueba',%s)",
                          (documento, correo))
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES('30000002','20267777')")
        cuentas = self.servicios['cuentas']
        self.assertEqual(cuentas.proponer_nombre_usuario('30000001')['nombre_usuario'], 'lucia2')
        self.assertEqual(cuentas.proponer_nombre_usuario('30000002')['nombre_usuario'], '20267777')
        self.assertTrue(cuentas.proponer_nombre_usuario('30000003')['requiere_nombre'])
        with self.assertRaises(Conflicto):
            cuentas.registrar_cuenta('30000003', 'lucia', 1)
        alta = cuentas.registrar_cuenta('30000003', 'invitada', 1)
        self.ejecutar_sql_de_prueba("""UPDATE usuario_sistema
            SET contrasena_hash=CONCAT('activacion$1$',SUBSTRING_INDEX(contrasena_hash,'$',-1))
            WHERE id_usuario=%s""", (alta.id_usuario,))
        with self.assertRaisesRegex(ValueError, 'venció'):
            cuentas.activar_cuenta('invitada', alta.codigo_activacion, CLAVE, CLAVE)

    def test_cambiar_rol_dos_veces_no_reabre_sesion_anterior(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'lucia')
        cuentas = self.servicios['cuentas']
        for rol in ('ENCARGADO_PRESTAMOS', 'USUARIO'):
            version = cuentas.consultar_cuenta('20000001')['version']
            cuentas.editar_cuenta('20000001', dict(version=version, rol=rol), 1)
        self.assertEqual(cliente.get('/').location, '/login')

    def test_perder_habilitacion_conserva_prestamo_y_permite_devolver(self):
        prestamo = self.registrar_prestamo_de_prueba()
        personas = self.servicios['personas']
        persona, version = personas.consultar_persona('20000001')
        personas.editar_persona(persona.dni, dict(persona.a_diccionario(), version=version, estado_matricula='NO_VIGENTE'), 2)
        with self.assertRaisesRegex(ValueError, 'matrícula'):
            self.registrar_prestamo_de_prueba([2])
        personas.desactivar_persona(persona.dni, 2)
        with self.assertRaisesRegex(ValueError, 'activa'):
            self.registrar_prestamo_de_prueba([2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        self.assertIsNone(detalle['fecha_devolucion'])
        identificador = detalle['id_detalle']
        self.servicios['prestamos'].registrar_devolucion(prestamo, dict(detalles=[str(identificador)], **{
            f'condicion_{identificador}': 'BUENO',
        }), 2)
        self.assertIsNotNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])

    # SEG-03

    def crear_cliente_con_cuenta_de_mysql(self, aplicacion, identificador):
        cuenta = aplicacion.extensions['servicios']['acceso'].consultar_cuenta_activa(identificador)
        return crear_cliente_con_sesion_simulada(self, aplicacion, cuenta)

    def test_rutas_rechazan_peticion_sin_permiso_o_sin_token(self):
        prestamo_lucia = self.registrar_prestamo_de_prueba()
        aplicacion = self.crear_aplicacion_de_prueba()
        diego = self.crear_cliente_con_cuenta_de_mysql(aplicacion, 4)
        self.assertEqual(diego.get(f'/prestamos/{prestamo_lucia}').status_code, 403)
        self.assertEqual(diego.get('/ampliaciones/solicitudes').status_code, 403)
        datos = dict(estado='MANTENIMIENTO', estado_esperado='DISPONIBLE', entregado_a='Taller', motivo='Revisión')
        respuesta = diego.post('/bienes/2/estado', data=dict(datos, csrf_token='token'))
        self.assertEqual(respuesta.status_code, 403)
        respuesta = diego.post(f'/prestamos/{prestamo_lucia}/detalles/'
                               f"{self.consultar_detalle_por_prestamo_y_bien(prestamo_lucia, 1)['id_detalle']}/solicitar-ampliacion",
                               data=dict(csrf_token='token', cantidad='1', unidad='DIAS', motivo='Ajeno'))
        self.assertEqual(respuesta.status_code, 403)
        encargado = self.crear_cliente_con_cuenta_de_mysql(aplicacion, 2)
        self.assertEqual(encargado.post('/bienes/2/estado', data=dict(datos, csrf_token='token')).status_code, 403)
        self.assertEqual(encargado.post('/bienes/2/estado', data=datos).status_code, 400)
        self.assertEqual(self.servicios['bienes'].consultar_historial_bien_material(2), [])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT COUNT(*) n FROM solicitud_ampliacion')[0]['n'], 0)

    # AUT-01 y AUT-02

    def test_registros_simultaneos_de_bienes_generan_identificadores_unicos(self):
        bienes = self.servicios['bienes']
        with ThreadPoolExecutor(max_workers=8) as hilos:
            resultados = list(hilos.map(lambda n: capturar_resultado_o_excepcion(
                bienes.registrar_bien_material,
                dict(id_recurso='1', codigo_inventario=f'NUEVO-{n}', numero_serie='FAB-123'), 1,
            ), range(12)))
        self.assertTrue(all(estado == 'ok' for estado, _ in resultados), resultados)
        filas = self.ejecutar_sql_de_prueba("SELECT * FROM bien_material WHERE codigo_inventario LIKE 'NUEVO-%'")
        identificadores = [f['identificador_sistema'] for f in filas]
        self.assertEqual(len(set(identificadores)), 12)
        for fila in filas:
            self.assertRegex(fila['identificador_sistema'], r'^SR-\d{4}-[2-9A-HJ-NP-Z]{6}$')
            self.assertEqual(fila['numero_serie'], 'FAB-123', 'la serie del fabricante se conserva')
            self.assertIsNotNone(fila['fecha_registro'])

    def test_editar_bien_conserva_identificador_y_rechaza_fecha_futura(self):
        bienes = self.servicios['bienes']
        nuevo = bienes.registrar_bien_material(dict(id_recurso='1', codigo_inventario='EDITAR-1'), 1)
        antes = bienes.consultar_bien_material(nuevo)
        bienes.editar_bien_material(nuevo, dict(
            version=antes['version'], ubicacion='Lab 2', estado='PERDIDO', identificador_sistema='ALTERADO',
        ), 1)
        despues = bienes.consultar_bien_material(nuevo)
        self.assertEqual(despues['estado'], 'DISPONIBLE')
        self.assertEqual(despues['identificador_sistema'], antes['identificador_sistema'])
        self.assertEqual(despues['fecha_registro'], antes['fecha_registro'])
        futura = (datetime.now(LIMA) + timedelta(days=3)).date().isoformat()
        with self.assertRaisesRegex(ValueError, 'futura'):
            bienes.registrar_bien_material(dict(id_recurso='1', codigo_inventario='FUT-1',
                                                fecha_adquisicion=futura), 1)

    # MAN-01

    def test_migracion_conserva_apertura_y_completa_recepcion_sin_duplicarlas(self):
        self.ejecutar_sql_de_prueba('''CREATE TABLE mantenimiento_bien (
            id_mantenimiento INT PRIMARY KEY, id_bien INT, tipo VARCHAR(20), motivo VARCHAR(255),
            estado_previo VARCHAR(30), fecha_inicio DATETIME, fecha_fin_estimada DATE, dni_apertura VARCHAR(8),
            fecha_fin_real DATETIME, dni_cierre VARCHAR(8), resultado VARCHAR(30), observacion_cierre VARCHAR(255))''')
        self.ejecutar_sql_de_prueba("""INSERT INTO mantenimiento_bien VALUES
            (7,1,'CORRECTIVO','Teclado','DANADO','2026-11-20 12:00:00','2026-11-21','10000001',
             '2026-11-21 13:00:00','10000002','DISPONIBLE','Reparado')""")
        self.ejecutar_sql_de_prueba("""INSERT INTO historial_estado
            (entidad,id_entidad,estado_anterior,estado_nuevo,fecha,dni_responsable,observacion)
            VALUES ('BIEN_MATERIAL',1,'DANADO','MANTENIMIENTO','2026-11-20 12:00:01','10000001',
                    'Mantenimiento #7 abierto: Teclado')""")
        self.assertEqual(migrar_mantenimiento(self.conexion), (2, 1))
        self.assertEqual(migrar_mantenimiento(self.conexion), (2, 0))
        recepcion, envio = self.servicios['bienes'].consultar_historial_bien_material(1)
        self.assertEqual(envio['fecha'], datetime(2026, 11, 20, 12))
        self.assertEqual(json.loads(envio['datos'])['fecha_fin_estimada'], '2026-11-21')
        self.assertEqual(recepcion['dni_responsable'], '10000002')
        self.assertEqual(recepcion['observacion'], 'Reparado')

    def test_mantenimiento_bloquea_prestamo_hasta_su_cierre(self):
        bienes = self.servicios['bienes']
        envio = dict(estado='MANTENIMIENTO', estado_esperado='DISPONIBLE', motivo='Teclado', entregado_a='Taller')
        bienes.cambiar_estado_bien_material(1, envio, 1)
        self.assertEqual(bienes.consultar_bien_material(1)['estado'], 'MANTENIMIENTO')
        with self.assertRaises(ValueError):
            self.registrar_prestamo_de_prueba([1])
        with self.assertRaises(Conflicto):
            bienes.cambiar_estado_bien_material(1, envio, 1)
        bienes.cambiar_estado_bien_material(1, dict(
            estado='DISPONIBLE', estado_esperado='MANTENIMIENTO', motivo='Teclado cambiado',
        ), 1)
        self.assertEqual(bienes.consultar_bien_material(1)['estado'], 'DISPONIBLE')
        recepcion, apertura = bienes.consultar_historial_bien_material(1)
        self.assertEqual(recepcion['estado_nuevo'], 'DISPONIBLE')
        self.assertEqual(recepcion['observacion'], 'Teclado cambiado')
        self.assertEqual(apertura['entregado_a'], 'Taller')
        reporte = self.servicios['reportes'].consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario='LAP-1'))
        self.assertTrue(any(fila['observacion'] == 'Teclado · Entregado a: Taller' for fila in reporte['filas']))
        self.registrar_prestamo_de_prueba([1])

    def test_envios_y_recepciones_simultaneos_dejan_un_evento_por_transicion(self):
        bienes = self.servicios['bienes']
        for anterior, nuevo in (('DISPONIBLE', 'MANTENIMIENTO'), ('MANTENIMIENTO', 'DANADO')):
            datos = dict(estado=nuevo, estado_esperado=anterior, motivo='Revisión', entregado_a='Taller')
            with ThreadPoolExecutor(max_workers=4) as hilos:
                resultados = list(hilos.map(lambda n: capturar_resultado_o_excepcion(
                    bienes.cambiar_estado_bien_material, 2, datos, 1,
                ), range(4)))
            self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1)
            self.assertTrue(all(estado == 'ok' or isinstance(error, Conflicto) for estado, error in resultados))
        self.assertEqual(len(bienes.consultar_historial_bien_material(2)), 2)

    def test_no_abre_mantenimiento_con_prestamo_pendiente(self):
        self.registrar_prestamo_de_prueba([3])
        with self.assertRaises(Conflicto):
            self.servicios['bienes'].cambiar_estado_bien_material(3, dict(
                estado='MANTENIMIENTO', estado_esperado='PRESTADO', motivo='Revisión', entregado_a='Taller',
            ), 1)
        with self.assertRaises(ValueError):
            self.servicios['bienes'].cambiar_estado_bien_material(1, dict(
                estado='MANTENIMIENTO', estado_esperado='DISPONIBLE', motivo='Por atajo'), 1)

    # AMP-01

    def test_solicitud_de_ampliacion_se_aprueba_una_sola_vez(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([1])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        limite = detalle['fecha_limite_devolucion']
        with self.assertRaises(PermissionError):
            ampliaciones.solicitar_ampliacion(prestamo, detalle['id_detalle'],
                                              dict(cantidad='1', unidad='DIAS', motivo='Ajena'), 4)
        primera = ampliaciones.solicitar_ampliacion(prestamo, detalle['id_detalle'],
                                                    dict(cantidad='1', unidad='DIAS', motivo='Proyecto'), 3)
        with self.assertRaises(Conflicto):
            ampliaciones.solicitar_ampliacion(prestamo, detalle['id_detalle'],
                                              dict(cantidad='1', unidad='DIAS', motivo='Duplicada'), 3)
        ampliaciones.rechazar_solicitud_ampliacion(primera, dict(observacion='Hay reserva'), 2)
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_limite_devolucion'], limite)
        segunda = ampliaciones.solicitar_ampliacion(prestamo, detalle['id_detalle'],
                                                    dict(cantidad='1', unidad='DIAS', motivo='Sustentación'), 3)
        with ThreadPoolExecutor(max_workers=2) as hilos:
            resultados = list(hilos.map(lambda _: capturar_resultado_o_excepcion(
                ampliaciones.aprobar_solicitud_ampliacion, segunda, {}, 2), range(2)))
        self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1)
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_limite_devolucion'], limite + timedelta(days=1))
        fila = self.ejecutar_sql_de_prueba('SELECT * FROM solicitud_ampliacion WHERE id_solicitud=%s', (segunda,))[0]
        self.assertEqual((fila['estado'], fila['dni_resolucion']), ('APROBADA', '10000002'))
        self.assertEqual(fila['fecha_limite_anterior'], limite)

    def test_no_aprueba_ampliacion_de_bien_ya_devuelto(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)
        solicitud = ampliaciones.solicitar_ampliacion(prestamo, detalle['id_detalle'],
                                                      dict(cantidad='1', unidad='DIAS', motivo='Tesis'), 3)
        self.servicios['prestamos'].registrar_devolucion(prestamo, dict(
            detalles=[str(detalle['id_detalle'])], **{f"condicion_{detalle['id_detalle']}": 'BUENO'}), 2)
        with self.assertRaisesRegex(Conflicto, 'resuelta'):
            ampliaciones.aprobar_solicitud_ampliacion(solicitud, {}, 2)
        fila = self.ejecutar_sql_de_prueba('SELECT estado,observacion_resolucion FROM solicitud_ampliacion')[0]
        self.assertEqual(fila['estado'], 'RECHAZADA')
        self.assertIn('devuelto', fila['observacion_resolucion'])

    def test_vencimiento_del_prestamo_y_rechazo_de_solicitud_son_idempotentes(self):
        prestamos = self.servicios['prestamos']
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)
        solicitud = ampliaciones.solicitar_ampliacion(
            prestamo, detalle['id_detalle'], dict(cantidad='1', unidad='DIAS', motivo='Tesis'), 3,
        )
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=UTC_TIMESTAMP()-INTERVAL 1 SECOND')
        fila = prestamos.repositorio.consultar_prestamo(prestamo)
        ahora = prestamos.repositorio.consultar_fecha_actual()
        self.assertEqual(Prestamo.desde_diccionario(fila).calcular_estado(ahora), fila['estado_actual'])
        self.assertEqual(fila['estado_actual'], 'VENCIDO')
        for _ in range(2):
            prestamos.procesar_prestamos_vencidos()
        self.assertEqual(ampliaciones.rechazar_solicitudes_improcedentes(), 1)
        self.assertEqual(ampliaciones.rechazar_solicitudes_improcedentes(), 0)
        fila = self.ejecutar_sql_de_prueba(
            'SELECT estado,dni_resolucion,observacion_resolucion FROM solicitud_ampliacion WHERE id_solicitud=%s',
            (solicitud,),
        )[0]
        self.assertEqual((fila['estado'], fila['dni_resolucion']), ('RECHAZADA', None))
        self.assertIn('vencimiento', fila['observacion_resolucion'])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM prestamo')[0]['estado'], 'VENCIDO')
        self.assertEqual(self.ejecutar_sql_de_prueba(
            """SELECT estado_nuevo FROM historial_estado WHERE entidad='PRESTAMO'
            AND estado_nuevo IN ('VENCIDO','SOLICITUD_RECHAZADA') ORDER BY id_historial_estado"""
        ), [dict(estado_nuevo='VENCIDO'), dict(estado_nuevo='SOLICITUD_RECHAZADA')])

    def test_consulta_de_solicitudes_rechaza_vencidas_sin_procesador(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)
        ampliaciones.solicitar_ampliacion(
            prestamo, detalle['id_detalle'], dict(cantidad='1', unidad='DIAS', motivo='Tesis'), 3,
        )
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=UTC_TIMESTAMP()')
        resultado = ampliaciones.consultar_solicitudes_de_ampliacion_del_prestamo(prestamo)
        self.assertEqual(len(resultado), 1)
        self.assertEqual((resultado[0]['estado'], resultado[0]['dni_resolucion']), ('RECHAZADA', None))

    def test_inicio_cuenta_mas_solicitudes_pendientes_que_el_listado(self):
        prestamo = self.registrar_prestamo_de_prueba()
        with self.conexion.abrir_sesion(guardar_cambios=True) as cur:
            cur.executemany(
                "INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,estado) VALUES (%s,1,%s,'PRESTADO')",
                [(bien, f'LAP-{bien}') for bien in range(10, 248)],
            )
            cur.execute('''INSERT INTO detalle_prestamo (id_prestamo,id_bien,id_politica,fecha_limite_devolucion)
                SELECT %s,id_bien,1,UTC_TIMESTAMP()+INTERVAL 1 DAY FROM bien_material WHERE id_bien>=10''', (prestamo,))
            cur.execute('''INSERT INTO solicitud_ampliacion (id_prestamo,id_detalle,dni_solicitante,cantidad,
                unidad,motivo,fecha_solicitud,fecha_limite_anterior)
                SELECT id_prestamo,id_detalle,'20000001',1,'HORAS','Tesis',UTC_TIMESTAMP(),fecha_limite_devolucion
                FROM detalle_prestamo WHERE id_prestamo=%s AND id_bien>=10''', (prestamo,))
            cur.execute('UPDATE detalle_prestamo SET fecha_limite_devolucion=UTC_TIMESTAMP() WHERE id_bien=10')

        aplicacion = self.crear_aplicacion_de_prueba()
        for usuario in ('admin', 'encargado', 'lucia'):
            with self.subTest(usuario=usuario):
                cliente, _ = self.enviar_formulario_de_inicio_de_sesion(aplicacion, usuario)
                respuesta = cliente.get('/')
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual('237 solicitudes de ampliación' in respuesta.get_data(as_text=True), usuario != 'lucia')
        self.assertEqual(len(self.servicios['ampliaciones'].consultar_solicitudes_ampliacion()), 200)
        self.assertEqual(self.ejecutar_sql_de_prueba("SELECT COUNT(*) total FROM solicitud_ampliacion WHERE estado='RECHAZADA'"),
                         [dict(total=1)])

    def test_procesador_respeta_el_bloqueo_de_otra_conexion(self):
        procesador = Mock(spec=ServicioAplicacionProcesador)
        detener = Mock()
        detener.is_set.side_effect = [False, True]
        with self.conexion.abrir_sesion() as cur:
            cur.execute("SELECT GET_LOCK(SHA2(CONCAT(DATABASE(), ':vencimientos'), 256), 0) AS obtenido")
            self.assertEqual(cur.fetchone()['obtenido'], 1)
            procesar_vencimientos(self.servicios, procesador, self.conexion, detener, intervalo=0)
            procesador.procesar_revision_de_vencimientos.assert_not_called()
        detener.is_set.side_effect = [False, True]
        procesar_vencimientos(self.servicios, procesador, self.conexion, detener, intervalo=0)
        procesador.procesar_revision_de_vencimientos.assert_called_once()

    def test_ampliacion_directa_rechaza_solicitud_pendiente_del_mismo_detalle(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)
        solicitud = ampliaciones.solicitar_ampliacion(
            prestamo, detalle['id_detalle'], dict(cantidad='1', unidad='DIAS', motivo='Tesis'), 3,
        )
        ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], dict(
            cantidad='1', unidad='DIAS', fecha_actual=detalle['fecha_limite_devolucion'].isoformat(),
        ), 2)
        fila = self.ejecutar_sql_de_prueba(
            'SELECT estado,observacion_resolucion,dni_resolucion FROM solicitud_ampliacion WHERE id_solicitud=%s',
            (solicitud,),
        )[0]
        self.assertEqual((fila['estado'], fila['dni_resolucion']), ('RECHAZADA', '10000002'))
        self.assertIn('ampliación directa', fila['observacion_resolucion'])

    def test_estados_sql_y_dominio_coinciden_en_el_instante_limite(self):
        identificador = self.registrar_prestamo_de_prueba([1, 2])
        limite = datetime(2026, 11, 25, 15)
        solicitud = SolicitudAmpliacion(cantidad=1, unidad='DIAS', motivo='Práctica')
        politica = PoliticaPrestamo(tipo_persona='ESTUDIANTE', id_categoria=1, plazo_maximo=3, unidad_plazo='DIAS')
        with self.conexion.abrir_sesion(guardar_cambios=True) as cur:
            repo = RepositorioPrestamoSQL(self.conexion, cur)
            cur.execute("SET time_zone='+00:00'")
            cur.execute("SET timestamp=UNIX_TIMESTAMP('2026-11-25 15:00:00')")
            ahora = repo.consultar_fecha_actual()
            cur.execute('UPDATE detalle_prestamo SET fecha_limite_devolucion=%s', (limite,))
            prestamo = Prestamo.desde_diccionario(repo.consultar_prestamo(identificador))
            self.assertEqual(repo.consultar_prestamo(identificador)['estado_actual'], 'ACTIVO')
            self.assertEqual(prestamo.calcular_estado(ahora), 'ACTIVO')
            with self.assertRaisesRegex(Conflicto, 'no vencidos'):
                prestamo.detalles[0].calcular_nuevo_plazo_de_devolucion(1, 'DIAS', limite, ahora, politica, None)
            self.assertIn('vencimiento', solicitud.causa_de_rechazo(prestamo.detalles[0], ahora))
            cambios = (
                ("UPDATE detalle_prestamo SET fecha_devolucion=UTC_TIMESTAMP(),condicion_devolucion='BUENO' WHERE id_bien=1",
                 'PARCIALMENTE_DEVUELTO'),
                ('UPDATE detalle_prestamo SET fecha_limite_devolucion=UTC_TIMESTAMP()-INTERVAL 1 SECOND WHERE id_bien=2',
                 'VENCIDO'),
                ("UPDATE detalle_prestamo SET fecha_devolucion=UTC_TIMESTAMP(),condicion_devolucion='BUENO' WHERE id_bien=2",
                 'DEVUELTO'),
                ('''UPDATE detalle_prestamo SET fecha_devolucion=NULL,condicion_devolucion=NULL,
                    fecha_regularizacion=UTC_TIMESTAMP() WHERE id_bien=2''',
                 'REGULARIZADO'),
            )
            for sql, estado in cambios:
                cur.execute(sql)
                fila = repo.consultar_prestamo(identificador)
                self.assertEqual(fila['estado_actual'], estado)
                self.assertEqual(Prestamo.desde_diccionario(fila).calcular_estado(ahora), estado)

    def test_reserva_y_entrega_simultaneas_comparten_el_mismo_cupo(self):
        self.ejecutar_sql_de_prueba("UPDATE limite_articulos_prestamo SET maximo_articulos=1 WHERE tipo_persona='ESTUDIANTE'")
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        barrera = Barrier(2, timeout=5)

        def reservar():
            barrera.wait()
            return capturar_resultado_o_excepcion(self.servicios['reservas'].registrar_reserva, dict(
                id_recurso=1, fecha_requerida=f'{manana}T10:00', acepta_condiciones='1',
            ), 3)

        def entregar():
            barrera.wait()
            return capturar_resultado_o_excepcion(self.registrar_prestamo_de_prueba, [1])

        with ThreadPoolExecutor(max_workers=2) as hilos:
            tareas = [hilos.submit(reservar), hilos.submit(entregar)]
            resultados = [tarea.result() for tarea in tareas]
        self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1, resultados)
        self.assertIsInstance(next(valor for estado, valor in resultados if estado == 'error'), Conflicto)
        cupo = self.servicios['prestamos'].consultar_condiciones_prestamo('20000001')
        self.assertEqual(cupo['pendientes'] + cupo['reservas'], 1)

    def test_migracion_de_reserva_y_participantes_conserva_asignaciones_e_historial(self):
        prestamo = self.registrar_prestamo_de_prueba([1], participantes=['20000002'])
        with self.conexion.abrir_sesion(guardar_cambios=True) as cur:
            cur.execute('DROP TABLE detalle_reserva')
            cur.execute("""ALTER TABLE reserva ADD COLUMN id_reserva_principal INT NULL,
                ADD COLUMN id_recurso INT NOT NULL, ADD COLUMN id_bien INT NULL,
                ADD COLUMN tipo_gestion ENUM('PRESTAMO','RESERVA') NOT NULL DEFAULT 'RESERVA',
                ADD FOREIGN KEY (id_reserva_principal) REFERENCES reserva(id_reserva)""")
            cur.execute("""ALTER TABLE participante_prestamo ADD COLUMN rol_participacion VARCHAR(60),
                ADD COLUMN responsable BOOLEAN NOT NULL DEFAULT FALSE""")
            cur.execute("""INSERT INTO participante_prestamo(id_prestamo,dni_persona,responsable)
                VALUES (%s,'20000001',TRUE)""", (prestamo,))
            cur.execute("""INSERT INTO reserva
                (id_reserva,dni_persona,id_recurso,id_bien,fecha_solicitud,fecha_requerida,estado,participantes,id_prestamo_ref)
                VALUES (3,'20000001',1,1,'2026-11-20','2026-11-21','ATENDIDA',JSON_ARRAY('20000002'),%s)""",
                (prestamo,))
            cur.execute("""INSERT INTO reserva
                (id_reserva,dni_persona,id_recurso,id_bien,fecha_solicitud,fecha_requerida,estado,id_reserva_principal)
                VALUES (7,'20000001',1,2,'2026-11-20','2026-11-21','ATENDIDA',3)""")
            cur.execute("""INSERT INTO historial_estado(entidad,id_entidad,estado_nuevo,fecha,datos)
                VALUES ('RESERVA',7,'ATENDIDA','2026-11-21',JSON_OBJECT('nota','entrega'))""")
        self.assertTrue(migrar_prestamos(self.conexion))
        self.assertFalse(migrar_prestamos(self.conexion))
        detalle = self.servicios['reservas'].consultar_reserva(3, '20000002')
        self.assertEqual((detalle['estado'], detalle['participantes'], detalle['id_prestamo_ref']),
                         ('ATENDIDA', ['20000002'], prestamo))
        self.assertEqual([(r['id_detalle_reserva'], r['id_bien']) for r in detalle['bienes']], [(3, 1), (7, 2)])
        self.assertEqual(len(detalle['historial']), 1)
        self.assertEqual(json.loads(detalle['historial'][0]['datos']), dict(nota='entrega', id_reserva_anterior=7))
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni_persona FROM participante_prestamo'),
                         [dict(dni_persona='20000002')])
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        nueva = self.servicios['reservas'].registrar_reserva(dict(
            id_recurso=1, fecha_requerida=f'{manana}T10:00', acepta_condiciones='1',
        ), 3)
        self.assertGreater(nueva, 7)

    def test_historial_de_ampliaciones_muestra_solo_el_bien_afectado(self):
        ampliaciones = self.servicios['ampliaciones']
        reportes = self.servicios['reportes']
        prestamo = self.registrar_prestamo_de_prueba([1, 2, 3])
        directa, solicitada = (self.consultar_detalle_por_prestamo_y_bien(prestamo, bien) for bien in (1, 2))
        datos = dict(cantidad='1', unidad='DIAS', motivo='Proyecto')
        limite_directo = directa['fecha_limite_devolucion']
        nueva_fecha = ampliaciones.ampliar_prestamo(
            prestamo, directa['id_detalle'], dict(datos, fecha_actual=limite_directo.isoformat()), 2,
        )
        solicitud = ampliaciones.solicitar_ampliacion(prestamo, solicitada['id_detalle'], datos, 3)
        nueva_solicitada = ampliaciones.aprobar_solicitud_ampliacion(solicitud, {}, 2)

        movimientos = self.ejecutar_sql_de_prueba('''SELECT id_historial_estado,datos FROM historial_estado
            WHERE entidad='PRESTAMO' AND id_entidad=%s AND datos->>'$.evento'='AMPLIACION_PLAZO'
            ORDER BY id_historial_estado''', (prestamo,))
        self.assertEqual([json.loads(h['datos']) for h in movimientos], [
            dict(evento='AMPLIACION_PLAZO', id_detalle=directa['id_detalle'],
                 fecha_limite_anterior=limite_directo.isoformat(), fecha_limite_nueva=nueva_fecha.isoformat()),
            dict(evento='AMPLIACION_PLAZO', id_detalle=solicitada['id_detalle'], id_solicitud=solicitud,
                 fecha_limite_anterior=solicitada['fecha_limite_devolucion'].isoformat(),
                 fecha_limite_nueva=nueva_solicitada.isoformat()),
        ])

        def ampliaciones_del_bien(codigo):
            historial = reportes.consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario=codigo))
            return [(fila['codigo_inventario'], fila['referencia']) for fila in historial['filas']
                    if fila['evento'] == 'Ampliación de plazo']

        for formato in ('actual', 'historico'):
            with self.subTest(formato=formato):
                for codigo, detalle in (('LAP-1', directa), ('LAP-2', solicitada)):
                    self.assertEqual(ampliaciones_del_bien(codigo), [
                        (codigo, f'Préstamo #{prestamo} / detalle #{detalle["id_detalle"]}'),
                    ])
                self.assertEqual(ampliaciones_del_bien('LAP-3'), [])
            if formato == 'actual':
                self.ejecutar_sql_de_prueba('UPDATE historial_estado SET datos=NULL WHERE id_historial_estado IN (%s,%s)',
                             tuple(h['id_historial_estado'] for h in movimientos))

    def test_rechaza_solicitud_de_ampliacion_que_supera_la_politica(self):
        prestamo = self.registrar_prestamo_de_prueba([1])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        with self.assertRaises(ValueError):
            self.servicios['ampliaciones'].solicitar_ampliacion(
                prestamo, detalle['id_detalle'], dict(cantidad='10', unidad='DIAS', motivo='Mucho'), 3)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT COUNT(*) n FROM solicitud_ampliacion')[0]['n'], 0)

    def test_historial_de_rechazos_de_ampliacion_identifica_el_bien_correcto(self):
        ampliaciones = self.servicios['ampliaciones']
        reportes = self.servicios['reportes']
        prestamo = self.registrar_prestamo_de_prueba([1, 2, 3])
        detalles = [self.consultar_detalle_por_prestamo_y_bien(prestamo, bien)['id_detalle'] for bien in (1, 2)]
        datos = dict(cantidad='1', unidad='DIAS', motivo='Proyecto')
        manual = ampliaciones.solicitar_ampliacion(prestamo, detalles[1], datos, 3)
        ampliaciones.rechazar_solicitud_ampliacion(manual, dict(observacion='La sesión ya terminó.'), 2)
        self.ejecutar_sql_de_prueba("""UPDATE historial_estado SET datos=NULL
            WHERE entidad='PRESTAMO' AND id_entidad=%s AND estado_nuevo='SOLICITUD_RECHAZADA'""", (prestamo,))
        ampliaciones.solicitar_ampliacion(prestamo, detalles[0], datos, 3)
        self.servicios['prestamos'].registrar_devolucion(
            prestamo, dict(detalles=[str(detalles[0])], **{f'condicion_{detalles[0]}': 'BUENO'}), 2,
        )

        for codigo, esperado in zip(('LAP-1', 'LAP-2', 'LAP-3'), (*detalles, None)):
            historial = reportes.consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario=codigo))
            rechazos = [r for r in historial['filas'] if r['evento'] == 'Solicitud de ampliación rechazada']
            referencias = [(r['codigo_inventario'], r['referencia']) for r in rechazos]
            self.assertEqual(referencias, [] if esperado is None else [
                (codigo, f'Préstamo #{prestamo} / detalle #{esperado}'),
            ])

    # PRU-01 y PRU-03

    def test_entrega_directa_guarda_una_observacion_por_bien_y_rechaza_un_bien_danado(self):
        prestamos = self.servicios['prestamos']
        datos = dict(
            bienes=['1', '2'], dni_persona='20000001', acepta_condiciones='1',
            observacion_entrega_1='Marca superficial junto a la tapa',
            observacion_entrega_2='Etiqueta anterior en la base',
        )
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='DANADO' WHERE id_bien=2")
        with self.assertRaises(Conflicto):
            prestamos.registrar_prestamo(datos, 2)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_prestamo FROM prestamo'), [])
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='DISPONIBLE' WHERE id_bien=2")
        prestamo = prestamos.registrar_prestamo(datos, 2)
        detalles = prestamos.repositorio.consultar_prestamo(prestamo)['detalles']
        self.assertEqual({d['id_bien']: d['observaciones_entrega'] for d in detalles}, {
            1: 'Marca superficial junto a la tapa', 2: 'Etiqueta anterior en la base',
        })

    def test_devolucion_parcial_rechaza_repetir_el_mismo_bien(self):
        prestamos = self.servicios['prestamos']
        prestamo = self.registrar_prestamo_de_prueba([1, 2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_detalle']
        datos = dict(detalles=[str(detalle)], **{f'condicion_{detalle}': 'BUENO'})
        prestamos.registrar_devolucion(prestamo, datos, 2)
        estado = self.ejecutar_sql_de_prueba('SELECT estado FROM prestamo WHERE id_prestamo=%s', (prestamo,))[0]['estado']
        self.assertEqual(estado, 'PARCIALMENTE_DEVUELTO')
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)['fecha_devolucion'])
        primera = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion']
        with self.assertRaises(ValueError):
            prestamos.registrar_devolucion(prestamo, datos, 2)
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'], primera)
        bienes = {f['id_bien']: f['estado'] for f in self.ejecutar_sql_de_prueba('SELECT id_bien,estado FROM bien_material')}
        self.assertEqual((bienes[1], bienes[2]), ('DISPONIBLE', 'PRESTADO'))

    def test_dos_prestamos_simultaneos_del_mismo_bien(self):
        with ThreadPoolExecutor(max_workers=2) as hilos:
            resultados = list(hilos.map(lambda persona: capturar_resultado_o_excepcion(self.registrar_prestamo_de_prueba, [3], persona),
                                        ('20000001', '20000002')))
        self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1, resultados)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT COUNT(*) n FROM detalle_prestamo WHERE id_bien=3')[0]['n'], 1)

    def _preparar_prueba_cupo_grupal(self):
        self.ejecutar_sql_de_prueba(
            "INSERT INTO persona(dni,nombres,apellidos,correo) VALUES('20000003','Rosa','Prueba','rosa@example.org')"
        )
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES('20000003','20000003')")
        self.ejecutar_sql_de_prueba("INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario) VALUES(4,1,'LAP-4')")

    def test_integrante_acumula_cupo_entre_grupos_y_libera_al_devolver(self):
        self._preparar_prueba_cupo_grupal()
        prestamos = self.servicios['prestamos']
        integrante = '20000002'
        primero = self.registrar_prestamo_de_prueba([1, 2], '20000001', [integrante])
        self.assertEqual(prestamos.consultar_condiciones_prestamo('20000001')['pendientes'], 2)
        self.registrar_prestamo_de_prueba([3], '20000003', [integrante])
        self.assertEqual(prestamos.consultar_condiciones_prestamo(integrante)['pendientes'], 3)
        with self.assertRaisesRegex(Conflicto, 'Diego Prueba tiene 3 bienes pendientes'):
            self.registrar_prestamo_de_prueba([4], '20000003', [integrante])
        with self.assertRaises(Conflicto):
            self.registrar_prestamo_de_prueba([4], integrante)

        detalle = self.consultar_detalle_por_prestamo_y_bien(primero, 1)['id_detalle']
        prestamos.registrar_devolucion(primero, dict(detalles=[str(detalle)], **{
            f'condicion_{detalle}': 'BUENO'}), 2)
        self.assertEqual(prestamos.consultar_condiciones_prestamo('20000001')['pendientes'], 1)
        self.assertEqual(prestamos.consultar_condiciones_prestamo(integrante)['pendientes'], 2)
        self.assertTrue(self.registrar_prestamo_de_prueba([4], integrante))

    def test_entregas_simultaneas_comparten_el_cupo_del_integrante(self):
        self._preparar_prueba_cupo_grupal()
        integrante = '20000002'
        self.registrar_prestamo_de_prueba([1, 2], '20000001', [integrante])
        inicio = Barrier(2)

        def registrar_prestamo_grupal_en_simultaneo(datos):
            bien, responsable, actor = datos
            inicio.wait(timeout=5)
            return capturar_resultado_o_excepcion(self.registrar_prestamo_de_prueba, [bien], responsable, [integrante], actor)

        with ThreadPoolExecutor(max_workers=2) as hilos:
            resultados = list(hilos.map(registrar_prestamo_grupal_en_simultaneo, ((3, '20000001', 1), (4, '20000003', 2))))
        self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1, resultados)
        bloqueado = next(resultado for estado, resultado in resultados if estado == 'error')
        self.assertIsInstance(bloqueado, Conflicto)
        self.assertIn('Diego Prueba', str(bloqueado))

    def test_cupo_compartido_prioridad_y_entrega_de_la_reserva(self):
        reservas = self.servicios['reservas']
        self.ejecutar_sql_de_prueba("UPDATE limite_articulos_prestamo SET maximo_articulos=1 WHERE tipo_persona='ESTUDIANTE'")
        self.ejecutar_sql_de_prueba("INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(2,1,'Tablet')")
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        datos = dict(id_recurso=1, fecha_requerida=f'{manana}T10:00', acepta_condiciones='1')
        reserva = reservas.registrar_reserva(datos, 3)
        with self.assertRaisesRegex(Conflicto, 'reservas activas'):
            reservas.registrar_reserva(dict(datos, id_recurso=2), 3)
        with self.assertRaisesRegex(Conflicto, 'reservas activas'):
            self.registrar_prestamo_de_prueba([1])
        with self.assertRaisesRegex(Conflicto, 'después de su plazo'):
            reservas.expirar_reserva(reserva, {'motivo': 'Todavía en plazo'}, 2)
        self.ejecutar_sql_de_prueba('UPDATE reserva SET fecha_requerida=UTC_TIMESTAMP()-INTERVAL 1 SECOND WHERE id_reserva=%s', (reserva,))
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='MANTENIMIENTO' WHERE id_bien IN (2,3)")
        with self.assertRaisesRegex(Conflicto, 'Atiende primero'):
            self.registrar_prestamo_de_prueba([1], '20000002')
        reservas.preparar_reserva(reserva, {}, 2)
        prestamo = reservas.entregar_reserva(reserva, {'acepta_condiciones': '1'}, 2)
        self.assertEqual(reservas.consultar_reserva(reserva, '20000001')['estado'], 'ATENDIDA')
        self.assertIsNotNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1))

    def test_entrega_anticipada_de_reserva_preparada_dentro_del_horario(self):
        reservas = self.servicios['reservas']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        reserva = reservas.registrar_reserva(dict(
            id_recurso=1, fecha_requerida=f'{manana}T10:00', acepta_condiciones='1',
        ), 3)

        with self.assertRaisesRegex(Conflicto, 'El estado de la reserva'):
            reservas.entregar_reserva(reserva, {'acepta_condiciones': '1'}, 2)
        reservas.preparar_reserva(reserva, {}, 2)
        preparada = reservas.consultar_reserva(reserva, '20000001')
        bien_preparado = preparada['bienes'][0]
        self.assertEqual((preparada['estado'], bien_preparado['id_bien'], bien_preparado['estado_bien']),
                         ('LISTA_PARA_RETIRO', 1, 'RESERVADO'))
        self.assertLess(preparada['fecha_preparacion'], preparada['fecha_requerida'])
        self.assertEqual(preparada['fecha_limite_vencimiento'],
                         preparada['fecha_requerida'] + timedelta(hours=24))
        dias_sin_atencion_hoy = 127 ^ (1 << datetime.now(LIMA).weekday())
        self.ejecutar_sql_de_prueba(
            'UPDATE configuracion_general SET dias_atencion=%s', (dias_sin_atencion_hoy,),
        )
        with self.assertRaisesRegex(ValueError, 'No hay atención ese día'):
            reservas.entregar_reserva(reserva, {'acepta_condiciones': '1'}, 2)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_prestamo FROM prestamo'), [])
        self.assertEqual(reservas.consultar_reserva(reserva, '20000001')['estado'], 'LISTA_PARA_RETIRO')

        self.ejecutar_sql_de_prueba('UPDATE configuracion_general SET dias_atencion=127')
        prestamo = reservas.entregar_reserva(reserva, {'acepta_condiciones': '1'}, 2)
        atendida = reservas.consultar_reserva(reserva, '20000001')
        self.assertEqual((atendida['estado'], atendida['bienes'][0]['estado_bien']), ('ATENDIDA', 'PRESTADO'))
        entrega = self.ejecutar_sql_de_prueba(
            'SELECT fecha_entrega FROM prestamo WHERE id_prestamo=%s', (prestamo,),
        )[0]['fecha_entrega']
        self.assertLess(entrega, preparada['fecha_requerida'])
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_limite_devolucion'],
                         entrega + timedelta(days=3))

    def test_reserva_grupal_de_varios_bienes_se_entrega_completa_desde_el_formulario(self):
        self.ejecutar_sql_de_prueba(
            "INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(2,1,'Proyector'),(3,1,'Tablet')"
        )
        app = self.crear_aplicacion_de_prueba()
        lucia, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'lucia')
        diego, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'diego')
        encargado, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'encargado')

        def enviar(cliente, ruta, **datos):
            with cliente.session_transaction() as sesion:
                csrf = sesion['csrf']
            return cliente.post(ruta, data=dict(datos, csrf_token=csrf))

        self.assertIn(b'Agregar recurso', lucia.get('/reservas/nueva?id_recurso=1').data)
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        solicitud = dict(fecha_requerida=f'{manana}T10:00', acepta_condiciones='1')
        registro = enviar(lucia, '/reservas/nueva', id_recurso=['1', '2'], cantidad=['2', '1'],
                          tipo_prestamo='GRUPAL', participantes='20000002', **solicitud)
        self.assertEqual(registro.status_code, 302)
        ruta = registro.location
        identificador = int(ruta.rsplit('/', 1)[1])
        reservas = self.servicios['reservas']
        prestamos = self.servicios['prestamos']
        for documento in ('20000001', '20000002'):
            self.assertEqual(prestamos.consultar_condiciones_prestamo(documento)['reservas'], 3)
            self.assertEqual([r['id_reserva'] for r in reservas.consultar_reservas(documento)], [identificador])
        self.assertIn(b'Reserva de 3 bienes', diego.get(ruta).data)
        self.assertEqual(enviar(diego, ruta + '/cancelar').status_code, 403)
        with self.assertRaisesRegex(Conflicto, 'Diego Prueba'):
            reservas.registrar_reserva(dict(solicitud, id_recurso=3), 4)

        self.assertEqual(enviar(encargado, ruta + '/preparar').status_code, 409)
        sin_preparar = reservas.consultar_reserva(identificador, '20000001')
        self.assertTrue(all(b['id_bien'] is None for b in sin_preparar['bienes']))
        self.assertEqual(self.ejecutar_sql_de_prueba("SELECT id_bien FROM bien_material WHERE estado='RESERVADO'"), [])
        self.ejecutar_sql_de_prueba(
            "INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario) VALUES(4,2,'PROY-1')"
        )
        self.assertEqual(enviar(encargado, ruta + '/preparar').status_code, 302)
        self.assertIn(b'PROY-1', encargado.get(ruta).data)
        self.assertIn(b'observacion_entrega_4', encargado.get(ruta).data)
        entrega = enviar(encargado, ruta + '/entregar', acepta_condiciones='1',
                         observacion_entrega_4='Rayón previo en la carcasa')
        self.assertEqual(entrega.status_code, 302)
        prestamo = self.ejecutar_sql_de_prueba('SELECT id_prestamo,tipo_prestamo FROM prestamo')
        self.assertEqual(len(prestamo), 1)
        self.assertEqual(prestamo[0]['tipo_prestamo'], 'GRUPAL')
        self.assertEqual(len(self.ejecutar_sql_de_prueba('SELECT id_detalle FROM detalle_prestamo')), 3)
        self.assertEqual(self.ejecutar_sql_de_prueba(
            'SELECT observaciones_entrega FROM detalle_prestamo WHERE id_bien=4',
        ), [dict(observaciones_entrega='Rayón previo en la carcasa')])
        for documento in ('20000001', '20000002'):
            cupo = prestamos.consultar_condiciones_prestamo(documento)
            self.assertEqual((cupo['pendientes'], cupo['reservas']), (3, 0))
        self.assertEqual(reservas.consultar_reserva(identificador, '20000002')['estado'], 'ATENDIDA')
        historial = self.servicios['reportes'].consultar_reporte_filtrado(
            dict(tipo='historial_bien', codigo_inventario='PROY-1'),
        )
        self.assertEqual([r['id_reserva'] for r in historial['reservas']], [identificador])
        self.assertTrue(any(h['estado_nuevo'] == 'ATENDIDA' for h in historial['historial_reservas']))

    def test_reservas_grupales_simultaneas_comparten_el_cupo_del_integrante(self):
        self.ejecutar_sql_de_prueba("INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(2,1,'Tablet')")
        self.ejecutar_sql_de_prueba(
            "INSERT INTO persona(dni,nombres,apellidos,correo) VALUES('20000003','Ana','Prueba','ana@example.org')"
        )
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES('20000003','20000003')")
        self.ejecutar_sql_de_prueba("""INSERT INTO usuario_sistema(id_usuario,dni_persona,nombre_usuario,contrasena_hash,rol)
            VALUES(5,'20000003','ana','prueba','USUARIO')""")
        reservas = self.servicios['reservas']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        barrera = Barrier(2)

        def reservar(recurso, actor):
            barrera.wait()
            return capturar_resultado_o_excepcion(reservas.registrar_reserva, dict(
                recursos=[(recurso, 2)], tipo_prestamo='GRUPAL', participantes=['20000002'],
                fecha_requerida=f'{manana}T10:00', acepta_condiciones='1',
            ), actor)

        with ThreadPoolExecutor(max_workers=2) as ejecutor:
            resultados = list(ejecutor.map(reservar, (1, 2), (3, 5)))
        aceptadas = [valor for estado, valor in resultados if estado == 'ok']
        rechazadas = [valor for estado, valor in resultados if estado == 'error']
        self.assertEqual(len(aceptadas), 1, resultados)
        self.assertEqual(len(rechazadas), 1, resultados)
        self.assertIsInstance(rechazadas[0], Conflicto)
        self.assertIn('Diego Prueba', str(rechazadas[0]))
        self.assertEqual(self.servicios['prestamos'].consultar_condiciones_prestamo('20000002')['reservas'], 2)

    def test_reservas_independientes_de_distintas_categorias_se_registran_en_paralelo(self):
        self.ejecutar_sql_de_prueba("INSERT INTO categoria_recurso(id_categoria,nombre) VALUES(2,'Libros')")
        self.ejecutar_sql_de_prueba("INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(2,2,'Libro')")
        self.ejecutar_sql_de_prueba("""INSERT INTO politica_prestamo(tipo_persona,id_categoria,plazo_maximo,unidad_plazo)
            VALUES('ESTUDIANTE',2,1,'DIAS')""")
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        barrera = Barrier(2)

        def reservar(recurso, actor):
            barrera.wait()
            return self.servicios['reservas'].registrar_reserva(dict(
                recursos=[(recurso, 2)], fecha_requerida=f'{manana}T10:00', acepta_condiciones='1',
            ), actor)

        with ThreadPoolExecutor(max_workers=2) as ejecutor:
            identificadores = list(ejecutor.map(reservar, (1, 2), (3, 4)))
        self.assertEqual(len(set(identificadores)), 2)

    def test_reserva_individual_de_varios_bienes_libera_todo_al_expirar(self):
        reservas = self.servicios['reservas']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        identificador = reservas.registrar_reserva(dict(
            recursos=[(1, 2)], fecha_requerida=f'{manana}T10:00', acepta_condiciones='1',
        ), 3)
        siguiente = reservas.registrar_reserva(dict(
            id_recurso=1, fecha_requerida=f'{manana}T10:00', acepta_condiciones='1',
        ), 4)
        self.assertEqual({r['id_reserva']: r['posicion'] for r in reservas.consultar_reservas()},
                         {identificador: 1, siguiente: 2})
        reservas.preparar_reserva(identificador, {}, 2)
        self.ejecutar_sql_de_prueba('''UPDATE reserva SET fecha_limite_vencimiento=UTC_TIMESTAMP()-INTERVAL 1 SECOND
            WHERE id_reserva=%s''', (identificador,))
        self.assertEqual(reservas.procesar_reservas_vencidas(), 1)
        detalle = reservas.consultar_reserva(identificador, '20000001')
        self.assertEqual(detalle['estado'], 'EXPIRADA')
        self.assertEqual([b['estado_bien'] for b in detalle['bienes']], ['DISPONIBLE', 'DISPONIBLE'])
        self.assertEqual(self.servicios['prestamos'].consultar_condiciones_prestamo('20000001')['reservas'], 0)

    def test_ampliacion_unica_y_reserva_sin_ejemplar(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([1, 2, 3])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        datos = dict(cantidad=1, unidad='DIAS', fecha_actual=detalle['fecha_limite_devolucion'].isoformat())
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        reservas = self.servicios['reservas']
        reserva = reservas.registrar_reserva(dict(id_recurso=1, fecha_requerida=f'{manana}T10:00', acepta_condiciones='1'), 4)
        with self.assertRaisesRegex(Conflicto, 'reservas vigentes'):
            ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], datos, 2)
        reservas.cancelar_reserva(reserva, {}, 4)
        nuevo = ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], datos, 2)
        with self.assertRaisesRegex(Conflicto, 'única ampliación'):
            ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], dict(datos, fecha_actual=nuevo.isoformat()), 2)

    def test_operacion_propia_necesita_autorizacion_distinta_para_cada_accion(self):
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES('10000002','10000002')")
        servicio = self.servicios['prestamos']
        with self.assertRaisesRegex(Conflicto, 'otro administrador'):
            self.registrar_prestamo_de_prueba([1], '10000002')
        permiso = servicio.autorizar_operacion_propia(dict(dni_operador='10000002', accion='ENTREGA', motivo='Préstamo autorizado del ejemplar LAP-1.'), 1)
        prestamo = self.registrar_prestamo_de_prueba([1], '10000002', autorizacion=permiso)
        with self.assertRaisesRegex(Conflicto, 'ya se usó'):
            self.registrar_prestamo_de_prueba([2], '10000002', autorizacion=permiso)
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_detalle']
        datos = dict(detalles=[str(detalle)], **{f'condicion_{detalle}': 'BUENO'})
        with self.assertRaisesRegex(Conflicto, 'no corresponde'):
            servicio.registrar_devolucion(prestamo, dict(datos, autorizacion=permiso), 2)
        recepcion = servicio.autorizar_operacion_propia(dict(dni_operador='10000002', accion='DEVOLUCION', id_prestamo=prestamo, motivo='Recepción autorizada del ejemplar LAP-1.'), 1)
        servicio.registrar_devolucion(prestamo, dict(datos, autorizacion=recepcion), 2)
        self.assertIsNotNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])
        registro = self.ejecutar_sql_de_prueba('''SELECT estado_nuevo,dni_objetivo,dni_responsable,
            datos->>'$.id_prestamo_uso' AS prestamo FROM historial_estado WHERE id_historial_estado=%s''',
            (recepcion,))[0]
        self.assertEqual(registro, dict(estado_nuevo='UTILIZADA',dni_objetivo='10000002',
                                       dni_responsable='10000001',prestamo=str(prestamo)))

    def test_cambio_tipo_persona_conserva_cuenta_prestamo_y_motivo(self):
        prestamo = self.registrar_prestamo_de_prueba()
        servicio = self.servicios['personas']
        persona, version = servicio.consultar_persona('20000001')
        datos = dict(persona.a_diccionario(), version=version, tipo='DOCENTE', correo='lucia@unsa.edu.pe',
                     codigo_docente='DOC-001', departamento_academico='Informática',
                     facultad='Ingeniería', escuela_profesional='Computación', motivo_cambio_tipo='Nombramiento')
        servicio.editar_persona(persona.dni, datos, 1)
        nueva, _ = servicio.consultar_persona(persona.dni)
        self.assertEqual(nueva.tipo, 'DOCENTE')
        self.assertEqual(servicio.consultar_cambios_tipo_persona(persona.dni)[0]['motivo'], 'Nombramiento')
        historial = self.ejecutar_sql_de_prueba('''SELECT datos->>'$.datos_institucionales.cui' AS cui
            FROM historial_estado WHERE entidad='TIPO_PERSONA' AND dni_objetivo=%s''', (persona.dni,))[0]
        self.assertEqual(historial['cui'], '20000001')
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni_persona FROM usuario_sistema WHERE id_usuario=3')[0]['dni_persona'], persona.dni)
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_politica'], 1)

    def test_recepcion_propia_deja_el_danio_a_un_operador_independiente(self):
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES('10000002','10000002')")
        prestamos = self.servicios['prestamos']
        sanciones = self.servicios['sanciones']
        entrega = prestamos.autorizar_operacion_propia(dict(
            dni_operador='10000002', accion='ENTREGA', motivo='Entrega autorizada para la prueba.',
        ), 1)
        prestamo = self.registrar_prestamo_de_prueba([1, 2], '10000002', autorizacion=entrega)
        recepcion = prestamos.autorizar_operacion_propia(dict(
            dni_operador='10000002', accion='DEVOLUCION', id_prestamo=prestamo,
            motivo='Recepción autorizada de ambos bienes.',
        ), 1)
        detalles = [self.consultar_detalle_por_prestamo_y_bien(prestamo, bien)['id_detalle'] for bien in (1, 2)]
        datos = dict(detalles=[str(d) for d in detalles], autorizacion=recepcion)
        for detalle, evaluacion in zip(detalles, ('NO_ATRIBUIBLE', 'ATRIBUIBLE')):
            datos.update({
                f'condicion_{detalle}': 'DANADO',
                f'observacion_{detalle}': 'Se anotó el daño observado.',
                f'evaluacion_danio_{detalle}': evaluacion,
            })
        prestamos.registrar_devolucion(prestamo, datos, 2)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_sancion FROM sancion'), [])
        for bien in (1, 2):
            recibido = self.consultar_detalle_por_prestamo_y_bien(prestamo, bien)
            self.assertIsNotNone(recibido['fecha_devolucion'])
            self.assertEqual(prestamos.repositorio.consultar_evaluacion_danio(recibido), 'SIN_DETERMINAR')
        self.assertEqual(self.ejecutar_sql_de_prueba(
            "SELECT id_bien FROM bien_material WHERE estado='DANADO' ORDER BY id_bien",
        ), [dict(id_bien=1), dict(id_bien=2)])

        # Reproduce una autoevaluación que ya quedó guardada en la versión anterior.
        self.ejecutar_sql_de_prueba("""UPDATE historial_estado
            SET datos=JSON_SET(datos,'$.evaluacion_danio','NO_ATRIBUIBLE')
            WHERE entidad='BIEN_MATERIAL' AND id_entidad=1 AND datos->>'$.id_detalle'=%s""", (str(detalles[0]),))
        evaluacion = dict(
            causa='DANIO', gravedad='GRAVE', motivo='Revisión independiente.', confirma_danio_atribuible='1',
        )
        with self.assertRaises(PermissionError):
            sanciones.evaluar_falta_en_detalle_prestamo(prestamo, detalles[0], evaluacion, 2)
        for detalle in detalles:
            self.assertIsNotNone(sanciones.evaluar_falta_en_detalle_prestamo(prestamo, detalle, evaluacion, 1))

    def test_discrepancia_y_rectificacion_administrativa_de_devolucion(self):
        servicio = self.servicios['prestamos']
        reportes = self.servicios['reportes']
        prestamo = self.registrar_prestamo_de_prueba([1, 2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_detalle']
        datos = dict(detalles=[str(detalle)], **{
            f'condicion_{detalle}': 'BUENO', f'observacion_{detalle}': 'Observación de la recepción original.',
        })
        servicio.registrar_discrepancia_devolucion(prestamo, detalle, 'Se presentó LAP-2.', 2)
        self.ejecutar_sql_de_prueba("""INSERT INTO historial_estado
            (entidad,id_entidad,estado_anterior,estado_nuevo,fecha,observacion)
            VALUES('PRESTAMO',%s,'ACTIVO','ACTIVO',UTC_TIMESTAMP(),%s)""",
            (prestamo, f'Discrepancia en detalle #{detalle}: Registro anterior.'))
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])
        # La devolución ya no pide repetir el código de inventario mostrado en la fila.
        servicio.registrar_devolucion(prestamo, datos, 2)
        fecha_original = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion']
        with self.assertRaises(PermissionError):
            servicio.rectificar_devolucion(prestamo, detalle, 'Registro accidental', 2)
        servicio.rectificar_devolucion(prestamo, detalle, 'Registro accidental', 1)
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM bien_material WHERE id_bien=1')[0]['estado'], 'PRESTADO')
        registro = self.ejecutar_sql_de_prueba('''SELECT dni_objetivo,datos->>'$.condicion_original' AS condicion,
            datos->>'$.fecha_devolucion_original' AS fecha FROM historial_estado
            WHERE entidad='RECTIFICACION_DEVOLUCION' AND id_entidad=%s''', (detalle,))[0]
        self.assertEqual((registro['dni_objetivo'], registro['condicion']), ('10000002', 'BUENO'))
        self.assertIsNotNone(registro['fecha'])
        for tipo, filtro in (
            ('historial_bien', dict(codigo_inventario='LAP-1')),
            ('historial_persona', dict(dni_persona='20000001')),
        ):
            historial = reportes.consultar_reporte_filtrado(dict(tipo=tipo, **filtro))
            filas = historial['filas']
            discrepancias = [f for f in filas if f['evento'] == 'Discrepancia de devolución']
            self.assertCountEqual([f['codigo_inventario'] for f in discrepancias], ['LAP-1', 'LAP-1'])
            original, = [f for f in filas if f['evento'] == 'Devolución original rectificada']
            self.assertEqual((original['fecha'], original['condicion_devolucion'], original['dni_registrador']),
                             (fecha_original, 'BUENO', '10000002'))
            self.assertEqual(original['observacion'], 'Observación de la recepción original.')
            rectificacion, = [f for f in filas if f['evento'] == 'Rectificación de devolución']
            self.assertEqual((rectificacion['dni_registrador'], rectificacion['observacion']),
                             ('10000001', 'Registro accidental'))
            actual = next(d for d in historial['prestamos'] if d['codigo_inventario'] == 'LAP-1')
            self.assertIsNone(actual['fecha_devolucion'])
        otro = reportes.consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario='LAP-2'))
        self.assertFalse(any(f['evento'] in (
            'Discrepancia de devolución', 'Devolución original rectificada', 'Rectificación de devolución',
        ) for f in otro['filas']))

    # OPE-01

    def test_procesador_ejecuta_revision_de_sanciones_y_reservas(self):
        procesador = ServicioAplicacionProcesador()
        resultado = procesador.procesar_revision_de_vencimientos([
            self.servicios['sanciones'].procesar_sanciones_por_vencimiento,
            self.servicios['reservas'].procesar_reservas_vencidas,
        ])
        self.assertEqual(resultado, 'ok')

    def test_procesador_continua_y_registra_el_error_si_una_operacion_falla(self):
        procesador = ServicioAplicacionProcesador()
        revisiones = []

        def operacion_fallida():
            raise RuntimeError('fallo de prueba')

        def operacion_correcta():
            revisiones.append('revisado')

        with self.assertLogs('servicios.control.servicio_procesador', level='ERROR') as salida:
            resultado = procesador.procesar_revision_de_vencimientos([operacion_fallida, operacion_correcta])
        self.assertEqual(resultado, 'error')
        self.assertIn('fallo de prueba', '\n'.join(salida.output))
        self.assertEqual(revisiones, ['revisado'])
        self.assertEqual(procesador.procesar_revision_de_vencimientos([operacion_correcta]), 'ok')
        self.assertEqual(revisiones, ['revisado', 'revisado'])

if __name__ == '__main__':
    unittest.main()
