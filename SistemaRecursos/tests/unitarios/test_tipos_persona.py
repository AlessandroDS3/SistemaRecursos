import unittest

from dominio.gestion_personas_usuarios.persona import (
    CAMPOS_TIPO,
    Administrativo,
    Docente,
    EstadoMatricula,
    EstadoPersona,
    Estudiante,
    Persona,
    TipoPersona,
    validar_elegibilidad_del_solicitante,
)


class TiposPersonaTest(unittest.TestCase):
    def test_reconstruye_cada_tipo_con_sus_propios_campos(self):
        casos = (
            (TipoPersona.ESTUDIANTE, Estudiante, {'cui': '12345678', 'ciclo': '3'}),
            (TipoPersona.DOCENTE, Docente, {
                'codigo_docente': 'D-01', 'departamento_academico': 'Ingeniería',
                'facultad': 'Ingeniería', 'escuela_profesional': 'Sistemas',
            }),
            (TipoPersona.ADMINISTRATIVO, Administrativo, {'codigo_empleado': 'A-01', 'area': 'Biblioteca'}),
        )
        campos_institucionales = {campo for campos in CAMPOS_TIPO.values() for campo in campos}
        fila = dict.fromkeys(campos_institucionales)
        fila.update(dni='87654321', nombres='Ana', apellidos='Pérez', correo='ana@example.com', estado='ACTIVA')

        for tipo, clase, datos_institucionales in casos:
            with self.subTest(tipo=tipo):
                persona = Persona.desde_diccionario(dict(fila, tipo=tipo.value, **datos_institucionales))
                self.assertIsInstance(persona, clase)
                self.assertIs(persona.tipo, tipo)
                self.assertIs(persona.estado, EstadoPersona.ACTIVA)
                datos = persona.a_diccionario()
                self.assertEqual(datos['tipo'], tipo.value)
                self.assertEqual(campos_institucionales.intersection(datos), set(CAMPOS_TIPO[tipo]))
                self.assertEqual(Persona.desde_diccionario(datos), persona)
                persona.validar_elegibilidad()

    def test_matricula_no_vigente_impide_prestamo_en_ambas_representaciones(self):
        estudiante = Estudiante(
            dni='87654321', nombres='Ana', apellidos='Pérez', cui='12345678',
            estado_matricula=EstadoMatricula.NO_VIGENTE,
        )
        with self.assertRaisesRegex(ValueError, 'matrícula vigente'):
            estudiante.validar_elegibilidad()
        with self.assertRaisesRegex(ValueError, 'matrícula vigente'):
            validar_elegibilidad_del_solicitante(estudiante.a_diccionario())

    def test_correo_obligatorio_al_guardar_permite_leer_fichas_antiguas(self):
        ficha = dict(tipo='ESTUDIANTE', dni='87654321', nombres='Ana', apellidos='Pérez', cui='12345678')
        for correo in (None, '', '   '):
            with self.subTest(correo=correo):
                with self.assertRaisesRegex(ValueError, 'Correo: obligatorio'):
                    Persona.desde_diccionario(dict(ficha, correo=correo))
        estudiante = Persona.desde_diccionario(dict(ficha, correo=None), exigir_correo=False)
        self.assertEqual(estudiante.correo, '')
