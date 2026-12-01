"""Préstamos recientes en el detalle del catálogo."""

from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app import create_app
from repositorio.prestamos.repositorio_prestamo_sql import RepositorioPrestamoSQL
from servicios.prestamos.servicio_prestamo import LIMITE_PRESTAMOS_RECIENTES, ServicioAplicacionPrestamo
from tests.soporte_roles import crear_cliente_con_sesion_simulada, crear_cuenta_de_prueba


def crear_bien(identificador, estado):
    return dict(id_bien=identificador, codigo_inventario=f'LAP-{identificador}', descripcion_bien='',
                identificador_sistema=f'SR-{identificador}', numero_serie='', ubicacion='', estado=estado)


def crear_prestamo(bien, solicitante, situacion, *, devolucion=None, otros=0):
    return dict(codigo_inventario=f'LAP-{bien}', solicitante=solicitante, situacion=situacion,
                fecha_entrega=datetime(2026, 11, 20, 15), fecha_devolucion=devolucion, otros_participantes=otros)


class PrestamosRecursoTest(unittest.TestCase):
    def mostrar_recurso(self, rol, recientes=(), bienes=None):
        app = create_app(dict(TESTING=True, SECRET_KEY='prestamos-recurso'))
        servicios = app.extensions['servicios']
        cliente = crear_cliente_con_sesion_simulada(self, app, crear_cuenta_de_prueba(rol))
        recurso = dict(id_recurso=1, id_categoria=2, nombre='Laptop', marca='', modelo='', descripcion='')
        bienes = [crear_bien(1, 'PRESTADO'), crear_bien(2, 'DISPONIBLE')] if bienes is None else bienes
        with patch.object(servicios['recursos'], 'consultar_recurso', return_value=recurso), \
                patch.object(servicios['recursos'], 'consultar_categoria', return_value=dict(nombre='Equipos')), \
                patch.object(servicios['bienes'], 'consultar_bienes_materiales', return_value=bienes), \
                patch.object(servicios['politicas'], 'consultar_politicas_prestamo', return_value=[]), \
                patch.object(servicios['personas'], 'consultar_persona', return_value=(
                    SimpleNamespace(tipo=SimpleNamespace(value='ESTUDIANTE')), 'v')), \
                patch.object(servicios['prestamos'], 'consultar_prestamos_recientes_del_recurso',
                             return_value=list(recientes)) as consultar:
            respuesta = cliente.get('/recursos/1')
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.get_data(as_text=True), consultar

    def test_gestores_ven_los_prestamos_recientes_debajo_de_los_bienes(self):
        recientes = [
            crear_prestamo(1, 'Lucia Rojas', 'PENDIENTE', otros=2),
            crear_prestamo(2, '<b>Diego</b>', 'DEVUELTO', devolucion=datetime(2026, 11, 22, 15)),
        ]
        for rol in ('ADMINISTRADOR', 'ENCARGADO_PRESTAMOS'):
            with self.subTest(rol=rol):
                html, consultar = self.mostrar_recurso(rol, recientes)
                consultar.assert_called_once_with(1)
                self.assertGreater(html.index('Préstamos recientes'), html.index('Bienes físicos de este recurso'))
                self.assertEqual(html.count('Lucia Rojas'), 1)
                self.assertIn('Grupal: 2 participantes más', html)
                self.assertIn('En préstamo', html)
                self.assertIn('20/11/2026 10:00', html)
                self.assertIn('22/11/2026 10:00', html)
                self.assertIn('&lt;b&gt;Diego&lt;/b&gt;', html)
                for retirado in ('Quién lo tiene', 'Ver historial completo', 'tipo=historial_bien'):
                    self.assertNotIn(retirado, html)

    def test_usuario_no_recibe_los_nombres_ni_se_consultan(self):
        html, consultar = self.mostrar_recurso('USUARIO', [crear_prestamo(1, 'Lucia Rojas', 'PENDIENTE')])
        consultar.assert_not_called()
        self.assertNotIn('Lucia Rojas', html)
        self.assertNotIn('Préstamos recientes', html)

    def test_articulo_sin_prestamos_muestra_aviso(self):
        html, _ = self.mostrar_recurso('ADMINISTRADOR')
        self.assertIn('Este artículo todavía no se ha prestado.', html)

    def test_recurso_sin_bienes_no_consulta_prestamos(self):
        html, consultar = self.mostrar_recurso('ADMINISTRADOR', bienes=[])
        consultar.assert_not_called()
        self.assertNotIn('Préstamos recientes', html)

    def test_servicio_limita_los_recientes_y_valida_el_recurso(self):
        repositorio = Mock()
        servicio = ServicioAplicacionPrestamo(repositorio)
        servicio.consultar_prestamos_recientes_del_recurso('3')
        repositorio.consultar_prestamos_recientes_del_recurso.assert_called_once_with(3, LIMITE_PRESTAMOS_RECIENTES)
        with self.assertRaises(ValueError):
            servicio.consultar_prestamos_recientes_del_recurso('x')

    def test_repositorio_ordena_y_limita_con_parametros(self):
        repositorio = RepositorioPrestamoSQL(Mock())
        with patch.object(repositorio, 'consultar_sql', return_value=[]) as consultar:
            repositorio.consultar_prestamos_recientes_del_recurso(3, 5)
        sql, datos = consultar.call_args.args
        self.assertTrue(sql.endswith('ORDER BY p.fecha_entrega DESC,d.id_detalle DESC LIMIT %s'))
        self.assertEqual(datos, (3, 5))


if __name__ == '__main__':
    unittest.main()
