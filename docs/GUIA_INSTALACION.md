# Guía de instalación

Sistema de Recursos · Escuela Profesional de Ciencia de la Computación · UNSA

Esta guía cubre la instalación desde cero en Windows. Ejecuta los comandos en **PowerShell**.

## 1. Requisitos

| Programa | Versión | Comprobar con |
|---|---|---|
| Python | 3.10 o superior | `python --version` |
| MySQL Server | 8.0.16 o superior (restricciones verificadas con 8.0.46) | `mysql --version` o el servicio MySQL en *Servicios* |
| Navegador | Chrome, Edge o Firefox recientes | — |

Para descargar las dependencias de Python se requiere internet. Las fuentes y estilos
están incluidos en el repositorio para el uso cotidiano.

## 2. Instalación nueva

### 2.1 Crear la base de datos

Elige un archivo. En MySQL Workbench, ábrelo con **File → Open SQL Script** y ejecuta
el contenido completo.

| Archivo | Para qué | Base que crea |
|---|---|---|
| `SistemaRecursos/sql/datos_prueba.sql` | Demostración con datos ficticios y cuentas de prueba | `prestamos_escuela_pruebas` |
| `SistemaRecursos/sql/schema.sql` | Base nueva para uso real | `prestamos_escuela` |

Ambos archivos crean el esquema completo. Usa `datos_prueba.sql` para una base de demostración nueva.
Mantienen las mismas 20 tablas y se comprueba su sincronización mediante pruebas.
Estas definiciones son para instalaciones nuevas; `CREATE TABLE IF NOT EXISTS` no actualiza
las tablas de una base existente.

El esquema exige un identificador único del sistema por bien, impide dos préstamos pendientes
del mismo bien y comprueba que el bien asignado pertenezca al recurso reservado.
Cada préstamo puede proceder de una sola reserva. Las solicitudes de ampliación obtienen
el préstamo mediante su detalle y las sanciones validan la coherencia de sus fechas y estados.

Cuentas de la base de demostración:

| Usuario | Contraseña | Rol |
|---|---|---|
| `admin` | `AdminPrueba2026!` | Administrador |
| `encargado1`, `encargado2` | `EncargadoPrueba2026!` | Encargado de préstamos |
| `usuario1`, `estudiante01` … `estudiante08` | `UsuarioPrueba2026!` | Usuario |

### 2.2 Configurar la conexión

`run.ps1` usa MySQL local de forma predeterminada. Configura las variables en PowerShell antes
de ejecutarlo. Si dejas `DB_PASSWORD` sin definir, el lanzador pedirá la contraseña.

```powershell
$env:DB_PASSWORD = 'tu_contraseña_de_mysql'
$env:DB_NAME = 'prestamos_escuela_pruebas'   # o 'prestamos_escuela' para uso real
# Opcionales: $env:DB_HOST, $env:DB_PORT (3306), $env:DB_USER (root), $env:PORT (5001)
```

### 2.3 Crear el administrador con `schema.sql`

En MySQL Workbench, selecciona la base real (por ejemplo, `USE prestamos_escuela;`).
Abre `SistemaRecursos/sql/crear_administrador.sql`, edita el DNI, el usuario y los
datos de la persona del bloque inicial y ejecuta el archivo completo. Si la persona
ya existe, establece `@admin_persona = NULL`. El archivo incluye los campos para
administrativos, estudiantes y docentes. Solo permite el alta si aun no hay cuentas.

El resultado muestra un codigo de activacion de un solo uso. Inicia la aplicacion y
abre **Activar cuenta** (`/cuentas/activar`) dentro de 24 horas para elegir la clave.
No se guarda una contrasena compartida ni una clave en texto plano.

### Bases existentes

La distribución actual incluye esquemas para una instalación nueva y no contiene
los antiguos archivos de migración. `CREATE TABLE IF NOT EXISTS` no actualiza las
tablas existentes. Antes de actualizar una base utilizada, respáldala y compara
su estructura con `schema.sql` para preparar una actualización específica.

`schema.sql` y `datos_prueba.sql` comparten las mismas definiciones de tablas.
Las solicitudes de ampliación guardan tanto `id_prestamo` como `id_detalle`;
ambas referencias son obligatorias.

### 2.4 Iniciar el sistema

```powershell
.\run.ps1
```

Desde `SistemaRecursos`, el script instala las dependencias al preparar `.venv`.
Luego inicia la web y ejecuta la revisión automática de vencimientos en un hilo en segundo plano.
Abre <http://127.0.0.1:5001>.

Con el entorno y MySQL ya configurados, `python app.py` también inicia la web
y el procesador juntos. El procesador revisa cada 30 segundos y coordina la ejecución
por base. Si un ciclo falla, registra el error en la consola y reintenta en el siguiente.

## 3. Pruebas automáticas

Desde `SistemaRecursos`:

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Las pruebas con MySQL se saltan si no hay un servidor de pruebas. Para ejecutarlas, apunta a
un servidor **que no tenga datos reales** (cada prueba crea y borra su propia base
`pruebas_sanciones_*`):

```powershell
$env:TEST_MYSQL_PORT = '3306'
$env:TEST_MYSQL_PASSWORD = 'contraseña_del_servidor_de_pruebas'
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 4. Problemas frecuentes

| Mensaje o síntoma | Causa | Solución |
|---|---|---|
| `la ejecución de scripts está deshabilitada en este sistema` | Política de ejecución de PowerShell | Usa `powershell -ExecutionPolicy Bypass -File .\run.ps1` (solo afecta a esa ejecución) |
| `Unknown database` o falta una tabla o columna | La conexión apunta a una base sin el esquema vigente | Importa el SQL completo en una base nueva y comprueba `DB_NAME` |
| `Access denied for user 'root'` | Contraseña o usuario de MySQL incorrectos | Revisa `DB_USER` y la contraseña de MySQL en PowerShell |
| `Can't connect to MySQL server` | El servicio de MySQL está detenido | Inicia el servicio `MySQL84` en *Servicios* de Windows |
| El navegador muestra el diseño antiguo | Caché del navegador | Recarga con Ctrl + F5 |
| «Demasiados intentos fallidos» al iniciar sesión | 5 intentos fallidos seguidos de esa cuenta (o 20 del mismo equipo) | Espera 15 minutos; reiniciar la aplicación también borra el contador |
| «Tu sesión terminó» | 30 minutos sin actividad u 8 horas desde el ingreso | Vuelve a iniciar sesión |
| Las revisiones automáticas dejaron de aplicarse | Procesador detenido o error de MySQL | Revisa los mensajes de la terminal donde iniciaste el sistema |
| `Puerto 5001 en uso` | Otra instancia sigue abierta | Cierra la otra ventana o define `$env:PORT = '5002'` |

## 5. Seguridad al publicar en red

Para una demostración local no hace falta nada más. Si el sistema se usará desde otras
computadoras:

- Define `FLASK_SECRET_KEY` con un valor largo y aleatorio (si no, se usa `clave_sesion.txt`).
- Sirve la aplicación detrás de HTTPS y activa `SESSION_COOKIE_SECURE`.
- Usa un usuario de MySQL con permisos solo sobre la base del sistema, no `root`.
- El límite de intentos de acceso vive en la memoria del proceso: con varias instancias,
  cada una lleva su propio contador.
