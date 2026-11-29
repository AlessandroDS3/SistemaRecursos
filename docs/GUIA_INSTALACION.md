# Guía de instalación

Sistema de Recursos · Escuela Profesional de Ciencia de la Computación · UNSA

Esta guía cubre la instalación desde cero en Windows. Ejecuta los comandos en **PowerShell**.

## 1. Requisitos

| Programa | Versión | Comprobar con |
|---|---|---|
| Python | 3.10 o superior | `python --version` |
| MySQL Server | 8.0.13 o superior (probado con 8.4) | `mysql --version` o el servicio `MySQL84` en *Servicios* |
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

Cuentas de la base de demostración:

| Usuario | Contraseña | Rol |
|---|---|---|
| `admin` | `AdminPrueba2026!` | Administrador |
| `encargado1`, `encargado2` | `EncargadoPrueba2026!` | Encargado de préstamos |
| `usuario1`, `estudiante01` … `estudiante08` | `UsuarioPrueba2026!` | Usuario |

### 2.2 Configurar la conexión

`run.ps1` usa MySQL local y pide la contraseña cuando hace falta. Puedes configurar la conexión
en PowerShell o guardar estos valores en `SistemaRecursos/config.local.ps1`, un archivo local
ignorado por Git.

```powershell
$env:DB_PASSWORD = 'tu_contraseña_de_mysql'
$env:DB_NAME = 'prestamos_escuela_pruebas'   # o 'prestamos_escuela' para uso real
# Opcionales: $env:DB_HOST, $env:DB_PORT (3306), $env:DB_USER (root), $env:PORT (5001)
```

### 2.3 Crear el administrador con `schema.sql`

Si la base todavía no tiene cuentas, crea la primera desde `SistemaRecursos` con el
entorno y la conexión a MySQL ya configurados. Si la persona ya está registrada y
activa, basta con indicar su DNI y el nombre de usuario.

```powershell
$env:DB_NAME = 'prestamos_escuela'
..\.venv\Scripts\python.exe -m herramientas.crear_administrador --dni 10000001 --usuario ana
```

Para una instalación vacía con `schema.sql`, puedes registrar a la persona y su
cuenta en el mismo comando. Indica el `--tipo` institucional, los nombres,
apellidos, el `--correo` y los campos que correspondan. La primera cuenta recibe el rol
`ADMINISTRADOR` para cualquiera de los tres tipos.

| Tipo | Datos adicionales |
|---|---|
| `ESTUDIANTE` | `--cui`. El ciclo y el estado de matrícula son opcionales. |
| `DOCENTE` | `--codigo-docente`, `--departamento-academico`, `--facultad` y `--escuela-profesional`. |
| `ADMINISTRATIVO` | `--codigo-empleado` y `--area`. |

Por ejemplo, para registrar a un estudiante como primer administrador:

```powershell
..\.venv\Scripts\python.exe -m herramientas.crear_administrador `
    --tipo ESTUDIANTE --dni 20000001 --nombres Ana --apellidos Perez `
    --correo ana@example.edu --cui 20100001 --usuario ana
```

El comando muestra un código de un solo uso. Inicia el sistema con
`..\.venv\Scripts\python.exe app.py` en la misma terminal y entra a
**Activar cuenta** dentro de las próximas 24 horas para elegir la contraseña.
Esta opción solo está disponible mientras la base no tenga cuentas.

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

### Actualizar una base que ya tiene reservas

Si instalaste el sistema antes de que admitiera reservas de varios bienes, selecciona
tu base en MySQL Workbench y ejecuta una sola vez este ajuste de la tabla existente
antes de iniciar la aplicación actualizada.

```sql
ALTER TABLE reserva
  ADD COLUMN id_reserva_principal INT NULL,
  ADD COLUMN participantes JSON NULL,
  ADD CONSTRAINT fk_reserva_principal
    FOREIGN KEY (id_reserva_principal) REFERENCES reserva(id_reserva);
```

Las reservas existentes siguen disponibles como reservas individuales de un bien.
Las instalaciones nuevas con `schema.sql` o `datos_prueba.sql` ya incluyen estas columnas.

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
| `Access denied for user 'root'` | Contraseña o usuario de MySQL incorrectos | Revisa `config.local.ps1` |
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
