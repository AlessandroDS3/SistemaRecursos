"""Crea la primera cuenta administradora en una base sin cuentas."""

import os
import sys
from argparse import ArgumentParser

from mysql.connector import Error as ErrorMySQL

from dominio.compartido.validacion import NoEncontrado
from dominio.gestion_personas_usuarios.persona import CAMPOS_TIPO, ESTADOS_MATRICULA, TIPOS_PERSONA
from repositorio.base_datos.conexion_mysql import MySQLConnection
from repositorio.personas_usuarios.repositorio_cuenta_sql import RepositorioCuentaSQL
from servicios.personas_usuarios.servicio_cuenta import ServicioAplicacionCuenta


def inicializar_administrador(documento, nombre, datos_persona=None):
    try:
        servicio = ServicioAplicacionCuenta(
            RepositorioCuentaSQL(MySQLConnection()),
            os.getenv('DOMINIOS_CORREO_INSTITUCIONAL'),
        )
        cuenta = servicio.registrar_cuenta_administradora_inicial(
            documento, nombre, datos_persona=datos_persona,
        )
    except (ValueError, NoEncontrado) as error:
        print(str(error), file=sys.stderr)
        return 1
    except ErrorMySQL:
        print('Revisa la conexión a MySQL y que la base tenga el esquema instalado.', file=sys.stderr)
        return 1

    print(f'Cuenta administradora creada: {cuenta.nombre_usuario}')
    print(f'Código de activación: {cuenta.codigo_activacion}')
    print('Usa el usuario y el código en /cuentas/activar dentro de 24 horas para elegir la contraseña.')
    return 0


def ejecutar_desde_consola(argv=None):
    parser = ArgumentParser(description='Crea la primera cuenta administradora del Sistema de Recursos.')
    parser.add_argument('--dni', required=True)
    parser.add_argument('--usuario', required=True)
    campos_comunes = ('nombres', 'apellidos', 'correo')
    campos_institucionales = tuple(campo for campos in CAMPOS_TIPO.values() for campo in campos)
    campos_persona = (*campos_comunes, *campos_institucionales)
    grupo_persona = parser.add_argument_group(
        'Datos para una persona nueva',
        'Si el DNI aún no está registrado, indica el tipo, los nombres, los apellidos, el correo y los datos del tipo.',
    )
    grupo_persona.add_argument('--tipo', type=str.upper, choices=TIPOS_PERSONA)
    for campo in campos_persona:
        opciones = dict(type=str.upper, choices=ESTADOS_MATRICULA) if campo == 'estado_matricula' else {}
        grupo_persona.add_argument('--' + campo.replace('_', '-'), **opciones)

    args = parser.parse_args(argv)
    if not os.getenv('DB_NAME', '').strip():
        parser.error('Define DB_NAME con el nombre de la base que quieres inicializar.')
    datos_persona = {
        campo: getattr(args, campo) for campo in campos_persona if getattr(args, campo) is not None
    }
    if args.tipo is not None or datos_persona:
        tipo = args.tipo
        if tipo is None and all(campo in datos_persona for campo in CAMPOS_TIPO['ADMINISTRATIVO']):
            tipo = 'ADMINISTRATIVO'  # Admite el comando anterior con código de empleado y área.
        if tipo is None:
            parser.error('Indica --tipo para registrar una persona nueva o usa solo --dni y --usuario.')
        campos_ajenos = datos_persona.keys() - set(campos_comunes) - set(CAMPOS_TIPO[tipo])
        if campos_ajenos:
            opciones_ajenas = ', '.join('--' + campo.replace('_', '-') for campo in sorted(campos_ajenos))
            parser.error(f'Estos datos no corresponden al tipo {tipo}: {opciones_ajenas}.')
        datos_persona['tipo'] = tipo
    return inicializar_administrador(args.dni, args.usuario, datos_persona or None)


if __name__ == '__main__':
    raise SystemExit(ejecutar_desde_consola())
