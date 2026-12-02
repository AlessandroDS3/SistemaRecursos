# Sistema de préstamos de recursos

Aplicación web para la gestión de recursos, préstamos, reservas, devoluciones, sanciones y reportes de la Escuela Profesional de Ciencia de la Computación de la UNSA. Desarrollada en Python, Flask y MySQL.

## Requisitos

- Python 3.10 o superior.
- MySQL 8.0.16 o superior.
- Navegador web.

## Instalación

### 1. Base de datos

Abre y ejecuta el archivo `SistemaRecursos/sql/schema.sql` en MySQL Workbench. Este archivo crea la base de datos `prestamos_escuela` y sus tablas.

Para habilitar la auditoría de cambios de estado en una base instalada anteriormente, selecciona el esquema que usa la aplicación en MySQL Workbench y ejecuta [actualizar_historial_personas.sql](SistemaRecursos/sql/actualizar_historial_personas.sql).

### 2. Instalación de dependencias

Desde PowerShell, ingresa al directorio de la aplicación y crea el entorno virtual:

```powershell
cd SistemaRecursos
py -3 -m venv ..\.venv
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Configuración de MySQL

Completa los datos de conexión en PowerShell:

```powershell
$env:DB_HOST = '127.0.0.1'
$env:DB_PORT = '3306'
$env:DB_USER = 'root'
$env:DB_PASSWORD = 'TU_CONTRASEÑA'
$env:DB_NAME = 'prestamos_escuela'
```

### 4. Creación del primer administrador

En MySQL Workbench, selecciona la base de datos:

```sql
USE prestamos_escuela;
```

Abre `SistemaRecursos/sql/crear_administrador.sql` y sustituye su bloque inicial de datos por los de la persona que administrará el sistema. Por ejemplo, para un estudiante:

```sql
SET NAMES utf8mb4;
SET @admin_dni = 'TU_DNI';
SET @admin_usuario = 'TU_USUARIO';
SET @admin_persona = JSON_OBJECT(
    'tipo', 'ESTUDIANTE',
    'nombres', 'TUS_NOMBRES',
    'apellidos', 'TUS_APELLIDOS',
    'correo', 'TU_CORREO',
    'cui', 'TU_CUI'
);
```

El DNI y el CUI deben tener ocho dígitos. El nombre de usuario admite de 3 a 50 letras, números, puntos, guiones o guiones bajos. Si la persona ya está registrada y activa, utiliza su DNI y establece `@admin_persona = NULL`.

Ejecuta el archivo completo, incluido el procedimiento y su llamada final. Solo permite crear el primer administrador cuando todavía no existen cuentas. El resultado muestra un código de activación válido durante 24 horas. Una vez iniciado el sistema, ingresa a **Activar cuenta** para establecer la contraseña.

## Arranque

Ejecuta los comandos desde el directorio `SistemaRecursos`, en la misma sesión de PowerShell donde configuraste la conexión.

### Desde app.py

Con las dependencias instaladas y la conexión a MySQL configurada, ejecuta:

```powershell
..\.venv\Scripts\python.exe app.py
```

### Desde run.ps1

También puedes iniciar el sistema mediante el script de PowerShell:

```powershell
.\run.ps1
```

El script prepara el entorno virtual, instala las dependencias si es necesario y solicita la contraseña de MySQL si no está definida.

Ambas formas de arranque inician la aplicación web y la revisión automática de vencimientos.

## Acceso al sistema

Abre en el navegador:

[http://127.0.0.1:5001](http://127.0.0.1:5001)
