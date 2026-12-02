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

from mysql.connector import IntegrityError, DatabaseError

from werkzeug.security import generate_password_hash

from app import create_app, crear_servicios, procesar_vencimientos
from dominio.compartido.validacion import LIMA, Conflicto, convertir_fecha_local_de_lima_a_utc
from dominio.gestion_control.politica_prestamo import PoliticaPrestamo
from dominio.gestion_prestamos.devolucion import Devolucion
from dominio.gestion_prestamos.prestamo import Prestamo
from dominio.gestion_prestamos.solicitud_ampliacion import SolicitudAmpliacion
from tests.soporte_sql import ejecutar_archivo_sql
from repositorio.personas_usuarios.repositorio_persona_sql import RepositorioPersonaSQL
from repositorio.prestamos.repositorio_ampliacion_prestamo_sql import RepositorioAmpliacionPrestamoSQL
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL
from servicios.control.servicio_procesador import procesar_revision_de_vencimientos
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
            cur.execute("""INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,identificador_sistema,estado)
                VALUES(1,1,'LAP-1','SR-TEST-LAP-1','DISPONIBLE'),(2,1,'LAP-2','SR-TEST-LAP-2','DISPONIBLE'),(3,1,'LAP-3','SR-TEST-LAP-3','DISPONIBLE')""")
            cur.execute("""INSERT INTO politica_prestamo(id_politica,tipo_persona,id_categoria,
                plazo_maximo,unidad_plazo) VALUES(1,'ESTUDIANTE',1,3,'DIAS')""")
            cur.execute("INSERT INTO limite_articulos_prestamo VALUES('ESTUDIANTE',3)")
            cur.execute("""INSERT INTO configuracion_general(id_configuracion,hora_apertura,hora_cierre,
                dias_atencion,plazo_espera,plazo_retiro) VALUES(1,'00:00','23:59',127,2,24)""")
        self.servicios = crear_servicios(self.conexion)

    def test_busca_participantes_por_dni_y_nombre_sin_incluir_al_solicitante(self):
        servicio = self.servicios['reservas']
        esperado = [dict(dni='20000002', nombre_completo='Diego Prueba')]
        for termino in ('20000002', 'Diego', 'Prueba', 'prueba die', '200000'):
            with self.subTest(termino=termino):
                self.assertEqual(servicio.buscar_participantes('20000001', termino), esperado)
        self.assertEqual(servicio.buscar_participantes('20000001', '%%'), [])
        self.ejecutar_sql_de_prueba(
            "UPDATE estudiante SET estado_matricula='NO_VIGENTE' WHERE dni='20000002'"
        )
        self.assertEqual(servicio.buscar_participantes('20000001', 'Diego'), [])

    # Utilidades

    def test_sql_exige_identificador_unico_del_bien(self):
        for identificador, esperado in ((None, 1048), ('SR-TEST-LAP-1', 1062)):
            with self.subTest(identificador=identificador), self.assertRaises(IntegrityError) as error:
                self.ejecutar_sql_de_prueba('''INSERT INTO bien_material
                    (id_recurso,codigo_inventario,identificador_sistema) VALUES(1,'NUEVO',%s)''',
                    (identificador,))
            self.assertEqual(error.exception.errno, esperado)

    def test_sql_un_solo_detalle_pendiente_conserva_historicos(self):
        primero = self.registrar_prestamo_de_prueba()
        detalle = self.consultar_detalle_por_prestamo_y_bien(primero, 1)['id_detalle']
        self.ejecutar_sql_de_prueba('''INSERT INTO prestamo
            (dni_persona,dni_encargado,fecha_solicitud,fecha_entrega)
            VALUES('20000002','10000002',UTC_TIMESTAMP(),UTC_TIMESTAMP())''')
        segundo = self.ejecutar_sql_de_prueba('SELECT MAX(id_prestamo) id FROM prestamo')[0]['id']
        insertar = '''INSERT INTO detalle_prestamo(id_prestamo,id_bien,id_politica,fecha_limite_devolucion)
            VALUES(%s,1,1,UTC_TIMESTAMP()+INTERVAL 1 DAY)'''
        with self.assertRaises(IntegrityError):
            self.ejecutar_sql_de_prueba(insertar, (segundo,))
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='PERDIDO' WHERE id_bien=1")
        with self.assertRaises(IntegrityError):
            self.ejecutar_sql_de_prueba(insertar, (segundo,))
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_regularizacion=UTC_TIMESTAMP() '
                                  'WHERE id_detalle=%s', (detalle,))
        self.ejecutar_sql_de_prueba(insertar, (segundo,))
        self.assertEqual(self.ejecutar_sql_de_prueba(
            'SELECT COUNT(*) n FROM detalle_prestamo WHERE id_bien=1')[0]['n'], 2)

    def test_sql_reserva_exige_bien_del_recurso_y_prestamo_unico(self):
        prestamo = self.registrar_prestamo_de_prueba()
        self.ejecutar_sql_de_prueba("INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(2,1,'Proyector')")
        self.ejecutar_sql_de_prueba('''INSERT INTO reserva(id_reserva,dni_persona,fecha_solicitud,
            fecha_requerida,id_prestamo_ref) VALUES(1,'20000001',UTC_TIMESTAMP(),UTC_TIMESTAMP(),%s),
            (2,'20000002',UTC_TIMESTAMP(),UTC_TIMESTAMP(),NULL),
            (3,'20000002',UTC_TIMESTAMP(),UTC_TIMESTAMP(),NULL)''', (prestamo,))
        self.ejecutar_sql_de_prueba('INSERT INTO detalle_reserva(id_reserva,id_recurso) VALUES(1,2)')
        with self.assertRaises(IntegrityError):
            self.ejecutar_sql_de_prueba('UPDATE detalle_reserva SET id_bien=2 WHERE id_reserva=1')
        self.ejecutar_sql_de_prueba('UPDATE detalle_reserva SET id_recurso=1,id_bien=2 WHERE id_reserva=1')
        with self.assertRaises(IntegrityError):
            self.ejecutar_sql_de_prueba('UPDATE reserva SET id_prestamo_ref=%s WHERE id_reserva=2', (prestamo,))

    def test_sql_rechaza_estados_incoherentes_de_sancion(self):
        prestamo = self.registrar_prestamo_de_prueba()
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_detalle']
        insertar = '''INSERT INTO sancion(id_detalle,causa,motivo,fecha,estado,gravedad,
            fecha_cierre,fecha_regularizacion,fecha_fin) VALUES(%s,'DANIO','Prueba',UTC_TIMESTAMP(),
            %s,%s,%s,%s,%s)'''
        ahora = self.servicios['prestamos'].repositorio.consultar_fecha_actual()
        for estado, gravedad, cierre, regularizacion, fin in (
            ('ACTIVA', 'GRAVE', ahora, None, None),
            ('ANULADA', 'GRAVE', None, None, None),
            ('LEVANTADA', 'GRAVE', ahora, None, ahora),
            ('CUMPLIDA', 'GRAVE', ahora, ahora, ahora + timedelta(days=1)),
            ('CUMPLIDA', 'MUY_GRAVE', ahora, ahora, None),
            ('ACTIVA', 'MUY_GRAVE', None, None, ahora),
        ):
            with self.subTest(estado=estado, gravedad=gravedad), self.assertRaises(DatabaseError) as error:
                self.ejecutar_sql_de_prueba(insertar, (detalle, estado, gravedad, cierre, regularizacion, fin))
            self.assertEqual(error.exception.errno, 3819)
        # El levantamiento anticipado y la anulación sin regularización siguen permitidos.
        self.ejecutar_sql_de_prueba(insertar, (detalle, 'LEVANTADA', 'GRAVE', ahora, ahora,
                                             ahora + timedelta(days=180)))
        self.ejecutar_sql_de_prueba(insertar, (detalle, 'ANULADA', 'GRAVE', ahora, None, None))

    def registrar_prestamo_de_prueba(self, bienes=(1,), persona='20000001', participantes=(), actor=2, autorizacion=None):
        return self.servicios['prestamos'].registrar_prestamo(dict(
            dni_persona=persona, bienes=list(bienes), acepta_condiciones=True,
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

    def test_error_de_restablecimiento_conserva_la_accion_de_editar_cuenta(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        cuenta = self.servicios['cuentas'].consultar_cuenta('20000001')
        restablecer = '/cuentas/20000001/restablecer'
        editar = '/cuentas/20000001/editar'
        respuesta = cliente.post(restablecer, data=dict(csrf_token=csrf, motivo=' ', version=cuenta['version']))
        self.assertEqual(respuesta.status_code, 400)
        html = respuesta.get_data(as_text=True)
        self.assertIn(f'action="{editar}"', html)
        self.assertIn(f'action="{restablecer}"', html)

        guardada = cliente.post(editar, data=dict(csrf_token=csrf, version=cuenta['version'], nombre_usuario='lucia-nuevo'))
        self.assertEqual((guardada.status_code, guardada.location), (302, '/personas/20000001'))
        self.assertEqual(self.servicios['cuentas'].consultar_cuenta('20000001')['nombre_usuario'], 'lucia-nuevo')
        respuesta = cliente.post(restablecer, data=dict(csrf_token=csrf, motivo='Motivo válido', version=cuenta['version']))
        self.assertEqual(respuesta.status_code, 409)
        self.assertIn(f'href="{editar}">Cargar datos actuales', respuesta.get_data(as_text=True))

    def test_conflicto_de_edicion_ofrece_recargar_datos_actuales(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        personas = self.servicios['personas']
        persona, anterior = personas.consultar_persona('20000001')
        datos = dict(persona.a_diccionario(), version=anterior, csrf_token=csrf)
        personas.editar_persona('20000001', dict(datos, nombres='Nombre actualizado'), 1)
        editar = '/personas/20000001/editar'
        respuesta = cliente.post(editar, data=dict(datos, telefono='999123456'))
        self.assertEqual(respuesta.status_code, 409)
        html = respuesta.get_data(as_text=True)
        self.assertIn(f'href="{editar}">Cargar datos actuales', html)
        self.assertIn(f'name="version" value="{anterior}"', html)
        self.assertIn('"requiere_recarga": true', html)
        recarga = cliente.get(editar).get_data(as_text=True)
        self.assertIn('Nombre actualizado', recarga)
        self.assertNotIn(anterior, recarga)

        recursos = self.servicios['recursos']
        anterior = recursos.consultar_categoria(1)['version']
        recursos.guardar_categoria(dict(nombre='Nueva categoría registrada', version=anterior), 1, identificador=1)
        respuesta = cliente.post('/recursos/categorias', data=dict(
            csrf_token=csrf, id_categoria='1', nombre='Nombre de prueba', version=anterior,
            volver='administracion', _formulario='categoria-1',
        ))
        recargar_categorias = '/recursos/administracion?vista=categorias#categorias'
        self.assertEqual(respuesta.status_code, 409)
        self.assertIn(f'href="{recargar_categorias}">Cargar datos actuales', respuesta.get_data(as_text=True))
        self.assertIn('Nueva categoría registrada', cliente.get(recargar_categorias).get_data(as_text=True))

    def test_rechazos_de_desactivacion_y_eliminacion_mantienen_su_pantalla(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        self.ejecutar_sql_de_prueba("INSERT INTO administrativo(dni,codigo_empleado,area) VALUES ('10000001','EMP-1','Administración')")
        desactivar = '/personas/10000001/desactivar'
        ficha = cliente.get('/personas/10000001').get_data(as_text=True)
        self.assertNotIn(f'action="{desactivar}"', ficha)
        respuesta = cliente.post(desactivar, data=dict(csrf_token=csrf))
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('<h1>Admin Prueba</h1>', respuesta.get_data(as_text=True))

        for destino, vista, texto in (
            ('/recursos/1/eliminar?q=Laptop', 'administracion', 'tiene bienes registrados'),
            ('/recursos/1/eliminar', '', 'tiene bienes registrados'),
            ('/recursos/categorias/1/eliminar', 'administracion', 'tiene recursos registrados'),
            ('/recursos/categorias/1/eliminar', '', 'tiene recursos registrados'),
        ):
            with self.subTest(destino=destino, vista=vista):
                respuesta = cliente.post(destino, data=dict(csrf_token=csrf, volver=vista))
                self.assertEqual(respuesta.status_code, 409)
                html = respuesta.get_data(as_text=True)
                self.assertIn(texto, html)
                self.assertIn('error-formulario', html)
                self.assertNotIn('<h1>Operación no completada</h1>', html)
                if destino.endswith('?q=Laptop'):
                    self.assertIn('method="get" action="/recursos/administracion"', html)
                    self.assertIn('value="Laptop"', html)

    def test_alta_de_recurso_recupera_el_dialogo_o_el_formulario_independiente(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        datos = dict(csrf_token=csrf, volver='administracion', nombre=' ', id_categoria='1', marca='Marca de prueba')
        respuesta = cliente.post('/recursos/nuevo?vista=categorias', data=dict(datos, _formulario='registro-recurso'))
        self.assertEqual(respuesta.status_code, 400)
        html = respuesta.get_data(as_text=True)
        self.assertIn('<dialog id="registro-recurso"', html)
        self.assertIn('name="_formulario" value="registro-recurso"', html)
        self.assertIn('"marca": ["Marca de prueba"]', html)
        self.assertIn('aria-current="page">Categorías', html)

        respuesta = cliente.post('/recursos/nuevo', data=datos)
        self.assertEqual(respuesta.status_code, 400)
        self.assertNotIn('<dialog id="registro-recurso"', respuesta.get_data(as_text=True))

    def test_guardar_politica_tras_eliminacion_rechazada_edita_la_politica(self):
        prestamo = self.registrar_prestamo_de_prueba()
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        respuesta = cliente.post('/politicas/1/eliminar', data=dict(csrf_token=csrf, _formulario='eliminar-politica'))
        self.assertEqual(respuesta.status_code, 409)
        html = respuesta.get_data(as_text=True)
        accion = re.search(r'id="editar-politica"\s+action="([^"]+)"', html)[1]
        self.assertEqual(accion, '/politicas/1/editar')
        self.assertIn('form="editar-politica"', html)
        self.assertIn('action="/politicas/nueva"', cliente.get('/politicas/nueva').get_data(as_text=True))
        _, version = self.servicios['politicas'].consultar_politica_prestamo(1)
        guardada = cliente.post(accion, data=dict(
            csrf_token=csrf, version=version, _formulario='editar-politica', id_categoria='1',
            tipo_persona='ESTUDIANTE', plazo_maximo='4', unidad_plazo='DIAS',
        ))
        self.assertEqual((guardada.status_code, guardada.location), (302, '/politicas'))
        activas = self.servicios['politicas'].consultar_politicas_prestamo()
        self.assertEqual([politica['plazo_maximo'] for politica in activas], [4])
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_politica'], 1)

    def test_primer_bien_opcional_ignora_campos_al_desmarcar_y_exige_codigo_al_marcar(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        datos = dict(csrf_token=csrf, id_categoria='1', _primer_bien_opcional='1')
        desmarcado = cliente.post('/recursos/nuevo', data=dict(
            datos, nombre='Recurso sin primer bien', codigo_inventario='OCULTO', ubicacion='Dato conservado',
        ))
        self.assertEqual(desmarcado.status_code, 302)
        marcado = cliente.post('/recursos/nuevo', data=dict(
            datos, nombre='Recurso incompleto', agregar_primer_bien='1',
        ))
        self.assertEqual(marcado.status_code, 400)
        self.assertRegex(marcado.get_data(as_text=True), r'name="agregar_primer_bien"[^>]*\bchecked\b')
        self.assertEqual(self.ejecutar_sql_de_prueba("""SELECT r.nombre,b.id_bien FROM recurso r
            LEFT JOIN bien_material b USING (id_recurso)
            WHERE r.nombre IN ('Recurso sin primer bien','Recurso incompleto')"""),
            [dict(nombre='Recurso sin primer bien', id_bien=None)])

    def test_alta_de_recurso_y_primer_bien_es_atomica(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        base = dict(csrf_token=csrf, id_categoria='1', volver='administracion', _formulario='registro-recurso')
        recurso_solo = cliente.post('/recursos/nuevo', data=dict(
            base, nombre='Recurso sin bien', numero_serie=' ', descripcion_bien='  ',
        ))
        self.assertEqual(recurso_solo.status_code, 302)
        sin_codigo = cliente.post('/recursos/nuevo', data=dict(
            base, nombre='Recurso con bien incompleto', ubicacion='Laboratorio', codigo_inventario=' ',
        ))
        self.assertEqual(sin_codigo.status_code, 400)
        html = sin_codigo.get_data(as_text=True)
        self.assertIn('Código de inventario', html)
        self.assertIn('"ubicacion": ["Laboratorio"]', html)
        duplicado = cliente.post('/recursos/nuevo', data=dict(
            base, nombre='Recurso con bien duplicado', codigo_inventario='LAP-1',
        ))
        self.assertEqual(duplicado.status_code, 409)
        completo = cliente.post('/recursos/nuevo', data=dict(
            base, nombre='Recurso con bien válido', codigo_inventario='PRO-1', ubicacion='Laboratorio',
        ))
        self.assertEqual(completo.status_code, 302)
        filas = self.ejecutar_sql_de_prueba('''SELECT r.nombre,b.codigo_inventario,b.ubicacion FROM recurso r
            LEFT JOIN bien_material b ON b.id_recurso=r.id_recurso WHERE r.nombre LIKE 'Recurso %' ORDER BY r.id_recurso''')
        self.assertEqual(filas, [
            dict(nombre='Recurso sin bien', codigo_inventario=None, ubicacion=None),
            dict(nombre='Recurso con bien válido', codigo_inventario='PRO-1', ubicacion='Laboratorio'),
        ])

    def test_listado_de_personas_distingue_activacion_pendiente_de_acceso(self):
        self.ejecutar_sql_de_prueba('''INSERT INTO persona (dni,nombres,apellidos,estado,correo)
            VALUES ('20000004','Persona','Pendiente','ACTIVA','pendiente@example.org')''')
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante (dni,cui) VALUES ('20000004','20000004')")
        cuentas = self.servicios['cuentas']
        cuenta = cuentas.registrar_cuenta('20000004', 'pendiente', 1)
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        ruta = '/personas?q=20000004'
        pendiente = cliente.get(ruta).get_data(as_text=True)
        self.assertIn('Pendiente de activación', pendiente)
        self.assertNotIn('Con acceso', pendiente)
        fila = self.servicios['personas'].consultar_personas({'q': '20000004'})['personas'][0]
        self.assertTrue(fila['activacion_pendiente'])
        self.assertNotIn('contrasena_hash', fila)
        self.assertNotIn(cuenta.codigo_activacion, pendiente)
        cuentas.activar_cuenta(cuenta.nombre_usuario, cuenta.codigo_activacion, CLAVE, CLAVE)
        activa = cliente.get(ruta).get_data(as_text=True)
        self.assertIn('Con acceso', activa)
        self.assertNotIn('Pendiente de activación', activa)

    def test_listado_de_personas_busca_nombre_completo_y_conserva_filtros(self):
        self.ejecutar_sql_de_prueba("UPDATE estudiante SET cui='20331155' WHERE dni='20000001'")
        personas = self.servicios['personas']
        for consulta in ('Lucia Prueba', '20000001', '20331155'):
            with self.subTest(consulta=consulta):
                resultado = personas.consultar_personas(dict(q=consulta, tipo='ESTUDIANTE', cuenta='CON_CUENTA'))
                self.assertEqual(resultado['total'], 1)
                self.assertEqual([p['dni'] for p in resultado['personas']], ['20000001'])
        resultado = personas.consultar_personas(dict(q='Lucia Prueba', estado='INACTIVA'))
        self.assertEqual((resultado['total'], resultado['personas']), (0, []))

    def test_catalogo_y_administracion_encuentran_serie_e_identificador_segun_estado(self):
        self.ejecutar_sql_de_prueba('''UPDATE bien_material SET numero_serie='PRUEBA-SERIE-01',
            identificador_sistema='SR-2026-X9B4KQ',estado='DANADO' WHERE id_bien=1''')
        recursos, bienes = self.servicios['recursos'], self.servicios['bienes']
        for consulta in ('LAP-1', 'PRUEBA-SERIE-01', 'SR-2026-X9B4KQ'):
            with self.subTest(consulta=consulta):
                filtros = dict(q=consulta, estado='DANADO', id_categoria='1', id_recurso='1')
                self.assertEqual([b['id_bien'] for b in bienes.consultar_bienes_materiales(filtros)], [1])
                self.assertEqual([r['id_recurso'] for r in recursos.consultar_recursos(filtros)], [1])
                grupos = recursos.consultar_administracion_recursos(filtros)['grupos']
                self.assertEqual([b['id_bien'] for b in grupos[0]['bienes']], [1])
                self.assertEqual(recursos.consultar_recursos(dict(filtros, estado='DISPONIBLE')), [])
        solo_disponibles = dict(q='LAP-1', solo_disponibles=True)
        self.assertEqual(bienes.consultar_bienes_materiales(solo_disponibles), [])
        self.assertEqual(recursos.consultar_recursos(solo_disponibles), [])
        self.assertEqual(recursos.consultar_administracion_recursos(solo_disponibles)['grupos'], [])

    def test_alta_de_bien_con_recurso_inexistente_permite_corregir_el_formulario(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        datos = dict(csrf_token=csrf, id_recurso='9999', codigo_inventario='PRO-PRUEBA')
        for serie in ('', 'SERIE-DE-PRUEBA'):
            with self.subTest(serie=serie):
                respuesta = cliente.post('/bienes/nuevo', data=dict(datos, numero_serie=serie))
                self.assertEqual(respuesta.status_code, 409)
                html = respuesta.get_data(as_text=True)
                self.assertIn('El recurso seleccionado ya no existe', html)
                self.assertIn('PRO-PRUEBA', html)
        self.assertFalse(self.ejecutar_sql_de_prueba("SELECT id_bien FROM bien_material WHERE codigo_inventario='PRO-PRUEBA'"))
        respuesta = cliente.post('/bienes/nuevo', data=dict(datos, id_recurso='1'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(self.ejecutar_sql_de_prueba("SELECT id_bien FROM bien_material WHERE codigo_inventario='PRO-PRUEBA'"))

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
        self.assertTrue(acceso.validar_sesion(token, 3), 'la cuenta solicitante conserva su sesión')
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
        codigo = re.search(r'<code\b[^>]*>([A-Za-z0-9_-]{43})</code>', respuesta.get_data(as_text=True))[1]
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

    def test_solo_administrador_puede_desactivar_una_ficha_administradora(self):
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES('10000001','10000001')")
        self.ejecutar_sql_de_prueba("UPDATE usuario_sistema SET rol='ADMINISTRADOR' WHERE id_usuario=3")
        acceso = self.servicios['acceso']
        session = acceso.registrar_sesion(1)
        personas = self.servicios['personas']
        persona, version = personas.consultar_persona('10000001')
        cambios = dict(persona.a_diccionario(), version=version, estado='INACTIVA')
        app = self.crear_aplicacion_de_prueba()
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'encargado')
        ficha = '/personas/10000001'
        self.assertNotIn(ficha + '/desactivar', cliente.get(ficha).get_data(as_text=True))
        self.assertIn('type="hidden" name="estado" value="ACTIVA"',
                      cliente.get(ficha + '/editar').get_data(as_text=True))
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        self.assertEqual(cliente.post(ficha + '/desactivar', data={'csrf_token': csrf}).status_code, 403)
        self.assertEqual(cliente.post(ficha + '/editar', data=dict(cambios, csrf_token=csrf)).status_code, 403)
        self.assertEqual(personas.consultar_persona('10000001')[0].estado, 'ACTIVA')
        self.assertTrue(acceso.validar_sesion(session, 1))
        personas.desactivar_persona('10000001', 3)
        self.assertEqual(personas.consultar_persona('10000001')[0].estado, 'INACTIVA')
        self.assertFalse(acceso.validar_sesion(session, 1))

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
        self.servicios['prestamos'].registrar_devolucion(
            prestamo, [Devolucion(id_detalle=identificador, condicion='BUENO')], 2,
        )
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

    def test_eliminar_bien_respeta_el_estado_y_los_prestamos_registrados(self):
        bienes = self.servicios['bienes']
        prestamos = self.servicios['prestamos']
        self.assertTrue(bienes.consultar_detalle_bien_material(1)['permite_eliminar'])
        prestamo = self.registrar_prestamo_de_prueba([1])
        self.assertFalse(bienes.consultar_detalle_bien_material(1)['permite_eliminar'])
        with self.assertRaisesRegex(Conflicto, 'Solo puedes eliminar un bien disponible'):
            bienes.eliminar_bien_material(1, 1)

        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        prestamos.registrar_devolucion(prestamo, [Devolucion(id_detalle=detalle['id_detalle'], condicion='BUENO')], 2)
        ficha = bienes.consultar_detalle_bien_material(1)
        self.assertEqual(ficha['bien']['estado'], 'DISPONIBLE')
        self.assertFalse(ficha['permite_eliminar'])
        with self.assertRaisesRegex(Conflicto, 'tiene préstamos registrados'):
            bienes.eliminar_bien_material(1, 1)
        self.assertTrue(bienes.consultar_detalle_bien_material(2)['permite_eliminar'])
        bienes.eliminar_bien_material(2, 1)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_bien FROM bien_material WHERE id_bien=2'), [])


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

    def test_error_de_cambio_manual_no_altera_el_formulario_de_mantenimiento(self):
        cliente, _ = self.enviar_formulario_de_inicio_de_sesion(self.crear_aplicacion_de_prueba(), 'admin')
        with cliente.session_transaction() as sesion:
            csrf = sesion['csrf']
        accion = '/bienes/1/estado'
        respuesta = cliente.post(accion, data=dict(
            csrf_token=csrf, _formulario='cambiar-estado', estado_esperado='DANADO',
            estado='DANADO', motivo='Observación del cambio manual',
        ))
        self.assertEqual(respuesta.status_code, 409)
        html = respuesta.get_data(as_text=True)
        manual = re.search(r'<form\b[^>]*id="cambiar-estado"[^>]*>.*?</form>', html, re.S)[0]
        envio = re.search(r'<form\b[^>]*id="enviar-mantenimiento"[^>]*>.*?</form>', html, re.S)[0]
        self.assertIn('form="cambiar-estado"', manual)
        self.assertIn('Observación del cambio manual', manual)
        self.assertNotIn('Observación del cambio manual', envio)
        self.assertIn('name="estado" value="MANTENIMIENTO"', envio)
        self.assertIn('form="enviar-mantenimiento"', envio)
        enviado = cliente.post(accion, data=dict(
            csrf_token=csrf, _formulario='enviar-mantenimiento', estado_esperado='DISPONIBLE',
            estado='MANTENIMIENTO', motivo='Revisión programada', entregado_a='Taller',
        ))
        self.assertEqual(enviado.status_code, 302)
        recibido = cliente.get('/bienes/1').get_data(as_text=True)
        formulario = re.search(r'<form\b[^>]*id="recibir-mantenimiento"[^>]*>.*?</form>', recibido, re.S)[0]
        self.assertIn('name="_formulario" value="recibir-mantenimiento"', formulario)
        self.assertIn('form="recibir-mantenimiento"', formulario)

    # AMP-01

    def test_solicitud_de_ampliacion_se_aprueba_una_sola_vez(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([1])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        limite = detalle['fecha_limite_devolucion']
        datos_previos = dict(cantidad=1, unidad='DIAS', fecha_limite_anterior=limite, es_solicitud=True)
        self.assertGreater(ampliaciones.consultar_condiciones_ampliacion(prestamo, detalle['id_detalle'], datos_previos, 3)['cantidad_maxima'], 0)
        self.assertEqual(ampliaciones.previsualizar_ampliacion_prestamo(prestamo, detalle['id_detalle'], datos_previos, 3), limite + timedelta(days=1))
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_limite_devolucion'], limite)
        with self.assertRaises(PermissionError):
            ampliaciones.previsualizar_ampliacion_prestamo(prestamo, detalle['id_detalle'], datos_previos, 4)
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
        devoluciones = [Devolucion(id_detalle=detalle['id_detalle'], condicion='BUENO')]
        with patch.object(RepositorioAmpliacionPrestamoSQL, 'resolver_solicitud_ampliacion',
                          side_effect=Conflicto('Conflicto de prueba al guardar el rechazo')):
            with self.assertRaisesRegex(Conflicto, 'guardar el rechazo'):
                self.servicios['prestamos'].registrar_devolucion(prestamo, devoluciones, 2)
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)['fecha_devolucion'])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM bien_material WHERE id_bien=2'),
                         [dict(estado='PRESTADO')])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM solicitud_ampliacion'),
                         [dict(estado='PENDIENTE')])

        self.servicios['prestamos'].registrar_devolucion(prestamo, devoluciones, 2)
        with self.assertRaisesRegex(Conflicto, 'resuelta'):
            ampliaciones.aprobar_solicitud_ampliacion(solicitud, {}, 2)
        fila = self.ejecutar_sql_de_prueba('SELECT estado,observacion_resolucion FROM solicitud_ampliacion')[0]
        self.assertEqual(fila['estado'], 'RECHAZADA')
        self.assertIn('devuelto', fila['observacion_resolucion'])

    def test_intentar_aprobar_solicitud_vencida_confirma_el_rechazo(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([2])
        id_detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)['id_detalle']
        solicitud = ampliaciones.solicitar_ampliacion(
            prestamo, id_detalle, dict(cantidad='1', unidad='DIAS', motivo='Tesis'), 3,
        )
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=UTC_TIMESTAMP()')
        with self.assertRaisesRegex(Conflicto, 'rechazada automáticamente'):
            ampliaciones.aprobar_solicitud_ampliacion(solicitud, {}, 2)

        fila, = self.ejecutar_sql_de_prueba('SELECT estado,dni_resolucion,observacion_resolucion FROM solicitud_ampliacion')
        self.assertEqual((fila['estado'], fila['dni_resolucion']), ('RECHAZADA', None))
        self.assertIn('vencimiento', fila['observacion_resolucion'])
        self.assertFalse(self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)['ampliado'])
        self.assertEqual(self.ejecutar_sql_de_prueba("""SELECT datos->>'$.id_solicitud' solicitud
            FROM historial_estado WHERE entidad='PRESTAMO' AND estado_nuevo='SOLICITUD_RECHAZADA'"""),
                         [dict(solicitud=str(solicitud))])

    def test_perdida_rechaza_solo_la_ampliacion_de_su_detalle_en_la_misma_transaccion(self):
        prestamos, ampliaciones = self.servicios['prestamos'], self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([1, 2])
        afectados = [self.consultar_detalle_por_prestamo_y_bien(prestamo, bien)['id_detalle'] for bien in (1, 2)]
        datos = dict(cantidad='1', unidad='DIAS', motivo='Práctica')
        solicitudes = [ampliaciones.solicitar_ampliacion(prestamo, detalle, datos, 3) for detalle in afectados]

        with patch.object(RepositorioAmpliacionPrestamoSQL, 'resolver_solicitud_ampliacion',
                          side_effect=Conflicto('Conflicto de prueba al guardar el rechazo')):
            with self.assertRaises(Conflicto):
                prestamos.registrar_perdida_bien_material(prestamo, afectados[0], 'Pérdida comprobada', 2)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM bien_material WHERE id_bien=1')[0]['estado'], 'PRESTADO')
        self.assertFalse(self.ejecutar_sql_de_prueba('SELECT estado FROM sancion'))

        prestamos.registrar_perdida_bien_material(prestamo, afectados[0], 'Pérdida comprobada', 2)
        filas = self.ejecutar_sql_de_prueba('SELECT * FROM solicitud_ampliacion ORDER BY id_solicitud')
        self.assertEqual([(fila['id_solicitud'], fila['estado']) for fila in filas], [
            (solicitudes[0], 'RECHAZADA'), (solicitudes[1], 'PENDIENTE'),
        ])
        self.assertIn('pérdida', filas[0]['observacion_resolucion'])
        self.assertEqual(filas[0]['dni_resolucion'], '10000002')
        self.assertEqual(self.ejecutar_sql_de_prueba('''SELECT datos->>'$.id_detalle' AS detalle FROM historial_estado
            WHERE estado_nuevo='SOLICITUD_RECHAZADA' '''), [dict(detalle=str(afectados[0]))])
        with self.assertRaises(Conflicto):
            ampliaciones.aprobar_solicitud_ampliacion(solicitudes[0], {}, 2)

        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='PERDIDO' WHERE id_bien=2")
        self.assertEqual(ampliaciones.rechazar_solicitudes_improcedentes(), 1)
        self.assertEqual(ampliaciones.rechazar_solicitudes_improcedentes(), 0)
        fila = self.ejecutar_sql_de_prueba('SELECT * FROM solicitud_ampliacion WHERE id_solicitud=%s', (solicitudes[1],))[0]
        self.assertEqual((fila['estado'], fila['dni_resolucion']), ('RECHAZADA', None))
        self.assertIn('pérdida', fila['observacion_resolucion'])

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

    def test_consultar_solicitudes_no_resuelve_vencimientos(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)
        ampliaciones.solicitar_ampliacion(
            prestamo, detalle['id_detalle'], dict(cantidad='1', unidad='DIAS', motivo='Tesis'), 3,
        )
        self.ejecutar_sql_de_prueba('UPDATE detalle_prestamo SET fecha_limite_devolucion=UTC_TIMESTAMP()')
        resultado = ampliaciones.consultar_solicitudes_ampliacion(estado=None, prestamo=prestamo)
        self.assertEqual(len(resultado), 1)
        self.assertEqual(resultado[0]['estado'], 'PENDIENTE')
        self.assertEqual(ampliaciones.rechazar_solicitudes_improcedentes(), 1)
        resultado = ampliaciones.consultar_solicitudes_ampliacion(estado=None, prestamo=prestamo)
        self.assertEqual((resultado[0]['estado'], resultado[0]['dni_resolucion']), ('RECHAZADA', None))

    def test_inicio_cuenta_mas_solicitudes_pendientes_que_el_listado(self):
        prestamo = self.registrar_prestamo_de_prueba()
        with self.conexion.abrir_sesion(guardar_cambios=True) as cur:
            cur.executemany(
                "INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,identificador_sistema,estado) VALUES (%s,1,%s,%s,'PRESTADO')",
                [(bien, f'LAP-{bien}', f'SR-TEST-{bien}') for bien in range(10, 248)],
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
                self.assertEqual('238 solicitudes de ampliación' in respuesta.get_data(as_text=True), usuario != 'lucia')
        self.assertEqual(len(self.servicios['ampliaciones'].consultar_solicitudes_ampliacion()), 200)
        self.assertEqual(self.ejecutar_sql_de_prueba("SELECT COUNT(*) total FROM solicitud_ampliacion WHERE estado='RECHAZADA'"),
                         [dict(total=0)])
        self.assertEqual(self.servicios['ampliaciones'].rechazar_solicitudes_improcedentes(), 1)
        self.assertEqual(self.ejecutar_sql_de_prueba("SELECT COUNT(*) total FROM solicitud_ampliacion WHERE estado='RECHAZADA'"),
                         [dict(total=1)])

    @patch('app.procesar_revision_de_vencimientos')
    def test_procesador_respeta_el_bloqueo_de_otra_conexion(self, revisar):
        detener = Mock()
        detener.is_set.side_effect = [False, True]
        with self.conexion.abrir_sesion() as cur:
            cur.execute("SELECT GET_LOCK(SHA2(CONCAT(DATABASE(), ':vencimientos'), 256), 0) AS obtenido")
            self.assertEqual(cur.fetchone()['obtenido'], 1)
            procesar_vencimientos(self.servicios, self.conexion, detener, intervalo=0)
            revisar.assert_not_called()
        detener.is_set.side_effect = [False, True]
        procesar_vencimientos(self.servicios, self.conexion, detener, intervalo=0)
        revisar.assert_called_once()

    def test_ampliacion_directa_espera_la_resolucion_de_la_solicitud(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([2])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)
        solicitud = ampliaciones.solicitar_ampliacion(
            prestamo, detalle['id_detalle'], dict(cantidad='1', unidad='DIAS', motivo='Tesis'), 3,
        )
        datos = dict(
            cantidad='1', unidad='DIAS', fecha_limite_anterior=detalle['fecha_limite_devolucion'].isoformat(),
        )
        for operacion in (ampliaciones.previsualizar_ampliacion_prestamo, ampliaciones.ampliar_prestamo):
            with self.assertRaisesRegex(Conflicto, 'solicitud de ampliación pendiente'):
                operacion(prestamo, detalle['id_detalle'], datos, 2)
        self.assertEqual(self.ejecutar_sql_de_prueba(
            'SELECT estado,dni_resolucion FROM solicitud_ampliacion WHERE id_solicitud=%s', (solicitud,),
        ), [dict(estado='PENDIENTE', dni_resolucion=None)])
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)['fecha_limite_devolucion'],
                         detalle['fecha_limite_devolucion'])
        ampliaciones.rechazar_solicitud_ampliacion(solicitud, {'observacion': 'Duración solicitada no autorizada.'}, 2)
        nueva = ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], datos, 2)
        self.assertGreater(nueva, detalle['fecha_limite_devolucion'])

    def test_solicitud_y_ampliacion_directa_simultaneas_no_se_conceden_juntas(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba()
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        datos = dict(cantidad='1', unidad='DIAS', motivo='Práctica',
                     fecha_limite_anterior=detalle['fecha_limite_devolucion'].isoformat())
        barrera = Barrier(2)

        def ejecutar(par):
            operacion, operador = par
            barrera.wait(timeout=10)
            return capturar_resultado_o_excepcion(operacion, prestamo, detalle['id_detalle'], datos, operador)

        with ThreadPoolExecutor(max_workers=2) as hilos:
            resultados = list(hilos.map(ejecutar, [
                (ampliaciones.solicitar_ampliacion, 3), (ampliaciones.ampliar_prestamo, 2),
            ]))
        self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1)
        self.assertIsInstance(next(error for estado, error in resultados if estado == 'error'), Conflicto)
        actual = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        solicitudes = self.ejecutar_sql_de_prueba('SELECT estado FROM solicitud_ampliacion')
        if resultados[0][0] == 'ok':
            self.assertEqual(solicitudes, [{'estado': 'PENDIENTE'}])
            self.assertEqual(actual['fecha_limite_devolucion'], detalle['fecha_limite_devolucion'])
        else:
            self.assertEqual(solicitudes, [])
            self.assertGreater(actual['fecha_limite_devolucion'], detalle['fecha_limite_devolucion'])

    def test_operadores_participantes_pueden_solicitar_como_titular_pero_no_resolver(self):
        self.ejecutar_sql_de_prueba(
            "INSERT INTO estudiante(dni,cui) VALUES('10000001','10000001'),('10000002','10000002')",
        )
        self.ejecutar_sql_de_prueba("UPDATE usuario_sistema SET rol='ENCARGADO_PRESTAMOS' WHERE id_usuario=4")
        prestamo = self.registrar_prestamo_de_prueba([1], '10000001', ('10000002',), actor=4)
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        ficha = f'/prestamos/{prestamo}'
        operacion = f'{ficha}/detalles/{detalle["id_detalle"]}'
        datos = dict(cantidad='1', unidad='DIAS', motivo='Práctica',
                     fecha_limite_anterior=detalle['fecha_limite_devolucion'].isoformat())
        app = self.crear_aplicacion_de_prueba()
        solicitante, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'admin')
        participante, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'encargado')
        ajeno, _ = self.enviar_formulario_de_inicio_de_sesion(app, 'diego')

        def enviar(cliente, ruta, **valores):
            with cliente.session_transaction() as sesion:
                csrf = sesion['csrf']
            return cliente.post(ruta, data=dict(valores, csrf_token=csrf))

        self.assertIn('data-abrir-dialogo="solicitud-bien-', solicitante.get(ficha).get_data(as_text=True))
        self.assertNotIn('data-abrir-dialogo="solicitud-bien-', participante.get(ficha).get_data(as_text=True))
        for cliente in (solicitante, participante):
            previa = cliente.get(operacion + '/ampliacion-previa', query_string=datos)
            self.assertEqual(previa.status_code, 403)
            self.assertIn('Otro operador', previa.json['error'])
            self.assertEqual(enviar(cliente, operacion + '/ampliar', **datos).status_code, 403)
        self.assertEqual(enviar(participante, operacion + '/solicitar-ampliacion', **datos).status_code, 403)
        self.assertEqual(enviar(solicitante, operacion + '/solicitar-ampliacion', **datos).status_code, 302)
        solicitud = self.ejecutar_sql_de_prueba('SELECT id_solicitud FROM solicitud_ampliacion')[0]['id_solicitud']
        resolucion = f'/ampliaciones/solicitudes/{solicitud}'
        for cliente in (solicitante, participante):
            self.assertNotIn(resolucion + '/aprobar', cliente.get('/ampliaciones/solicitudes').get_data(as_text=True))
            self.assertNotIn(resolucion + '/aprobar', cliente.get(ficha).get_data(as_text=True))
            self.assertEqual(enviar(cliente, resolucion + '/aprobar').status_code, 403)
            self.assertEqual(enviar(cliente, resolucion + '/rechazar', observacion='Motivo').status_code, 403)
        self.assertIn(resolucion + '/aprobar', ajeno.get('/ampliaciones/solicitudes').get_data(as_text=True))
        self.assertNotIn(operacion + '/ampliar', ajeno.get(ficha).get_data(as_text=True))
        self.assertEqual(enviar(ajeno, resolucion + '/aprobar').status_code, 302)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM solicitud_ampliacion'), [dict(estado='APROBADA')])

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
                prestamo.detalles[0].calcular_nueva_fecha_limite_devolucion(1, 'DIAS', limite, ahora, politica, None)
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
                recursos=[(1, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
                acepta_condiciones=True,
            ), 3)

        def entregar():
            barrera.wait()
            return capturar_resultado_o_excepcion(self.registrar_prestamo_de_prueba, [1])

        with ThreadPoolExecutor(max_workers=2) as hilos:
            tareas = [hilos.submit(reservar), hilos.submit(entregar)]
            resultados = [tarea.result() for tarea in tareas]
        self.assertEqual(sum(estado == 'ok' for estado, _ in resultados), 1, resultados)
        self.assertIsInstance(next(valor for estado, valor in resultados if estado == 'error'), Conflicto)
        cupo = self.servicios['prestamos'].consultar_cupo_persona('20000001')
        self.assertEqual(cupo.pendientes + cupo.reservas, 1)


    def test_historial_de_ampliaciones_muestra_solo_el_bien_afectado(self):
        ampliaciones = self.servicios['ampliaciones']
        reportes = self.servicios['reportes']
        prestamo = self.registrar_prestamo_de_prueba([1, 2, 3])
        directa, solicitada = (self.consultar_detalle_por_prestamo_y_bien(prestamo, bien) for bien in (1, 2))
        datos = dict(cantidad='1', unidad='DIAS', motivo='Proyecto')
        limite_directo = directa['fecha_limite_devolucion']
        nueva_fecha = ampliaciones.ampliar_prestamo(
            prestamo, directa['id_detalle'], dict(datos, fecha_limite_anterior=limite_directo.isoformat()), 2,
        )
        solicitud = ampliaciones.solicitar_ampliacion(prestamo, solicitada['id_detalle'], datos, 3)
        nueva_solicitada = ampliaciones.aprobar_solicitud_ampliacion(solicitud, {}, 2)
        historial = reportes.consultar_reporte_filtrado(dict(tipo='historial_bien', codigo_inventario='LAP-1'))
        entrega = next(fila for fila in historial['filas'] if fila['evento'] == 'Entrega del bien')
        original_lima = (limite_directo - timedelta(hours=5)).strftime('%d/%m/%Y %H:%M')
        self.assertIn(f'Fecha límite de devolución original: {original_lima}', entrega['observacion'])
        self.assertEqual(historial['prestamos'][0]['fecha_limite_devolucion'], nueva_fecha)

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
            prestamo, [Devolucion(id_detalle=detalles[0], condicion='BUENO')], 2,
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
            bienes=[1, 2], dni_persona='20000001', acepta_condiciones=True,
            observaciones_por_bien={1: 'Marca superficial junto a la tapa', 2: 'Etiqueta anterior en la base'},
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
        devoluciones = [Devolucion(id_detalle=detalle, condicion='BUENO')]
        prestamos.registrar_devolucion(prestamo, devoluciones, 2)
        estado = self.ejecutar_sql_de_prueba('SELECT estado FROM prestamo WHERE id_prestamo=%s', (prestamo,))[0]['estado']
        self.assertEqual(estado, 'PARCIALMENTE_DEVUELTO')
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 2)['fecha_devolucion'])
        primera = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion']
        with self.assertRaises(ValueError):
            prestamos.registrar_devolucion(prestamo, devoluciones, 2)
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
        self.ejecutar_sql_de_prueba("INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,identificador_sistema) VALUES(4,1,'LAP-4','SR-TEST-4')")

    def test_integrante_acumula_cupo_entre_grupos_y_libera_al_devolver(self):
        self._preparar_prueba_cupo_grupal()
        prestamos = self.servicios['prestamos']
        participante = '20000002'
        primero = self.registrar_prestamo_de_prueba([1, 2], '20000001', [participante])
        self.assertEqual(prestamos.consultar_cupo_persona('20000001').pendientes, 2)
        self.registrar_prestamo_de_prueba([3], '20000003', [participante])
        self.assertEqual(prestamos.consultar_cupo_persona(participante).pendientes, 3)
        with self.assertRaisesRegex(Conflicto, 'Diego Prueba tiene 3 bienes pendientes'):
            self.registrar_prestamo_de_prueba([4], '20000003', [participante])
        with self.assertRaises(Conflicto):
            self.registrar_prestamo_de_prueba([4], participante)

        detalle = self.consultar_detalle_por_prestamo_y_bien(primero, 1)['id_detalle']
        prestamos.registrar_devolucion(primero, [Devolucion(id_detalle=detalle, condicion='BUENO')], 2)
        self.assertEqual(prestamos.consultar_cupo_persona('20000001').pendientes, 1)
        self.assertEqual(prestamos.consultar_cupo_persona(participante).pendientes, 2)
        self.assertTrue(self.registrar_prestamo_de_prueba([4], participante))

    def test_entregas_simultaneas_comparten_el_cupo_del_integrante(self):
        self._preparar_prueba_cupo_grupal()
        participante = '20000002'
        self.registrar_prestamo_de_prueba([1, 2], '20000001', [participante])
        inicio = Barrier(2)

        def registrar_prestamo_grupal_en_simultaneo(datos):
            bien, responsable, actor = datos
            inicio.wait(timeout=5)
            return capturar_resultado_o_excepcion(self.registrar_prestamo_de_prueba, [bien], responsable, [participante], actor)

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
        datos = dict(
            recursos=[(1, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True,
        )
        reserva = reservas.registrar_reserva(datos, 3)
        with self.assertRaisesRegex(Conflicto, 'reservas activas'):
            reservas.registrar_reserva(dict(datos, recursos=[(2, 1)]), 3)
        with self.assertRaisesRegex(Conflicto, 'reservas activas'):
            self.registrar_prestamo_de_prueba([1])
        with self.assertRaisesRegex(Conflicto, 'después de su plazo'):
            reservas.cambiar_estado_reserva(reserva, 'expirar', {'motivo': 'Todavía en plazo'}, 2)
        self.ejecutar_sql_de_prueba('UPDATE reserva SET fecha_requerida=UTC_TIMESTAMP()-INTERVAL 1 SECOND WHERE id_reserva=%s', (reserva,))
        self.ejecutar_sql_de_prueba("UPDATE bien_material SET estado='MANTENIMIENTO' WHERE id_bien IN (2,3)")
        with self.assertRaisesRegex(Conflicto, 'Atiende primero'):
            self.registrar_prestamo_de_prueba([1], '20000002')
        reservas.cambiar_estado_reserva(reserva, 'preparar', {}, 2)
        prestamo = reservas.cambiar_estado_reserva(reserva, 'entregar', {'acepta_condiciones': True}, 2)
        self.assertEqual(reservas.consultar_reserva(reserva, '20000001')['estado'], 'ATENDIDA')
        self.assertIsNotNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1))

    def test_entrega_directa_respeta_las_unidades_de_reserva_solo_en_turno(self):
        reservas, prestamos = self.servicios['reservas'], self.servicios['prestamos']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        reserva = reservas.registrar_reserva(dict(
            recursos=[(1, 2)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True,
        ), 4)

        prestamo = self.registrar_prestamo_de_prueba([1, 2])
        detalles = [self.consultar_detalle_por_prestamo_y_bien(prestamo, bien)['id_detalle'] for bien in (1, 2)]
        prestamos.registrar_devolucion(prestamo, [Devolucion(id_detalle=d, condicion='BUENO') for d in detalles], 2)

        self.ejecutar_sql_de_prueba(
            'UPDATE reserva SET fecha_requerida=UTC_TIMESTAMP()-INTERVAL 1 SECOND WHERE id_reserva=%s', (reserva,),
        )
        with self.assertRaisesRegex(Conflicto, 'Atiende primero'):
            self.registrar_prestamo_de_prueba([1, 2])
        prestamo = self.registrar_prestamo_de_prueba([1])
        self.assertIsNotNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1))

    def test_entrega_de_reserva_conserva_las_observaciones_extensas(self):
        reservas = self.servicios['reservas']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        for longitud in (198, 199):
            with self.subTest(longitud=longitud):
                nota = 'á' * longitud
                reserva = reservas.registrar_reserva(dict(
                    recursos=[(1, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
                    acepta_condiciones=True, observaciones=nota,
                ), 3)
                reservas.cambiar_estado_reserva(reserva, 'preparar', {}, 2)
                prestamo = reservas.cambiar_estado_reserva(reserva, 'entregar', dict(acepta_condiciones=True), 2)
                atendida = reservas.consultar_reserva(reserva, '20000001')
                self.assertEqual(atendida['id_prestamo_ref'], prestamo)
                self.assertEqual((atendida['estado'], atendida['bienes'][0]['estado_bien']), ('ATENDIDA', 'PRESTADO'))
                ficha = self.servicios['prestamos'].consultar_prestamo(prestamo, '20000001')
                self.assertEqual(ficha['observaciones'], nota)

    def test_entrega_anticipada_de_reserva_preparada_dentro_del_horario(self):
        reservas = self.servicios['reservas']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        reserva = reservas.registrar_reserva(dict(
            recursos=[(1, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True,
        ), 3)

        with self.assertRaisesRegex(Conflicto, 'El estado de la reserva'):
            reservas.cambiar_estado_reserva(reserva, 'entregar', {'acepta_condiciones': True}, 2)
        reservas.cambiar_estado_reserva(reserva, 'preparar', {}, 2)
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
            reservas.cambiar_estado_reserva(reserva, 'entregar', {'acepta_condiciones': True}, 2)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT id_prestamo FROM prestamo'), [])
        self.assertEqual(reservas.consultar_reserva(reserva, '20000001')['estado'], 'LISTA_PARA_RETIRO')

        self.ejecutar_sql_de_prueba('UPDATE configuracion_general SET dias_atencion=127')
        prestamo = reservas.cambiar_estado_reserva(reserva, 'entregar', {'acepta_condiciones': True}, 2)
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
                          tipo_reserva='GRUPAL', participantes='20000002', **solicitud)
        self.assertEqual(registro.status_code, 302)
        ruta = registro.location
        identificador = int(ruta.rsplit('/', 1)[1])
        reservas = self.servicios['reservas']
        prestamos = self.servicios['prestamos']
        for documento in ('20000001', '20000002'):
            self.assertEqual(prestamos.consultar_cupo_persona(documento).reservas, 3)
            self.assertEqual([r['id_reserva'] for r in reservas.consultar_reservas(documento)], [identificador])
        self.assertIn(b'Bienes solicitados', diego.get(ruta).data)
        self.assertEqual(enviar(diego, ruta + '/cancelar').status_code, 403)
        with self.assertRaisesRegex(Conflicto, 'Diego Prueba'):
            reservas.registrar_reserva(dict(
                recursos=[(3, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(solicitud['fecha_requerida']),
                acepta_condiciones=True,
            ), 4)

        self.assertEqual(enviar(encargado, ruta + '/preparar').status_code, 409)
        sin_preparar = reservas.consultar_reserva(identificador, '20000001')
        self.assertTrue(all(b['id_bien'] is None for b in sin_preparar['bienes']))
        self.assertEqual(self.ejecutar_sql_de_prueba("SELECT id_bien FROM bien_material WHERE estado='RESERVADO'"), [])
        self.ejecutar_sql_de_prueba(
            "INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,identificador_sistema) VALUES(4,2,'PROY-1','SR-TEST-4')"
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
            cupo = prestamos.consultar_cupo_persona(documento)
            self.assertEqual((cupo.pendientes, cupo.reservas), (3, 0))
        self.assertEqual(reservas.consultar_reserva(identificador, '20000002')['estado'], 'ATENDIDA')
        historial = self.servicios['reportes'].consultar_reporte_filtrado(
            dict(tipo='historial_bien', codigo_inventario='PROY-1'),
        )
        self.assertEqual([r['id_reserva'] for r in historial['reservas']], [identificador])
        self.assertTrue(any(h['estado_nuevo'] == 'ATENDIDA' for h in historial['historial_reservas']))
        aperturas = [h for h in historial['filas'] if h['evento'] == 'Reserva registrada']
        self.assertEqual([h['dni_registrador'] for h in aperturas], ['20000001'])
        filtro = dict(tipo='reservas', q='20000002')
        filas = self.servicios['reportes'].consultar_reporte_filtrado(filtro)['filas']
        self.assertEqual([fila['id_reserva'] for fila in filas], [identificador] * 3)
        self.ejecutar_sql_de_prueba('''DELETE FROM historial_estado
            WHERE entidad='RESERVA' AND id_entidad=%s AND estado_anterior IS NULL''', (identificador,))
        historico = self.servicios['reportes'].consultar_reporte_filtrado(
            dict(tipo='historial_bien', codigo_inventario='PROY-1'),
        )
        aperturas = [h for h in historico['filas'] if h['evento'] == 'Reserva registrada']
        self.assertEqual([h['registrado_por'] for h in aperturas], ['No registrado'])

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
                recursos=[(recurso, 2)], tipo_reserva='GRUPAL', participantes=['20000002'],
                fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'), acepta_condiciones=True,
            ), actor)

        with ThreadPoolExecutor(max_workers=2) as ejecutor:
            resultados = list(ejecutor.map(reservar, (1, 2), (3, 5)))
        aceptadas = [valor for estado, valor in resultados if estado == 'ok']
        rechazadas = [valor for estado, valor in resultados if estado == 'error']
        self.assertEqual(len(aceptadas), 1, resultados)
        self.assertEqual(len(rechazadas), 1, resultados)
        self.assertIsInstance(rechazadas[0], Conflicto)
        self.assertIn('Diego Prueba', str(rechazadas[0]))
        self.assertEqual(self.servicios['prestamos'].consultar_cupo_persona('20000002').reservas, 2)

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
                recursos=[(recurso, 2)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
                acepta_condiciones=True,
            ), actor)

        with ThreadPoolExecutor(max_workers=2) as ejecutor:
            identificadores = list(ejecutor.map(reservar, (1, 2), (3, 4)))
        self.assertEqual(len(set(identificadores)), 2)

    def test_reserva_usa_politicas_por_recurso_y_conserva_indicador_historico_de_salida(self):
        self.ejecutar_sql_de_prueba("UPDATE politica_prestamo SET permite_salida=FALSE WHERE id_politica=1")
        self.ejecutar_sql_de_prueba("INSERT INTO categoria_recurso(id_categoria,nombre) VALUES(2,'Audio')")
        self.ejecutar_sql_de_prueba("INSERT INTO recurso(id_recurso,id_categoria,nombre) VALUES(2,2,'Micrófono')")
        self.ejecutar_sql_de_prueba("INSERT INTO politica_prestamo(id_politica,tipo_persona,id_categoria,plazo_maximo,unidad_plazo,permite_salida) VALUES(2,'ESTUDIANTE',2,5,'DIAS',TRUE)")
        self.ejecutar_sql_de_prueba("INSERT INTO bien_material(id_bien,id_recurso,codigo_inventario,identificador_sistema) VALUES(4,2,'MIC-4','SR-MIC-4')")
        reservas = self.servicios['reservas']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        nota = 'ñ' * 220
        identificador = reservas.registrar_reserva(dict(
            recursos=[(1, 1), (2, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True, salida_solicitada=True, observaciones=nota,
        ), 3)
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT salida_solicitada FROM reserva WHERE id_reserva=%s',(identificador,))[0]['salida_solicitada'],0)
        # Un dato histórico de salida no impide atender una reserva con políticas mixtas.
        self.ejecutar_sql_de_prueba('UPDATE reserva SET salida_solicitada=TRUE WHERE id_reserva=%s',(identificador,))
        reservas.cambiar_estado_reserva(identificador, 'preparar', {}, 2)
        prestamo = reservas.cambiar_estado_reserva(identificador, 'entregar', dict(acepta_condiciones=True), 2)
        self.assertIsNotNone(prestamo)
        detalle = reservas.consultar_reserva(identificador, '20000001')
        self.assertEqual(detalle['salida_solicitada'],1)
        self.assertEqual({b['permite_salida_aplicada'] for b in detalle['bienes']},{0,1})
        self.assertTrue(all(b['identificador_sistema'] for b in detalle['bienes']))
        self.assertEqual(detalle['id_prestamo_ref'], prestamo)
        ficha = self.servicios['prestamos'].consultar_prestamo(prestamo, '20000001')
        self.assertEqual(ficha['observaciones'], nota)

    def test_reserva_individual_de_varios_bienes_libera_todo_al_expirar(self):
        reservas = self.servicios['reservas']
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        identificador = reservas.registrar_reserva(dict(
            recursos=[(1, 2)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True,
        ), 3)
        siguiente = reservas.registrar_reserva(dict(
            recursos=[(1, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True,
        ), 4)
        self.assertEqual({r['id_reserva']: r['posicion'] for r in reservas.consultar_reservas()},
                         {identificador: 1, siguiente: 2})
        reservas.cambiar_estado_reserva(identificador, 'preparar', {}, 2)
        self.ejecutar_sql_de_prueba('''UPDATE reserva SET fecha_limite_vencimiento=UTC_TIMESTAMP()-INTERVAL 1 SECOND
            WHERE id_reserva=%s''', (identificador,))
        self.assertEqual(reservas.procesar_reservas_vencidas(), 1)
        detalle = reservas.consultar_reserva(identificador, '20000001')
        self.assertEqual(detalle['estado'], 'EXPIRADA')
        self.assertEqual([b['estado_bien'] for b in detalle['bienes']], ['DISPONIBLE', 'DISPONIBLE'])
        self.assertEqual(self.servicios['prestamos'].consultar_cupo_persona('20000001').reservas, 0)

    def test_ampliacion_unica_y_reserva_sin_ejemplar(self):
        ampliaciones = self.servicios['ampliaciones']
        prestamo = self.registrar_prestamo_de_prueba([1, 2, 3])
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)
        datos = dict(cantidad=1, unidad='DIAS', fecha_limite_anterior=detalle['fecha_limite_devolucion'].isoformat())
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        reservas = self.servicios['reservas']
        reserva = reservas.registrar_reserva(dict(
            recursos=[(1, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True,
        ), 4)
        with self.assertRaisesRegex(Conflicto, 'reservas vigentes'):
            ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], datos, 2)
        reservas.cambiar_estado_reserva(reserva, 'cancelar', {}, 4)
        nuevo = ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], datos, 2)
        with self.assertRaisesRegex(Conflicto, 'única ampliación'):
            ampliaciones.ampliar_prestamo(prestamo, detalle['id_detalle'], dict(datos, fecha_limite_anterior=nuevo.isoformat()), 2)

    def test_operacion_propia_necesita_autorizacion_distinta_para_cada_accion(self):
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES('10000002','10000002')")
        servicio = self.servicios['prestamos']
        with self.assertRaisesRegex(Conflicto, 'otro administrador'):
            self.registrar_prestamo_de_prueba([1], '10000002')
        permiso = servicio.autorizar_operacion_propia(dict(dni_operador='10000002', accion='ENTREGA', motivo='Préstamo autorizado del bien LAP-1.'), 1)
        prestamo = self.registrar_prestamo_de_prueba([1], '10000002', autorizacion=permiso)
        with self.assertRaisesRegex(Conflicto, 'ya se usó'):
            self.registrar_prestamo_de_prueba([2], '10000002', autorizacion=permiso)
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_detalle']
        devoluciones = [Devolucion(id_detalle=detalle, condicion='BUENO')]
        with self.assertRaisesRegex(Conflicto, 'no corresponde'):
            servicio.registrar_devolucion(prestamo, devoluciones, 2, autorizacion=permiso)
        recepcion = servicio.autorizar_operacion_propia(dict(dni_operador='10000002', accion='DEVOLUCION', id_prestamo=prestamo, motivo='Recepción autorizada del bien LAP-1.'), 1)
        servicio.registrar_devolucion(prestamo, devoluciones, 2, autorizacion=recepcion)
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
                     nombres='Lucía Elena',
                     codigo_docente='DOC-001', departamento_academico='Informática',
                     facultad='Ingeniería', escuela_profesional='Computación', motivo_cambio_tipo='Nombramiento')
        servicio.editar_persona(persona.dni, datos, 1)
        nueva, _ = servicio.consultar_persona(persona.dni)
        self.assertEqual(nueva.tipo, 'DOCENTE')
        self.assertEqual(nueva.nombres, 'Lucía Elena')
        self.assertEqual(nueva.codigo_docente, 'DOC-001')
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni FROM estudiante WHERE dni=%s', (persona.dni,)), [])
        self.assertEqual(servicio.consultar_cambios_tipo_persona(persona.dni)[0]['motivo'], 'Nombramiento')
        historial = self.ejecutar_sql_de_prueba('''SELECT datos->>'$.datos_institucionales.cui' AS cui
            FROM historial_estado WHERE entidad='TIPO_PERSONA' AND dni_objetivo=%s''', (persona.dni,))[0]
        self.assertEqual(historial['cui'], '20000001')
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT dni_persona FROM usuario_sistema WHERE id_usuario=3')[0]['dni_persona'], persona.dni)
        self.assertEqual(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_politica'], 1)

    def test_cambiar_dni_preserva_reservas_grupales_cupo_y_referencias_historicas(self):
        personas, reservas = self.servicios['personas'], self.servicios['reservas']
        anterior, nuevo = '20000002', '20009002'
        self.ejecutar_sql_de_prueba('''INSERT INTO persona (dni,nombres,apellidos,estado,correo)
            VALUES ('20000003','Tercer','Integrante','ACTIVA','participante@example.org')''')
        self.ejecutar_sql_de_prueba("INSERT INTO estudiante(dni,cui) VALUES ('20000003','20000003')")
        manana = (datetime.now(LIMA).date() + timedelta(days=1)).isoformat()
        datos = dict(
            recursos=[(1, 1)], fecha_requerida=convertir_fecha_local_de_lima_a_utc(f'{manana}T10:00'),
            acepta_condiciones=True, tipo_reserva='GRUPAL', participantes=['20000003', anterior],
        )
        cancelada = reservas.registrar_reserva(datos, 3)
        reservas.cambiar_estado_reserva(cancelada, 'cancelar', {}, 3)
        atendida = reservas.registrar_reserva(datos, 3)
        reservas.cambiar_estado_reserva(atendida, 'preparar', {}, 2)
        prestamo = reservas.cambiar_estado_reserva(atendida, 'entregar', dict(acepta_condiciones=True), 2)
        vigente = reservas.registrar_reserva(datos, 3)
        persona, version = personas.consultar_persona(anterior)
        cambio = dict(persona.a_diccionario(), dni=nuevo, version=version)
        cupo_anterior = self.servicios['prestamos'].consultar_cupo_persona(anterior)
        ejecutar_sql = RepositorioPersonaSQL.ejecutar_escritura_sql

        def fallar_tras_guardar_reservas(repositorio, sql, parametros=()):
            resultado = ejecutar_sql(repositorio, sql, parametros)
            if sql.startswith('UPDATE reserva'):
                raise Conflicto('Fallo de prueba al cambiar el DNI.')
            return resultado

        with patch.object(RepositorioPersonaSQL, 'ejecutar_escritura_sql', fallar_tras_guardar_reservas):
            with self.assertRaisesRegex(Conflicto, 'Fallo de prueba'):
                personas.editar_persona(anterior, cambio, 1)
        self.assertEqual(personas.consultar_persona(anterior)[0].dni, anterior)
        self.assertEqual(reservas.consultar_reserva(vigente, anterior)['participantes'], ['20000003', anterior])
        self.assertEqual(reservas.consultar_reservas(nuevo), [])

        personas.editar_persona(anterior, cambio, 1)
        self.assertEqual(reservas.consultar_reservas(anterior), [])
        self.assertEqual({r['id_reserva'] for r in reservas.consultar_reservas(nuevo)}, {cancelada, atendida, vigente})
        self.assertEqual([reservas.consultar_reserva(r, nuevo)['estado'] for r in (cancelada, atendida, vigente)],
                         ['CANCELADA', 'ATENDIDA', 'EN_ESPERA'])
        self.assertEqual(reservas.consultar_reserva(vigente, nuevo)['participantes'], ['20000003', nuevo])
        self.assertEqual(self.ejecutar_sql_de_prueba('''SELECT dni_persona FROM participante_prestamo
            WHERE id_prestamo=%s ORDER BY dni_persona''', (prestamo,)), [dict(dni_persona='20000003'), dict(dni_persona=nuevo)])
        cupo_actual = self.servicios['prestamos'].consultar_cupo_persona(nuevo)
        self.assertEqual((cupo_actual.pendientes, cupo_actual.reservas),
                         (cupo_anterior.pendientes, cupo_anterior.reservas))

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
        devoluciones = [
            Devolucion(
                id_detalle=detalle, condicion='DANADO', observacion='Se anotó el daño observado.',
                evaluacion_danio=evaluacion,
            )
            for detalle, evaluacion in zip(detalles, ('NO_ATRIBUIBLE', 'ATRIBUIBLE'))
        ]
        prestamos.registrar_devolucion(prestamo, devoluciones, 2, autorizacion=recepcion)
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
            causa='DANIO', gravedad='GRAVE', motivo='Revisión independiente.', confirma_danio_atribuible=True,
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
        devoluciones = [Devolucion(
            id_detalle=detalle, condicion='BUENO', observacion='Observación de la recepción original.',
        )]
        servicio.registrar_discrepancia_devolucion(prestamo, detalle, 'Se presentó LAP-2.', 2)
        self.ejecutar_sql_de_prueba("""INSERT INTO historial_estado
            (entidad,id_entidad,estado_anterior,estado_nuevo,fecha,observacion)
            VALUES('PRESTAMO',%s,'ACTIVO','ACTIVO',UTC_TIMESTAMP(),%s)""",
            (prestamo, f'Discrepancia en detalle #{detalle}: Registro anterior.'))
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])
        # La devolución ya no pide repetir el código de inventario mostrado en la fila.
        servicio.registrar_devolucion(prestamo, devoluciones, 2)
        fecha_original = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion']
        ficha = servicio.consultar_prestamo(prestamo, '10000001', True)
        self.assertTrue(next(d for d in ficha['detalles'] if d['id_detalle'] == detalle)['puede_rectificar'])
        listado = next(p for p in servicio.consultar_prestamos({}) if p['id_prestamo'] == prestamo)
        self.assertEqual((listado['pendientes'], listado['devueltos']), (1, 1))
        evento = self.ejecutar_sql_de_prueba('''SELECT id_historial_estado,datos FROM historial_estado
            WHERE entidad='BIEN_MATERIAL' AND id_entidad=1 ORDER BY id_historial_estado DESC LIMIT 1''')[0]
        self.assertEqual(json.loads(evento['datos']), dict(evento='DEVOLUCION', id_prestamo=prestamo,
                                                          id_detalle=detalle, fecha_devolucion=fecha_original.isoformat()))
        self.ejecutar_sql_de_prueba('UPDATE historial_estado SET observacion=%s WHERE id_historial_estado=%s',
                                  ('Nota de recepción editada.', evento['id_historial_estado']))
        with self.assertRaises(PermissionError):
            servicio.rectificar_devolucion(prestamo, detalle, 'Registro accidental', 2)
        servicio.rectificar_devolucion(prestamo, detalle, 'Registro accidental', 1)
        self.assertFalse(next(d for d in servicio.consultar_prestamo(prestamo, '10000001', True)['detalles']
                              if d['id_detalle'] == detalle)['puede_rectificar'])
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM bien_material WHERE id_bien=1')[0]['estado'], 'PRESTADO')
        registro = self.ejecutar_sql_de_prueba('''SELECT dni_objetivo,datos->>'$.condicion_original' AS condicion,
            datos->>'$.id_movimiento_original' AS movimiento,
            datos->>'$.fecha_devolucion_original' AS fecha FROM historial_estado
            WHERE entidad='RECTIFICACION_DEVOLUCION' AND id_entidad=%s''', (detalle,))[0]
        self.assertEqual((registro['dni_objetivo'], registro['condicion']), ('10000002', 'BUENO'))
        self.assertIsNotNone(registro['fecha'])
        self.assertEqual(registro['movimiento'], str(evento['id_historial_estado']))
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

        # Without structured identity, the observation cannot authorize rectification.
        servicio.registrar_devolucion(prestamo, devoluciones, 2)
        self.ejecutar_sql_de_prueba("UPDATE historial_estado SET datos=NULL WHERE entidad='BIEN_MATERIAL' "
                                  'AND id_entidad=1 ORDER BY id_historial_estado DESC LIMIT 1')
        with self.assertRaises(Conflicto):
            servicio.rectificar_devolucion(prestamo, detalle, 'Registro sin identidad', 1)
        self.assertFalse(next(d for d in servicio.consultar_prestamo(prestamo, '10000001', True)['detalles']
                              if d['id_detalle'] == detalle)['puede_rectificar'])
        self.assertIsNotNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])

    def test_devolucion_revierte_el_detalle_si_el_estado_del_bien_no_coincide(self):
        prestamo = self.registrar_prestamo_de_prueba()
        detalle = self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['id_detalle']
        guardar = RepositorioPrestamoSQL.guardar_devolucion

        def guardar_con_otro_estado(repo, devuelto, estado, evaluacion):
            repo.ejecutar_escritura_sql("UPDATE bien_material SET estado='MANTENIMIENTO' WHERE id_bien=%s",
                                       (devuelto.id_bien,))
            return guardar(repo, devuelto, estado, evaluacion)

        with patch.object(RepositorioPrestamoSQL, 'guardar_devolucion', autospec=True, side_effect=guardar_con_otro_estado):
            with self.assertRaisesRegex(Conflicto, 'estado del bien cambió'):
                self.servicios['prestamos'].registrar_devolucion(
                    prestamo, [Devolucion(id_detalle=detalle, condicion='BUENO')], 2,
                )
        self.assertIsNone(self.consultar_detalle_por_prestamo_y_bien(prestamo, 1)['fecha_devolucion'])
        self.assertEqual(self.ejecutar_sql_de_prueba('SELECT estado FROM bien_material WHERE id_bien=1'),
                         [dict(estado='PRESTADO')])

    # OPE-01

    def test_procesador_ejecuta_revision_de_sanciones_y_reservas(self):
        resultado = procesar_revision_de_vencimientos([
            self.servicios['sanciones'].procesar_sanciones_por_vencimiento,
            self.servicios['reservas'].procesar_reservas_vencidas,
        ])
        self.assertEqual(resultado, 'ok')

    def test_procesador_continua_y_registra_el_error_si_una_operacion_falla(self):
        revisiones = []

        def operacion_fallida():
            raise RuntimeError('fallo de prueba')

        def operacion_correcta():
            revisiones.append('revisado')

        with self.assertLogs('servicios.control.servicio_procesador', level='ERROR') as salida:
            resultado = procesar_revision_de_vencimientos([operacion_fallida, operacion_correcta])
        self.assertEqual(resultado, 'error')
        self.assertIn('fallo de prueba', '\n'.join(salida.output))
        self.assertEqual(revisiones, ['revisado'])
        self.assertEqual(procesar_revision_de_vencimientos([operacion_correcta]), 'ok')
        self.assertEqual(revisiones, ['revisado', 'revisado'])

if __name__ == '__main__':
    unittest.main()
