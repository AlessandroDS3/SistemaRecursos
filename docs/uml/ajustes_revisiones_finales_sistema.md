# Revisión final del Sistema de Recursos: módulos compartidos, reportes, presentación, arranque, herramientas y pruebas

**Fuente:** `rediseno-y-cierre-pendientes-fd3f50f.zip`, directorio `SistemaRecursos_rehecho/SistemaRecursos`. Los números de línea corresponden a esa versión, antes de aplicar las propuestas. Para el contraste de diagramas se utilizaron `modelo_dominio_simplificado.mdj` y `arquitectura_extendida_nomenclatura_dominio.mdj`.

**Objetivo:** completar las revisiones pendientes de la arquitectura sin introducir capas, patrones, clases o dependencias que no aporten al funcionamiento del proyecto. Este documento complementa los MD anteriores; no es una nueva implementación y no implica que las decisiones todavía abiertas hayan sido aprobadas.

## 0. Alcance y decisiones que se mantienen

Ya se revisaron las entidades de los cuatro contextos, controladores, servicios, repositorios y esquema SQL. Este documento cubre las partes restantes y las comprobaciones transversales. Conservar los cuatro contextos, las cuatro capas, los roles fijos, las transacciones SQL, las reglas de préstamos grupales, el historial, el procesamiento automático y los dos diagramas UML. No añadir un repositorio CRUD genérico, un ORM, un framework de inyección de dependencias, una capa de eventos, una cola externa, una tabla de mantenimiento ni una entidad de ampliación efectiva.

Documentos de implementación previos:

- `ajustes_sanciones_y_levantamiento.md`: autorización del administrador para levantar sanciones graves y muy graves regularizadas antes del plazo; encargado solo leve; conservar cumplimiento automático y anulación diferenciada.
- `ajustes_controladores_cuatro_contextos.md`: recuperación de formularios, rutas, permisos y presentación.
- `ajustes_servicios_cuatro_contextos.md`: reglas, consultas sin escrituras innecesarias, persistencia de entidades y procesador.
- `ajustes_repositorios_cuatro_contextos.md`: propiedad de métodos, contratos y transacciones compartidas.
- `ajustes_base_de_datos.md`: restricciones, relaciones, datos de prueba y decisiones de columnas.
- `guia_nombres_orden_y_seguimiento_revisada.md`: nomenclatura y seguimiento de los métodos.

En caso de conflicto, aplicar el acuerdo más reciente que el usuario haya aprobado. No implementar las reglas marcadas como propuestas pendientes de decisión. En especial, no eliminar `fecha_solicitud` de `prestamo` ni `condicion_entrega` de `detalle_prestamo` hasta decidir qué información histórica se necesita.

Convenciones de este documento:

- **Corrección:** inconsistencia o problema identificado en el código.
- **Simplificación:** modificación propuesta sin cambiar el resultado funcional.
- **Mejora condicionada:** requiere una decisión de negocio, publicación en red, medición de rendimiento o una prueba que aún no se pudo ejecutar.
- **Conservar:** comportamiento que no conviene retirar para reducir líneas.

## 1. Base SQL y conexión MySQL

Archivos: `repositorio/base_datos/base_sql.py`, `repositorio/base_datos/conexion_mysql.py` y `dominio/compartido/contratos.py`.

### BASE-01. Mantener la transacción compartida

**Conservar.** `RepositorioSQL.transaccion()` (36–43) crea un repositorio del mismo tipo con la conexión y el cursor de la transacción. Si ya existe cursor, entrega `self` sin confirmar cambios independientemente. `ejecutar_escritura_sql()` (63–74) rechaza escrituras fuera de una transacción.

El flujo es correcto y evita que una reserva, una devolución o una regularización quede guardada a medias.

```mermaid
flowchart TD
    A[Servicio inicia operación] --> B[RepositorioSQL.transaccion]
    B --> C[Conexión MySQL y cursor]
    C --> D[Repositorio principal]
    C --> E[Repositorios relacionados]
    D --> F{Operación completa}
    E --> F
    F -->|Correcta| G[commit]
    F -->|Excepción| H[rollback]
```

Las propiedades `cuentas`, `bienes`, `prestamos` u otras aprobadas en los MD previos deben recibir la misma `conexion` y el mismo `_cursor`. No crear conexiones dentro de esos accesos para operaciones que deben ser atómicas. Una transacción anidada no es un savepoint: dejar propagar la excepción hasta la transacción exterior. No atrapar una excepción dentro del servicio y continuar como si la escritura parcial se hubiera revertido.

### BASE-02. Recursos de conexión ante errores de inicialización

**Corrección.** `MySQLConnection.abrir_sesion()` (19–31) establece la conexión y crea el cursor antes del `try`. Si se logra conectar pero falla la creación del cursor, el bloque `finally` no llega a cerrar la conexión. Además, un fallo al cerrar el cursor podría impedir cerrar la conexión.

Modificar la función para que la conexión quede protegida desde que se crea. Ejemplo orientativo:

```python
@contextmanager
def abrir_sesion(self, guardar_cambios=False):
    conexion_mysql = mysql.connector.connect(**self.configuracion)
    cursor_mysql = None
    try:
        cursor_mysql = conexion_mysql.cursor(dictionary=True, buffered=True)
        yield cursor_mysql
        if guardar_cambios:
            conexion_mysql.commit()
    except Exception:
        conexion_mysql.rollback()
        raise
    finally:
        try:
            if cursor_mysql is not None:
                cursor_mysql.close()
        finally:
            conexion_mysql.close()
```

Comprobar también que un fallo del rollback no oculte indebidamente la excepción original en los registros. No introducir un administrador de conexiones adicional. El método sigue devolviendo un cursor MySQL.

### BASE-03. No confundir `lastrowid` con filas modificadas

**Conservar con precisión.** `ejecutar_escritura_sql()` retorna `_cursor.lastrowid`. Es adecuado para los `INSERT` y para `insertar_fila_sql()`, pero no indica cuántas filas cambió un `UPDATE` o `DELETE`. Los consumidores que verifican una transición deben comprobar `rowcount` inmediatamente después de la escritura, no la última clave insertada.

Mantener la firma existente mientras sus consumidores de inserción la utilicen. No crear un objeto ResultadoSQL ni añadir otro método público solo para cambiar ese nombre. Si se centraliza el cambio de estado de bienes, verificar el estado esperado y el resultado de la escritura dentro de la misma transacción.

### BASE-04. Manejo de errores de integridad

**Mejora condicionada a MySQL.** `MENSAJES_DUPLICADOS` (15–28) y `ejecutar_escritura_sql()` convierten errores 1062 conocidos a `Conflicto`, sin mostrar los valores de la consulta. La extracción del índice depende del texto de error que emite el servidor (70–73).

Conservar esta solución sencilla. Probar los nombres reales de índices con MySQL 8.4 y actualizar el mapa si cambian en el esquema. Añadir el mensaje de la restricción de un único préstamo pendiente por bien si se aprueba dicha restricción. En el reintento de `identificador_sistema`, distinguir su índice de los demás índices únicos: no capturar todos los errores de integridad como si fueran colisiones de ese identificador. No devolver detalles SQL al usuario.

### BASE-05. Métodos de negocio en la clase base

**Simplificación.** En `base_sql.py`, `consultar_cuenta_con_rol()` (90–101) consulta `usuario_sistema` y `persona` y obtiene los permisos del rol. No es SQL genérico. `registrar_historial_estado()` y `consultar_historial_estado()` (103–123) son operaciones del historial compartido, no operaciones de una tabla individual.

| Método | Decisión |
|---|---|
| `transaccion()` | Mantener en la base. |
| `consultar_sql()` | Mantener en la base. |
| `ejecutar_escritura_sql()` | Mantener en la base. |
| `insertar_fila_sql()` | Mantener en la base. |
| `consultar_fecha_actual()` | Mantener: fuente UTC de MySQL común a los casos de uso. |
| `consultar_cuenta_con_rol()` | Pertenece a cuentas; por ahora mantener como operación compartida por los servicios de distintos contextos. |
| `registrar_historial_estado()` | Mantener como operación compartida y transaccional. |
| `consultar_historial_estado()` | Mantener la consulta simple de un historial; los reportes compuestos tienen su propio repositorio. |

No crear una jerarquía `RepositorioAutorizadoSQL` / `RepositorioAuditableSQL` ni interfaces adicionales solo para que la base contenga exclusivamente SQL. Si más adelante se traslada la autorización a `RepositorioCuentaSQL`, hacerlo conjuntamente con la centralización de cuentas del MD de repositorios, adaptando todos los consumidores, sin abrir conexiones separadas ni introducir importaciones circulares. Mantener los nombres buscables en Python y UML.

### BASE-06. Historial tipado y contrato real

**Corrección.** El contrato `IRepositorioTransaccional.registrar_historial_estado()` (20–30) no declara `dni_objetivo` ni su tipo de retorno, aunque la implementación ya lo acepta y devuelve el identificador insertado. La fila tipada `FilaHistorialEstado` declara solo cinco claves, pero `consultar_historial_estado()` selecciona `h.*` y el nombre de responsable. Algunos consumidores necesitan `datos` y los identificadores.

Firma objetivo, utilizando los tipos existentes:

```python
def registrar_historial_estado(
    self, entidad: str, identificador: int,
    anterior: str | None, nuevo: str,
    dni_responsable: str | None, observacion: str,
    *, dni_objetivo: str | None = None,
    datos: dict[str, object] | None = None,
) -> int: ...
```

`FilaHistorialEstado` es una descripción de la fila, no una nueva entidad de negocio. Revisar sus claves reales (`id_historial_estado`, `entidad`, `id_entidad`, `estado_anterior`, `estado_nuevo`, `fecha`, `dni_responsable`, `dni_objetivo`, `observacion`, `datos`, `responsable`), y documentar si el JSON del conector se recibe como cadena. No dar por hecho que se devuelve un diccionario JSON ya decodificado. No convertir todas las filas de reportes a entidades para satisfacer una anotación de tipo.

### BASE-07. Lecturas agrupadas que necesitan consistencia

**Mejora condicionada.** Cuando no hay cursor, cada llamada a `consultar_sql()` abre una conexión nueva (57–61). Esto no es necesariamente un fallo en una consulta simple; sin embargo, un informe que utiliza varias consultas puede mezclar versiones de la misma operación. El listado de personas calcula resumen y filas por separado; el historial consulta varias tablas por separado.

Para una lectura que deba presentar un resultado coherente, utilizar la misma sesión de lectura o la transacción existente y verificar el aislamiento de MySQL. No abrir una transacción para cada pequeña lectura por costumbre, ni convertir todas las consultas en lecturas con `FOR UPDATE`. Las vistas no necesitan bloquear el inventario durante la generación del PDF. Recuperar los datos y cerrar la sesión antes de construir la salida.

## 2. Dominio compartido

Archivos: `dominio/compartido/codigos.py`, `validacion.py`, `contratos.py`.

### COMP-01. Enumeraciones y excepciones

**Conservar.** `Codigo(str, Enum)` mantiene la compatibilidad de los estados de dominio con los formularios y parámetros SQL. Su `__str__()` devuelve el valor. No sustituir todas las enumeraciones por cadenas libres, ni crear un sistema de validación adicional. `Conflicto(ValueError)` y `NoEncontrado(LookupError)` tienen una finalidad concreta en los servicios y los manejadores HTTP. Conservarlas.

### COMP-02. La selección de bienes no es una validación universal

**Simplificación.** `validar_lista_de_ids_de_bienes()` (71–77) limita de 1 a 100 elementos, valida enteros positivos y rechaza duplicados. En préstamos se usa tanto para identificadores de bienes como para identificadores de detalles. El nombre actual confunde ambas cosas.

Aplicar el nombre acordado `validar_identificadores_seleccionados()` y mover la función al módulo de dominio de préstamos donde tenga sentido según sus consumidores reales (por ejemplo, `prestamo.py`). Mantener el límite, las comprobaciones y los mensajes apropiados. Adaptar importaciones y pruebas. No implementar una biblioteca genérica de colecciones.

### COMP-03. Fechas: un criterio único

**Conservar y precisar.** `LIMA`, `normalizar_fecha_hora_utc()` y `convertir_fecha_local_de_lima_a_utc()` (8, 51–68) separan hora local y fecha UTC sin zona. MySQL guarda UTC en `DATETIME`, los formularios reciben hora de Lima y las vistas convierten para mostrarla. Evitar introducir fechas locales en `DATETIME` o aplicar la conversión UTC dos veces.

Mantener `LIMA` como desplazamiento fijo UTC-05:00 para el proyecto. Si se incorpora información de otras zonas horarias, revisar esa decisión; no es necesario hacerlo ahora. Los formateadores (`filtros_plantillas.py`, `csv_reportes.py`, `pdf_reportes.py`, `historial.py`) deben tratar las fechas sin zona como UTC y las que ya tengan zona mediante `astimezone`, no sustituir arbitrariamente una zona existente por UTC. No trasladar formatos de presentación al dominio.

### COMP-04. Control de versiones no equivale a seguridad criptográfica

**Conservar.** `calcular_version_de_registro()` (80–83) produce una huella de los datos para detectar cambios de un registro; `exigir_version_vigente()` (86–88) compara la versión recibida con la actual. Renombrar según lo acordado a `validar_version_vigente()`, sin alterar el significado. Este mecanismo no sustituye permisos ni bloqueos. No quitarlo de las ediciones concurrentes de políticas, cuentas o inventario.

Mantener `validar_texto()`, `validar_entero()` y `validar_dni()`: se utilizan en distintos contextos. El rechazo de booleanos como identificadores y el DNI como cadena de ocho dígitos son intencionales; un DNI puede comenzar con cero.

### COMP-05. Entidades frente a proyecciones pequeñas

**Simplificación condicionada.** `Persona.validar_elegibilidad()` (`persona.py:93`) no tiene llamadores de producción encontrados por la búsqueda estática; las pruebas lo usan. La aplicación utiliza `validar_elegibilidad_del_solicitante()` sobre `PersonaParaPrestamo` (168–175). Ambos comparten `_validar_elegibilidad()`; por tanto, no hay dos reglas distintas.

Mantener el comportamiento de la entidad si se quiere mostrarlo en el UML y usarlo en operaciones que ya tienen una `Persona`. Si se mantiene la representación mínima de préstamos, no construir fichas completas solamente para invocar ese método. No eliminar la prueba de elegibilidad ni las reglas de matrícula. Eliminar únicamente una representación si se confirma que sus consumidores pueden usar la otra sin perder información o aumentar consultas.

## 3. Reportes e historial: revisión completa del recorrido

Archivos: `servicios/reportes/catalogo_reportes.py`, `filtro_reporte.py`, `servicio_reporte.py`, `historial.py`, `contratos.py`; `repositorio/reportes/repositorio_reporte_sql.py`, `repositorio_historial_sql.py`; `presentacion/controladores/reportes/controlador_reporte.py`; `presentacion/reportes/formatos_reportes.py`, `csv_reportes.py`, `pdf_reportes.py`, `graficos_reportes.py`, `dibujos_reportes.py`; vistas bajo `presentacion/vistas/reportes/`.

### REP-01. Arquitectura que conviene conservar

**Conservar.** El catálogo define tipos, filtros, estados y columnas. `FiltroReporte` normaliza los parámetros. El servicio decide si recupera filas de un reporte o construye la cronología. Los repositorios consultan MySQL. Presentación decide cómo mostrar y exportar los datos. El módulo ofrece ocho reportes tabulares (préstamos, devoluciones, atrasados, inventario, reservas, sanciones, daños y pérdidas, personas) y dos historiales (bien y persona).

```mermaid
flowchart TD
    A[ControladorReporte] --> B[ServicioAplicacionReporte]
    B --> C[FiltroReporte y catálogo]
    B --> D[RepositorioReporteSQL]
    D --> E[RepositorioHistorialSQL cuando corresponde]
    D --> F[Filas]
    E --> G[construir_cronologia_historial]
    F --> H[HTML / CSV / PDF]
    G --> H
```

No crear una clase de servicio por reporte ni una tabla de reportes. `ConsultaReporte` es un pequeño resultado compuesto de SQL y parámetros, no una entidad. Mantenerla si facilita leer las ocho consultas; no es necesario mostrarla en el UML conceptual. Los filtros no deben concatenar datos de usuario como SQL; conservar los parámetros `%s` y las expresiones SQL definidas internamente.

### REP-02. Validación de fechas de FiltroReporte

**Corrección de contrato.** En `filtro_reporte.py:63–78`, `_normalizar_fechas()` transforma cadenas, pero deja pasar cualquier valor que no sea `str`; posteriormente `datetime.combine()` falla. Se comprobó directamente que `FiltroReporte(tipo='prestamos', desde=42).inicio_del_rango_utc` produce `TypeError`. Los parámetros HTTP ordinarios llegan como cadenas, por lo que este es un problema de robustez del servicio y de futuros consumidores internos, no un fallo demostrado de la ruta web normal.

Aceptar únicamente `None`, cadena vacía, fecha ISO válida o `date` (definir explícitamente si se admite `datetime`; preferible no admitirlo para un filtro de día). Convertir valores fuera de rango en `ValueError` claro. Considerar el rango compatible con MySQL, no solo con Python. Conservar el intervalo semiabierto de Lima `[desde, hasta + 1 día)` en UTC, que incluye todo el último día. Probar inicio y fin de día, año bisiesto, fecha inválida, rango invertido y `date.max`.

### REP-03. Reutilizar la consulta institucional y unificar criterios de búsqueda

**Simplificación.** `_consulta_personas()` (373–410) vuelve a declarar los tres `LEFT JOIN` y el `CASE` del tipo institucional. `repositorio_persona_sql.py` ya tiene `PERSONAS_INSTITUCIONALES`, `TIPO_INSTITUCIONAL` y `CONSULTA`.

Reutilizar el fragmento común si los alias se unifican, manteniendo las columnas propias del reporte. No duplicar el CASE ni trasladarlo a `RepositorioSQL`. La expresión actual de reportes admite `SIN_TIPO` mientras la consulta de personas devuelve `NULL`; decidir cómo mostrar datos antiguos incompletos. Mantener la garantía de una sola especialización del MD de base de datos.

La búsqueda de reportes de personas incluye nombre completo, apellidos y correo, pero no CUI. El buscador institucional sí usa CUI y el historial también. Alinear los campos que sean útiles según la finalidad de cada búsqueda (CUI, DNI, nombre completo, apellidos y nombre; código de inventario, serie e identificador del sistema en inventario e historial de bienes). No mostrar una columna de credenciales ni añadir datos personales innecesarios a la exportación.

### REP-04. Búsqueda de reservas grupales

**Corrección de consistencia.** `_consulta_reservas()` (259–295) busca únicamente por titular, DNI y nombre del recurso. La consulta de historial de persona sí incluye los integrantes almacenados en JSON (168–170 de `repositorio_historial_sql.py`), y el reporte de préstamos usa `EXISTS` sobre participantes.

Si la búsqueda administrativa de reservas se utiliza para encontrar a cualquiera de los integrantes, adaptar la consulta para incluirlos sin multiplicar las filas de detalle. Mantener la solución JSON acordada y corregir las referencias de DNI al editar una persona. Probar titular e integrante y una reserva con varios recursos. Si la interfaz filtra por tipo institucional, aclarar que el filtro corresponde al titular, tal como se aplica actualmente.

### REP-05. Unidades de conteo de los reportes

**Conservar y aclarar.** `_consulta_prestamos()` y `_consulta_reservas()` producen una fila por detalle. `preparar_graficos()` cuenta filas, no cabeceras. La configuración actual dice "bienes prestados" y "bienes" para esos reportes; conservar esa distinción. En los reportes de reservas en espera, es más preciso hablar de recursos o unidades solicitadas y no de bienes ya asignados. No contar como tres préstamos una entrega con tres bienes. Cuando se necesite un total de préstamos o reservas, contar identificadores distintos en una consulta o en un conjunto explícito. No cambiar el resultado a una fila por cabecera y perder el detalle.

El gráfico de recursos agrupa por nombre visible (64–76 de `graficos_reportes.py`), no por `id_recurso`. Si dos recursos comparten el mismo nombre con marcas/modelos distintos, aparecen juntos. No modificar automáticamente esa agrupación; decidir si se prefiere una distribución por nombre o por recurso identificable y rotularla de acuerdo con ello.

### REP-06. Lectura coherente del historial

**Mejora de consistencia.** `RepositorioHistorialSQL.consultar_historial()` ejecuta varias consultas: sujeto, préstamos, historial de préstamos, incidencias históricas, sanciones, historial de sanciones, inventario y reservas. `RepositorioReporteSQL.consultar_historial()` añade integrantes después. Sin cursor compartido, cada consulta abre otra conexión; una devolución simultánea puede provocar que se combine un detalle anterior con un historial posterior.

Usar un cursor común para construir el conjunto de datos de la cronología (BASE-07). Recuperar los datos en una sola sesión de lectura, sin bloquear innecesariamente escrituras. Construir la cronología, SVG, HTML y PDF fuera de esa sesión. `RepositorioHistorialSQL` y `RepositorioReporteSQL` deben seguir separados: el primero contiene 198 líneas de consultas compuestas, el segundo administra los ocho reportes tabulares.

### REP-07. La entrega histórica muestra el plazo vigente

**Corrección de presentación histórica.** En `servicios/reportes/historial.py:60–85`, la cronología crea el evento "Entrega del bien" usando el actual `fecha_limite_devolucion`. El texto dice "Plazo vigente", de modo que no afirma explícitamente que sea el plazo original, pero lo mezcla con el evento de una fecha anterior. Si el bien fue ampliado, el plazo actual aparece en la entrega pasada.

El historial de ampliación ya registra `fecha_limite_anterior` y `fecha_limite_nueva` (servicio de ampliaciones, 119–134). Utilizar el primer plazo anterior comprobable por `id_detalle` para reconstruir el original. Si no existe evidencia, mostrar el plazo actual con etiqueta clara, o no reconstruir el original; no inventar fechas a partir del texto. En la ficha de préstamo actual, mantener el plazo vigente. Si se eliminan las columnas históricas propuestas en el MD SQL, adaptar el constructor y las vistas del historial para no consultar columnas inexistentes.

### REP-08. Rectificaciones de devolución y discrepancias

**Corrección.** `rectificar_devolucion()` registra `historial_estado.entidad='RECTIFICACION_DEVOLUCION'` y los datos `fecha_devolucion_original`, `condicion_original`, `observacion_original` y `dni_objetivo` (repositorio de préstamos, 487–499). El repositorio del historial no recupera esa entidad; la cronología reconstruye la devolución solo si `fecha_devolucion` continúa en `detalle_prestamo`. Al anular esa recepción, se pierde su descripción en la cronología del préstamo aunque la auditoría siga guardada.

Añadir a la lectura del historial los hechos de `RECTIFICACION_DEVOLUCION` unidos al detalle. Mostrar la recepción original como rectificada, seguida del evento de rectificación, y distinguir cualquier recepción posterior válida. Mantener el responsable original y la fecha original; no presentar al administrador como si hubiera recibido físicamente el bien. La discrepancia de `servicio_prestamo.py:232–245` se guarda como texto en el historial general del préstamo, por lo que el constructor la asocia a todos los detalles (historial.py:103–130). Registrar `datos={'evento': 'DISCREPANCIA_DEVOLUCION', 'id_detalle': detalle_id}` y filtrar por ese identificador.

Usar identificadores técnicos de eventos y datos JSON para los registros nuevos. Conservar los mecanismos de interpretación de registros antiguos mientras existan. No convertir el texto de observación en la fuente principal para decidir qué ocurrió.

### REP-09. No duplicar el registro de una reserva en la cronología

**Corrección.** `ServicioAplicacionReserva` registra la creación como transición `None -> EN_ESPERA` con responsable (73–74). `construir_cronologia_historial()` (192–218) agrega además un evento sintético "Solicitud registrada" desde la fila de reserva y luego todos los movimientos de historial. Así, el mismo registro puede aparecer dos veces, una de ellas con responsable "No registrado".

Aplicar el mismo criterio que ya se usa para las sanciones (`aplicaciones_auditadas` en 155–167): si existe un registro de creación auditado, utilizarlo; generar un evento sintético solo para una reserva histórica sin auditoría. No deduplicar por textos idénticos ni eliminar movimientos legítimos. Distinguir un registro de reserva de una entrega posterior. Probar una reserva nueva y una migrada sin evento de apertura.

### REP-10. Estados históricos y responsables

**Corrección de precisión.** La cronología añade el `estado_prestamo` actual a las filas (51–54), y al reconstruir una devolución/regularización puede mostrar responsables no registrados. No interpretar el estado actual como el estado en la fecha del evento. Mantener columnas `estado_anterior`, `estado_nuevo` y `transicion` cuando existan, identificando los estados actuales como tales. Si se dispone de la sanción y del evento de reposición enlazado al detalle, utilizar el responsable registrado en esa aceptación; si no, conservar "No registrado". No inventar un operador a partir del titular del préstamo.

Para los eventos de ampliación históricos sin `id_detalle`, `_identificar_evento_de_ampliacion()` puede no identificar el detalle afectado. Mostrar que el alcance no está determinado, en vez de asociar el movimiento arbitrariamente a todos los bienes. Mantener el patrón de compatibilidad con datos antiguos y utilizar JSON explícito en nuevos movimientos.

### REP-11. Historial propio y permisos

**Conservar.** `ControladorReporte.consultar_historial_propio()` y las dos exportaciones toman `g.usuario.dni` (82–105), no un DNI enviado por el navegador. `RepositorioHistorialSQL` limita los eventos generales del bien a la búsqueda por bien y excluye reservas para `solo_prestamos=True`. El título de la vista es "Mi historial de préstamos". Es coherente que no incluya el historial de otros préstamos ni todas las reservas. Si se decide ampliar el historial propio a las reservas, debe aprobarse como una nueva regla y verificarse el alcance de titulares e integrantes.

El permiso `REPORTES_CONSULTAR` sigue siendo necesario para los reportes administrativos. El enlace a ficha en `vista_historial.html:75` utiliza búsqueda de DNI dentro de la cadena formateada `integrantes`; no es una autorización real (la ruta del préstamo debe seguir validándola). Para claridad, transmitir un indicador de participación calculado desde los datos reales, si el servicio ya dispone de ellos. No confiar en la cadena de presentación para decidir acceso.

### REP-12. CSV, PDF y gráficos

**Conservar.** El CSV tiene BOM UTF-8, separador `;` y saneamiento de celdas que podrían interpretarse como fórmulas (`csv_reportes.py:10–37`), incluso texto con espacios antes de `=`, `+`, `-`, `@`. Mantenerlo. El PDF escapa texto mediante `_texto_pdf()` antes de formar párrafos de ReportLab; mantenerlo. El SVG se convierte a URI de imagen en el controlador y la plantilla lo usa como `img`, no como HTML inyectado. Los gráficos se calculan a partir de las mismas filas filtradas, sin consultas estadísticas adicionales.

**Simplificación real:** `_calcular_serie_de_frecuencias()` en `graficos_reportes.py:31–48` todavía construye `sectores`, `gradiente` y el campo `ancho` por elemento. La búsqueda en Python, HTML, CSS de gráficos y pruebas no encontró consumidores de esas claves para los gráficos actuales. ReportLab dibuja con `cantidad`, `total`, `maximo` y `color`. Retirar `sectores`, `acumulado`, cálculos de ángulos, `gradiente` y `ancho` únicamente si se confirma que ninguna salida o prueba restante los usa. Conservar `indice_color` (la plantilla lo usa), `porcentaje`, `color`, `cantidad`, `etiqueta`, `total` y `maximo`.

No reemplazar ReportLab por bibliotecas de gráficos adicionales. El circular 3D es una elección visual; un gráfico plano sería más fácil de interpretar, pero es opcional. No cambiar el formato de exportación sin necesidad.

### REP-13. Resultados extensos, filtros y exportaciones

**Mejora condicionada.** Las consultas tabulares no tienen paginación; los reportes HTML, CSV y PDF recuperan todas las filas. La aplicación es de una escuela, no se justifica implementar colas o procesamiento distribuido. Medir primero con datos representativos. Si se vuelve lento, paginar la vista y conservar la exportación completa de los filtros (o indicar expresamente el límite); no cortar los datos silenciosamente. Probar PDF de cada tipo sin resultados, muchos resultados, textos largos y caracteres españoles. CSV y PDF tienen propósitos diferentes: la tabla PDF utiliza columnas visibles y el CSV conserva todas las columnas definidas. No confundir una columna oculta en HTML con información eliminada del CSV.

Revisar además las fechas de retraso menores de un minuto: las consultas usan `TIMESTAMPDIFF(MINUTE, ...)`, que trunca, mientras `valor_reporte()` contiene una rama de fracciones. Un retraso positivo menor de un minuto puede aparecer como 0 min. Si se quiere usar la etiqueta "Menos de 1 min", calcular minutos a partir de segundos con precisión suficiente y ajustar gráficos y pruebas; si se prefiere mostrar minutos enteros, no presentar el cero como devolución a tiempo (el campo `cumplimiento` ya los distingue). No redondear los plazos de sanción con ese valor de presentación.

## 4. Seguridad, formularios, navegación y errores HTTP

Archivos: `presentacion/seguridad.py`, `formularios.py`, `navegacion.py`, `errores_http.py`, `filtros_plantillas.py`, `presentacion/controladores/personas_usuarios/controlador_acceso.py`, `controlador_cuenta.py`, `servicios/personas_usuarios/servicio_acceso.py`, `dominio/gestion_personas_usuarios/sesion.py`.

### SEG-01. Mantener las dos validaciones de autorización

**Conservar.** `requiere_permiso()` controla la ruta HTTP; el servicio comprueba también los permisos a partir de la cuenta real antes de escribir. No son duplicaciones innecesarias: un servicio puede tener otros consumidores y el estado de la cuenta puede cambiar. Mantener CSRF en POST/PUT/PATCH/DELETE, `compare_digest()`, renovación de tokens al iniciar sesión, hash de sesión en MySQL y cierre de sesiones al cambiar credenciales o roles. El formulario nunca debe recibir la contraseña ni el token de sesión de la base de datos. El bloqueo del usuario por sanciones no significa bloquear el inicio de sesión.

### SEG-02. Los archivos estáticos provocan consultas de sesión

**Corrección de rendimiento y comportamiento.** `seguridad.py:72–92` incluye `static` entre rutas públicas, pero si existe `id_usuario` en la cookie, primero consulta la cuenta activa y valida la sesión. Cada CSS, JS y logo de una página autenticada puede producir las mismas lecturas de cuenta, sesión y fecha. Además, puede renovar la actividad por cargar archivos estáticos, y si falla MySQL un archivo público también puede fallar.

Excluir tempranamente `request.endpoint == 'static'` dentro de `recuperar_sesion()`, después de inicializar `g.usuario = None`. Mantener el `after_request` con las cabeceras de seguridad. No excluir rutas de datos ni operaciones POST. Los recursos estáticos son públicos por diseño, no deben contener secretos.

```python
@app.before_request
def recuperar_sesion():
    g.usuario = None
    if request.endpoint == 'static':
        return None
    # Mantener todas las validaciones de las rutas de aplicación.
```

Prueba: pedir CSS con una cookie válida, vencida y con un servicio de acceso que registra llamadas; verificar cero consultas de sesión y las cabeceras originales. Las páginas privadas deben continuar verificando identidad y permisos.

### SEG-03. Reducir lecturas innecesarias al validar una sesión

**Simplificación.** `ServicioAplicacionAcceso.validar_sesion()` (82–99) consulta sesión y después la fecha de MySQL incluso si la sesión no existe. Retornar `False` si no existe antes de pedir la fecha. Para casos existentes, considerar recuperar el tiempo del servidor junto con la sesión si se justifica y no complica la entidad. No reemplazar el reloj SQL con el del navegador. No cerrar la sesión de otra cuenta como efecto de una comprobación de pertenencia fallida; distinguir no pertenencia de vencimiento.

Mantener los límites actuales de 30 minutos de inactividad y 8 horas de duración máxima, con actualización de actividad cada minuto (`sesion.py:10–12`). No cambiar el tiempo máximo sin una decisión de negocio. Probar las fronteras exactas y la revocación por cambio de credenciales.

### SEG-04. Protección de intentos de acceso

**Conservar con una limitación conocida.** `LimitadorIntentos` vive en memoria y utiliza un cerrojo. El servicio aplica cinco intentos por usuario y veinte por origen, durante el periodo configurado. El bloqueo se pierde al reiniciar y no es compartido por varios procesos. Es suficiente como solución sencilla para el servidor local; no prometer que constituye una protección distribuida.

La activación de cuenta (`controlador_cuenta.py:77–88`, `servicio_cuenta.py:75–91`) no tiene un limitador equivalente. El código de activación tiene alta entropía (`token_urlsafe(32)`), vence y se consume una vez, por lo que no debe afirmarse que es fácilmente adivinable. Si el sistema se publica en red, reutilizar una limitación moderada por origen para la activación, y revisar intentos de cambio de contraseña. Evitar añadir tablas o servicios de seguridad para un proyecto local solo por anticipación. Mantener mensajes que no revelen la existencia de una cuenta.

### SEG-05. Caché, HTTPS y archivos sensibles

**Mejora necesaria al publicar y útil también localmente.** La pantalla que muestra el código temporal ya envía `Cache-Control: no-store, private` (controlador_cuenta.py:97–105). Extender la protección a páginas y exportaciones autenticadas que contienen información personal o del préstamo, sin impedir la caché de CSS e imágenes públicas. El servidor se inicia por defecto en `127.0.0.1`; no habilitar `SESSION_COOKIE_SECURE` en HTTP local, porque impediría conservar la sesión. Habilitarlo en un despliegue HTTPS. Mantener `HttpOnly`, `SameSite=Lax`, CSRF y CSP; no desactivarlas para resolver problemas de presentación.

La aplicación usa `root` por defecto en `conexion_mysql.py` y `run.ps1`. Para uso real utilizar un usuario MySQL con los permisos mínimos que necesitan las tablas de aplicación. La creación de bases, datos de prueba y migraciones pueden necesitar otro usuario. No registrar contraseñas o hashes en logs, ni versionar `.env`, `clave_sesion.txt`, `config.local.*` o datos reales. Las credenciales de demostración publicadas solo deben usarse en la base ficticia.

### SEG-06. Recuperación de formularios: un identificador por formulario

**Corrección.** `recuperar_formulario_tras_error()` (18–47) utiliza un mapa especial de tres endpoints y `_formulario` para los demás. `base.html:129` envía la ruta actual, valores y errores a `aplicacion.js`. `esFormularioRecuperado()` compara destino e identificador. Si dos formularios comparten una ruta y no tienen identificador, se pueden recuperar en ambos. Ya se detectó en mantenimiento y edición de cuentas.

Establecer `action` explícito para cada POST y `_formulario` para formularios que comparten ruta o se muestran en la misma ficha (incluir el ID de detalle cuando corresponda). Usar una sola convención de identificadores generada por el controlador y la plantilla; eliminar el mapa especial solo después de que todos sus consumidores tengan el identificador correcto. Mantener la recuperación de campos múltiples, no repetir la escritura, no recuperar claves, CSRF, confirmaciones ni códigos de activación. Actualmente `activar_cuenta` maneja sus errores por separado; si se integra al decorador, excluir explícitamente `codigo` para no exponerlo en el JSON de recuperación. Para selecciones dinámicas recuperar solo datos necesarios y volver a comprobar disponibilidad.

### SEG-07. Mensajes de campo sin clasificador complejo

**Simplificación.** `_asociar_mensaje_al_campo_del_formulario()` (54–96) busca palabras en el mensaje, normaliza tildes y tiene casos particulares para DNI/CUI y observaciones por detalle. Es una heurística; el mensaje de una observación puede asignarse al primer detalle seleccionado aunque el error pertenezca a otro.

Conservar el mensaje general y la asociación cuando sea inequívoca. Cuando una validación de varios detalles pueda proporcionar el campo concreto, utilizar ese identificador. Para errores ambiguos, mostrar el mensaje general y no marcar un campo equivocado. No crear una taxonomía de excepciones ni un framework de formularios solo para resolverlo. Mantener las funciones `valor_formulario()`, `error_campo()` y `generar_id_del_campo()` utilizadas por las macros.

### SEG-08. Navegación y respuestas HTTP

**Conservar y corregir.** `navegacion.py` limita `volver` al listado de préstamos y admite solo `q`, `estado`, `pagina`. Es correcto: impide redirecciones a destinos externos. Reutilizar `obtener_url_del_detalle_de_prestamo()` en ampliaciones y sanciones; no utilizar `request.path` como retorno de un POST fallido. Los formularios de otros módulos deben regresar a su propia ruta GET explícita. Eliminar `window.history.back()` en situaciones en las que se pueda volver a un formulario POST; usar enlace determinista a la ficha/listado. Para errores generales sin origen fiable, un enlace a Inicio es suficiente.

`errores_http.py:28–41` reconstruye una respuesta HTML desde código y descripción de `HTTPException`, pero no conserva cabeceras propias de la excepción (por ejemplo `Allow` de 405). Conservar la respuesta de `error.get_response()` y reemplazar el cuerpo con la plantilla de error, sin perder el código ni las cabeceras; verificar `Content-Type`. Mantener los manejadores de `Conflicto` 409, `NoEncontrado` 404, permisos 403 y MySQL 503. Para endpoints JSON de búsqueda o previsualización devolver JSON de error conforme a su contrato, sin hacer que el cliente intente interpretar HTML. No mostrar detalles internos de errores técnicos al usuario.

## 5. Interfaz HTML, CSS y JavaScript

Se revisaron las 23 plantillas Jinja, `aplicacion.js` (325 líneas), `prestamo.js` (585 líneas), `estilos.css` (2727 líneas), `prestamo.css` (156) y `graficos_reportes.css` (35). Esta revisión es estática, no equivale a una prueba visual completa en navegador.

### UI-01. Los filtros automáticos de recursos no se ejecutan

**Corrección confirmada por comparación de código.** En `vista_administracion_recursos.html:37,46`, los `select` tienen `data-filtrar-al-cambiar`. En `aplicacion.js:180` se busca `[data-filtrarFilasPorBusqueda-al-cambiar]`. Los nombres no coinciden.

```javascript
document.querySelectorAll('[data-filtrar-al-cambiar]').forEach(selector => {
  selector.addEventListener('change', () => selector.form.requestSubmit());
});
```

El filtro manual sigue siendo útil. Verificar que al cambiar categoría o estado se mantengan los demás filtros y que el formulario se envíe una sola vez. No renombrar los atributos HTML a nombres mezclados de camelCase y guiones.

### UI-02. La búsqueda de la matriz de políticas tampoco se activa

**Corrección confirmada.** `vista_politica_prestamo.html:75` utiliza `data-filtrar-filas="politicas-matriz"`. `aplicacion.js:254` busca `[data-filtrarFilasPorBusqueda-filas]`, pero internamente utiliza `campo.dataset.filtrarFilas` (257, 262). La función ya existe: no hace falta escribir otra.

Cambiar el selector a `[data-filtrar-filas]`. Mantener el manejo de tildes con `normalizarBusqueda()`, verificar que "Limpiar búsqueda" restaure las filas y no deshaga ediciones pendientes de guardar. Asegurar que los datos de cada fila sigan escapados por Jinja.

### UI-03. Guardar cambios después de recuperar un formulario fallido

**Corrección.** `aplicacion.js:12–27` recupera los valores antes de inicializar los formularios con `data-guardar-modificada` (148–158). En la matriz de políticas, la comparación inicial se construye a partir de los valores recuperados, no de los datos persistidos. Por eso el botón Guardar puede quedar oculto aunque la operación falló y esos valores aún no se han guardado.

Si `esFormularioRecuperado(formulario)` es verdadero, mantener el botón visible hasta que se guarde correctamente o se recargue la ficha. Para formularios normales, conservar la lógica de detectar modificaciones. No mezclar los valores de celdas diferentes: cada celda debe tener un identificador y destino explícito. Probar conflicto de versión, error de validación y reintento.

### UI-04. Estimaciones del plazo frente a las reglas del dominio

**Simplificación.** `prestamo.js:174–209` repite parte del cálculo de horario, días habilitados y plazos de `PoliticaPrestamo` / `HorarioAtencion`. La interfaz indica que son estimaciones y el servidor las confirma, lo cual es apropiado. Sin embargo, el reloj local del dispositivo, una página abierta durante mucho tiempo o cambios de política pueden desfasar el resultado. El botón también depende de ese reloj para habilitar el registro.

No trasladar la autorización a JavaScript. Mantener una estimación claramente identificada, recalcular al cambiar la selección y mostrar que la fecha definitiva la calcula el servidor. Si se necesita una previsualización exacta, reutilizar las consultas y validaciones del servicio existente; no introducir una segunda implementación de la política ni otro motor de reglas. No hacer una petición por cada tecla o por cada bien sin necesidad. Probar cambio de día, cierre de atención y fecha de entrega después de seleccionar bienes. Permitir reintentar cuando el horario cambie en una página que quedó abierta.

### UI-05. Recuperación de datos dinámicos y campos condicionales

**Corrección transversal.** La devolución usa `data-fila-devolucion` y activa la observación y evaluación de daño según los bienes seleccionados (`aplicacion.js:68–95`). La confirmación de daño usa 97–107. La reserva clona filas y activa campos de integrantes (274–315). Conservar esos mecanismos, pero adaptar los campos condicionales a los acuerdos de controladores y sanciones: ocultar y deshabilitar campos ajenos al tipo de regularización, no restaurar confirmaciones sensibles, y no exigir campos de un detalle que no se está devolviendo.

La restauración de solicitante e integrantes de préstamos hace búsquedas asíncronas (556–583 de `prestamo.js`) y puede no encontrar a una persona que ya cambió de estado. Mostrar claramente cuáles selecciones se restauraron y cuáles deben volver a elegirse; no confirmar silenciosamente una solicitud incompleta. Mantener los controles de disponibilidad y cupo del servicio.

### UI-06. Búsquedas asíncronas

**Conservar.** `prestamo.js` utiliza `AbortController`, demora de 250 ms y comprueba que la respuesta aún corresponde al término buscado. No eliminar esas comprobaciones ni sustituir la creación de elementos y `textContent` por `innerHTML` con datos provenientes de usuarios. Las funciones de búsqueda de personas y bienes se parecen, pero tienen diferentes reglas, selección y tratamiento de resultados. No crear una biblioteca genérica de buscadores solo para reducir líneas. Revisar coherencia de estados de carga, mensaje de sesión vencida (respuesta no JSON), error de red y reintento.

### UI-07. Texto visible, menús y formularios secundarios

**Aplicar acuerdos anteriores.** No repetir en cada panel instrucciones que ya muestra la regla, ni ofrecer acciones que el servicio siempre rechaza. Mantener la acción principal y las operaciones secundarias de préstamo, reserva, sanción e inventario según el estado y permiso. Eliminar los encabezados heredados "Incidencia" donde ahora corresponde "Sanción"; conservar el término en el historial de incidencias antiguas. Revisar en particular `vista_sancion.html`, `vista_prestamo.html`, `vista_solicitudes_ampliacion.html`, `vista_bien_material.html`, `vista_cuenta.html`, `vista_persona.html` y `vista_politica_prestamo.html` de acuerdo con los MD previos.

Conservar las macros de campos, CSRF, tarjetas e insignias en `parciales/formularios.html` y `parciales/componentes.html`. Revisar que las macros llamadas estén importadas; por ejemplo, el error ya detectado de `campo_de_formulario` en la recuperación del bien original. No añadir una nueva capa de componentes de interfaz.

### UI-08. CSS y accesibilidad

**Simplificación limitada.** La inspección de reglas CSS encontró declaraciones idénticas de `background` y `color` en `.boton-tema` de `estilos.css` (1016 y 2661). Revisar la cascada y las reglas de tema antes de consolidarlas. No retirar reglas por el solo hecho de que un selector aparezca varias veces, pues pueden ser sobrescrituras de tamaño, modo oscuro o media queries. No cambiar el diseño visual general.

`estilos.css` es grande, pero no es por sí mismo un error. Conservar `prestamo.css` y `graficos_reportes.css`, ya separados por función. Organizar secciones del CSS por navegación, formularios, tablas, estados, paneles y adaptaciones de pantalla; retirar solo selectores demostrablemente sin uso. Mantener contraste, foco de teclado, etiquetas de campos, mensajes accesibles, `aria-expanded`, controles de menú móvil y diálogos. Comprobar pantalla de portátil, ventana estrecha, móvil, modo claro/oscuro, y teclado. No sustituir el tema por otro framework.

## 6. Arranque, configuración y documentación de instalación

Archivos: `app.py`, `run.ps1`, `requirements.txt`, `.gitignore`, `README.md`, `docs/GUIA_INSTALACION.md`, `docs/MANUAL_POR_ROL.md`, `docs/DESCRIPCION_Y_REQUISITOS.md`.

### ARR-01. `run.ps1` sobrescribe la configuración del usuario

**Corrección confirmada.** Las líneas 41–48 fijan `DB_HOST`, `DB_PORT`, `DB_USER` y `DB_NAME` y siempre solicitan `DB_PASSWORD`, incluso si esas variables ya estaban definidas. Esto contradice el README y la guía, que indican que se puede definir la base real y la configuración en el entorno. En particular, un usuario que definió `DB_NAME=prestamos_escuela` y ejecuta el script termina apuntando a `prestamos_escuela_pruebas`.

Mantener el arranque completo con un único comando `run.ps1`. Respetar valores previamente definidos y asignar predeterminados solo cuando falten. Solicitar la contraseña de manera segura solo cuando no se haya definido; distinguir variable ausente de contraseña vacía deliberada. No imprimirla. Limpiar la contraseña creada por el propio script en `finally`; si estaba definida previamente, respetar la configuración original del usuario. No añadir modos web/procesador separados.

Ejemplo de la parte de configuración (adaptar al script completo existente):

```powershell
if (-not $env:DB_HOST) { $env:DB_HOST = '127.0.0.1' }
if (-not $env:DB_PORT) { $env:DB_PORT = '3306' }
if (-not $env:DB_USER) { $env:DB_USER = 'root' }
if (-not $env:DB_NAME) { $env:DB_NAME = 'prestamos_escuela_pruebas' }
$claveSolicitada = -not (Test-Path Env:DB_PASSWORD)
if ($claveSolicitada) {
    $clave = Read-Host 'Contrasena de MySQL' -AsSecureString
    $env:DB_PASSWORD = [Net.NetworkCredential]::new('', $clave).Password
}
```

`config.local.ps1` se menciona en la guía, pero el script actual no lo carga. Preferir actualizar la guía para usar variables de entorno, en vez de ejecutar automáticamente otro script local. Si se decide conservar ese archivo de configuración, documentar explícitamente cómo cargarlo y dar prioridad a valores ya definidos. No incorporar contraseñas reales en Git.

### ARR-02. Entorno virtual y dependencias

**Conservar con mejora.** `run.ps1:10–39` crea el entorno virtual e instala dependencias si no existe o hay una marca `instalacion-pendiente`. La marca permite reintentar una instalación fallida; no es necesario añadir un gestor de entornos. Un entorno ya creado no actualiza automáticamente las dependencias si cambia `requirements.txt`. El README ya da un comando de actualización manual. Mantener esa explicación o comprobar un hash del archivo solo si se necesita automatizar la actualización. No instalar todas las dependencias al iniciar cada vez.

`requirements.txt` contiene tres dependencias principales (Flask, mysql-connector-python, reportlab) y versiones fijadas de dependencias transitivas. Conservar la reproducción de versiones probadas. No retirar versiones o elegir números nuevos sin comprobar instalación y compatibilidad con las versiones de Python admitidas. No pude verificar la instalación de estas versiones en el entorno actual. Si se decide reducir el archivo a dependencias directas, generar y probar el entorno antes de sustituirlo. Alinear la versión mínima de Python y MySQL de la guía con las características SQL usadas y las versiones realmente probadas.

### ARR-03. Clave de sesión y configuración de pruebas

**Corrección.** `create_app()` llama siempre a `obtener_clave_de_sesion_flask()` (115) antes de `app.config.update(config or {})` (122). Aunque una prueba pase `SECRET_KEY`, se puede crear o leer `clave_sesion.txt` innecesariamente. Dar prioridad a la clave explícita de configuración, después a `FLASK_SECRET_KEY`, después al archivo local. Validar que la clave elegida no esté vacía. Evitar que dos procesos inicialicen claves distintas si se publica con varios procesos; para uso en red suministrar una clave estable mediante configuración segura. No hacer pública la clave ni regenerarla en cada arranque.

### ARR-04. Construcción de servicios y controladores

**Conservar.** `crear_servicios_de_vencimientos()`, `crear_servicios()`, `registrar_controladores()` y `create_app()` (69–136) son funciones sencillas con responsabilidades diferentes. El procesador utiliza únicamente los cuatro servicios de revisión de vencimientos; no necesita construir controladores ni reportes. Mantener la fábrica de aplicación para pruebas; no crear un contenedor de dependencias ni duplicar manualmente todas las instancias de repositorios.

El conteo de Inicio de `controlador_inicio.py:23–27` usa `len(consultar_solicitudes_ampliacion('PENDIENTE'))` con un listado limitado a 200. Aplicar el método de conteo SQL acordado en repositorios. La consulta de Inicio debe ser de lectura y no provocar rechazos de solicitudes como efecto secundario de mostrar un contador. Conservar el filtrado por DNI para los contadores propios.

### ARR-05. Procesador de vencimientos

**Aplicar simplificación ya acordada.** `ServicioAplicacionProcesador` tiene un solo método sin estado. Sustituirla por la función `procesar_revision_de_vencimientos(operaciones)` en el mismo módulo, conservando el registro de la operación que falló y el resultado `ok` / `error` si las pruebas lo necesitan. Adaptar `app.py` y sus consumidores; no crear un repositorio o entidad de procesador. Mantener `procesar_vencimientos()` con `GET_LOCK`, cuyo alcance depende de la conexión MySQL abierta. El código actual toma un bloqueo por base, no uno por servicio.

```mermaid
flowchart TD
    A[python app.py / run.ps1] --> B[iniciar_sistema]
    B --> C[Servidor web]
    B --> D[Hilo de vencimientos]
    D --> E[GET_LOCK por base de datos]
    E -->|Obtenido| F[Préstamos vencidos]
    F --> G[Sanciones]
    G --> H[Reservas expiradas]
    H --> I[Solicitudes improcedentes]
    I --> J[Cerrar conexión y liberar bloqueo]
    E -->|No obtenido| J
    J --> K[Esperar 30 segundos o señal de cierre]
    K --> E
```

Conservar la independencia de las cuatro operaciones: una excepción no debe impedir que se ejecuten las siguientes. No quitar el cerrojo MySQL ni convertir el procesamiento en cuatro tareas simultáneas. `Thread` y `Event` ya están justificados; no incorporar Celery, Redis, cron o una cola externa. Revisar que la web y el procesador utilicen la misma configuración efectiva de MySQL cuando se suministre una configuración explícita. El procesador no debe quedarse apuntando a una base de pruebas distinta. El cierre debe señalar `detener` y esperar a que termine el hilo; comprobar fallos de conexión y arranque. No prometer que el cierre sea instantáneo si una consulta MySQL está bloqueada.

### ARR-06. Servidor local y publicación real

**Conservar.** El arranque utiliza Flask local en `127.0.0.1` y `use_reloader=False` (146–149), lo cual evita duplicar el procesador por recarga automática. `ManejadorSinVersion` sustituye la cabecera de versión del servidor; no es una protección completa de despliegue. No eliminarlo por tener un solo método. Para una exposición local, el arranque actual es suficiente; publicar en red requiere un servidor de producción, HTTPS, clave segura, usuario MySQL restringido y comprobación de sesiones. No añadir esos mecanismos como requisitos del prototipo local. Verificar que no se exponga el modo de depuración a usuarios remotos.

### ARR-07. Actualizar documentación después de implementar

**Corrección documental pendiente.** El README (56–70) y el manual por rol (117–118, 172–174) todavía describen la sanción grave como obligatoriamente sujeta a plazo y regularización para el cierre, y resaltan solo el levantamiento de muy graves por el administrador. Una vez aplicado el acuerdo de sanciones, explicar claramente la diferencia entre cumplimiento automático (plazo + regularización) y levantamiento administrativo anticipado (regularización + justificación, administrador no participante). El encargado solo levanta leves.

Actualizar también los comandos de instalación, configuración de la base, nombres de métodos que se explican, decisiones de ampliaciones, manejo de reservas, y los dos diagramas oficiales. No actualizar una guía como si una modificación pendiente ya se hubiera implementado. Los comandos para ejecutar las pruebas deben coincidir con la instalación real. No documentar `config.local.ps1` como carga automática si el script no lo hace.

## 7. Herramientas de inicialización y migración

Archivos: `herramientas/crear_administrador.py`, `migrar_mantenimiento.py`, `migrar_prestamos.py`, `migrar_sanciones.py`.

### HER-01. Creación del primer administrador

**Conservar.** Es una herramienta de instalación que tiene consumidores externos al servidor. No debe considerarse código muerto por no aparecer como ruta Flask. Utiliza el servicio de cuenta y exige `DB_NAME` explícito. Mantener el registro de persona nueva cuando corresponde, el bloqueo de inicialización simultánea, el rol administrador y la generación del código temporal. No permitir crear administradores mediante un argumento de línea de comandos después de que existan cuentas. No almacenar el código en texto plano en MySQL ni imprimirlo en logs persistentes; mostrarlo al operador de instalación como dato temporal.

### HER-02. Migraciones no son parte del flujo de negocio actual

**Conservar de forma separada mientras se necesiten bases antiguas.** `migrar_mantenimiento.py` copia hechos de `mantenimiento_bien` al historial, `migrar_prestamos.py` transforma reservas y participantes, y `migrar_sanciones.py` archiva las antiguas incidencias. Las tres son herramientas manuales, no servicios que deban ejecutarse cada vez que arranca el sistema.

Si se decide usar exclusivamente una base nueva sin datos antiguos, se pueden archivar fuera del flujo normal y actualizar la guía. No borrar scripts, datos históricos, valores del historial ni pruebas de migración mientras exista una base que se deba conservar. No crear una cuarta herramienta de migración genérica. Comprobar qué base realmente utiliza el equipo antes de retirar compatibilidad.

### HER-03. DDL no es una transacción de aplicación normal

**Riesgo de migración.** `migrar_prestamos.py:79–122` y `migrar_sanciones.py:90–95` ejecutan DDL (`ALTER TABLE`, `RENAME TABLE`) dentro de `abrir_sesion(guardar_cambios=True)`. MySQL hace confirmaciones implícitas alrededor de muchas operaciones DDL; un `rollback()` de Python no garantiza devolver todo el esquema a la versión anterior. Los scripts ya detectan tablas temporales y archivadas; conservar esos controles.

Ejecutar migraciones solo en una copia respaldada y con web/procesador detenidos. Antes de migrar, verificar el nombre de la base y el esquema esperado; comprobar conteos y relaciones al finalizar. En caso de fallo no repetir ciegamente ni borrar tablas `_legacy` o `_nueva`. Los scripts necesitan instrucciones de recuperación verificadas. No modificar las tablas del esquema nuevo sin revisar los scripts que extraen sus definiciones.

### HER-04. Migración de mantenimiento y esquema nuevo

**Corrección de usabilidad de herramienta.** `migrar_mantenimiento()` (58–80) ejecuta `SELECT * FROM mantenimiento_bien` directamente. En una instalación nueva esa tabla no existe. El comando está destinado a una base anterior y la guía ya lo indica; añadir una verificación previa o un mensaje claro de que no corresponde migrar el mantenimiento de una base nueva. Mantener la idempotencia de los eventos migrados y la tabla antigua hasta comprobar el resultado. No añadir la tabla de mantenimiento al esquema nuevo para que la migración pueda ejecutarse.

### HER-05. Instalación de demostración y base real

**Conservar el criterio del MD SQL.** Separar el esquema oficial de los datos ficticios si se aprueba ese cambio, y mantener instrucciones comprobables para importar ambos. Los datos de prueba contienen cuentas y estados históricos; no se deben cargar en una base real ni utilizar para resolver inconsistencias mediante eliminaciones masivas. Si se introducen identificadores obligatorios, restricciones nuevas, columnas eliminadas o relaciones compuestas, adaptar datos de prueba y migraciones a la vez. No activar automáticamente los scripts de migración desde `app.py` o `run.ps1`.

## 8. Pruebas y detección de código sin uso

### PR-01. Resultado real de la comprobación de la versión actual

Se extrajo el ZIP exacto en un directorio temporal. Se contabilizaron 125 archivos `.py`, incluidas las pruebas. Hay 166 métodos de prueba declarados (64 unitarios y 102 de integración). Se ejecutó:

```bash
python -m unittest discover -s tests -v
python -m compileall -q .
node --check presentacion/static/aplicacion.js
node --check presentacion/static/prestamo.js
```

También se analizó la sintaxis de las plantillas mediante `jinja2.Environment().parse()` y se inspeccionaron sus formularios POST para comprobar que las macros o tokens CSRF estuvieran presentes en el código.

| Comprobación | Resultado |
|---|---|
| Python: compilación de archivos | Correcta. |
| Jinja: análisis de sintaxis | Correcto. No equivale a renderizar rutas con contexto real. |
| JavaScript: sintaxis de ambos archivos | Correcta. No demuestra que los selectores coincidan ni que el navegador ejecute correctamente la lógica. |
| Pruebas unitarias efectivamente ejecutadas | 38 correctas, ninguna falló. |
| Descubrimiento total de unittest en este entorno | 46 entradas: 38 pruebas correctas y 8 errores de importación de módulos. |
| Pruebas no ejecutadas | 26 unitarias y 102 de integración, porque ocho módulos no se pudieron importar. |
| MySQL, aplicación Flask, navegador y PowerShell | No se ejecutaron de extremo a extremo. |

Faltan Flask, Werkzeug y mysql-connector-python en el entorno. No hay servidor MySQL ni PowerShell accesibles. ReportLab y Jinja2 sí se pueden importar. No se instalaron dependencias ni se utilizó una base real. No interpretar los ocho errores de importación como ocho funcionalidades defectuosas. Tampoco declarar que las 166 pruebas pasaron.

| Módulo de pruebas unitarias | Métodos | Ejecutadas correctamente |
|---|---:|---:|
| `test_cabeceras_y_arranque.py` | 7 | Bloqueado por importación |
| `test_graficos_reportes.py` | 1 | 1 |
| `test_presentacion_reportes.py` | 15 | Bloqueado por importación |
| `test_procesador.py` | 2 | 2 |
| `test_reglas_cierre.py` | 13 | 13 |
| `test_reglas_reserva.py` | 10 | 10 |
| `test_reglas_sancion.py` | 9 | 9 |
| `test_roles_fijos.py` | 4 | Bloqueado por importación |
| `test_tipos_persona.py` | 3 | 3 |
| Total | 64 | 38 |

Los cinco módulos de integración son `test_cierre_mysql.py` (47), `test_csrf.py` (3), `test_pantalla_roles_fijos.py` (3), `test_pantallas_cierre.py` (9), `test_sanciones_mysql.py` (40). Algunos de sus casos crean y eliminan bases de prueba y requieren `TEST_MYSQL_PORT` y configuración de acceso de pruebas. Nunca apuntar la suite a una base real.

### PR-02. Pruebas que deben cambiar con los acuerdos anteriores

**Corrección necesaria al implementar.** No eliminar una prueba solo porque falla con la nueva implementación. Cambiar la expectativa cuando se haya aprobado un cambio de negocio, y conservar las demás comprobaciones. Casos concretos:

| Prueba actual | Acción al aplicar los acuerdos |
|---|---|
| `test_reparacion_no_acorta_sancion_grave` | Mantener que reparar no cumple automáticamente una grave antes del plazo. Adaptar o añadir casos para que el administrador pueda levantarla y el encargado no. |
| `test_recuperacion_original_conserva_el_periodo_grave` | Mantener la fecha y duración históricas; distinguir el levantamiento administrativo. |
| `test_muy_grave_solo_admin_sin_cierre_automatico` | Conservar. |
| `test_consulta_de_solicitudes_rechaza_vencidas_sin_procesador` | Adaptar si se aprueba que las consultas sean de solo lectura; probar el procesador y la validación de una aprobación improcedente. |
| `test_ampliacion_directa_rechaza_solicitud_pendiente_del_mismo_detalle` | Adaptar si se aprueba que con una solicitud pendiente se deba resolver esa solicitud y no ampliar directamente. |
| Pruebas de `consultar_condiciones_prestamo()` | Migrar la comprobación de cupo a la consulta vigente, antes de retirar el método. |
| Pruebas del procesador | Adaptar la llamada de clase a función; conservar orden y aislamiento de errores. |
| Pruebas de roles, sesiones, CSRF, concurrencia y migraciones | Conservar. |

El levantamiento grave anticipado es el acuerdo más reciente. Las restricciones de ampliación propia y la eliminación de datos históricos deben confirmarse según los documentos anteriores. No adaptar las pruebas a un comportamiento que todavía no fue aprobado.

### PR-03. Candidatos concretos a simplificar o retirar

La búsqueda de referencias en Python, plantillas y JavaScript ayuda a encontrar candidatos, pero no demuestra por sí sola que un método no tenga consumidores. Los nombres se pueden usar mediante protocolos, callbacks, registro de rutas, decoradores, métodos heredados, scripts ejecutados desde consola o importaciones dinámicas. No eliminar métodos privados únicamente porque se llaman una vez.

| Elemento | Decisión |
|---|---|
| `ServicioAplicacionProcesador` | Convertir en función según el acuerdo de servicios. |
| `consultar_condiciones_prestamo()` | Retirar tras adaptar pruebas y contratos. |
| `consultar_solicitudes_de_ampliacion_del_prestamo()` | Integrar en la consulta general con filtro, según acuerdo. |
| `guardar_cambios_sancion()` | Retirar como operación pública tras adaptar recuperación del original. |
| `CuentaAcceso` y propiedades delegadas | Revisar integración en `UsuarioSistema`; mantener permisos, credenciales y estado de persona. |
| Campos `gradiente`, `ancho` de gráficos | Candidatos a retiro después de verificar consumidores. |
| Parámetro `bloquear` de ficha completa del préstamo | Retirar solo después de confirmar que las escrituras usan consulta operativa con bloqueo. |
| `Persona.validar_elegibilidad()` | No eliminar regla; decidir si la entidad pasa a ser su consumidor normal. |
| Macros de formularios, helpers de SQL, validaciones compartidas | Conservar. |
| Herramientas manuales y tests de migraciones | No tratar como código muerto sin decidir qué bases antiguas se mantienen. |
| `__init__.py`, métodos especiales y contratos | Mantener lo necesario para imports, instancias y tipado; omitir detalles técnicos del UML de exposición cuando no sean de negocio. |

No añadir decoradores, clases de resultado, funciones que solo cambian un nombre ni repositorios genéricos para lograr un número menor de líneas. El objetivo es que el recorrido de una operación se pueda seguir fácilmente con el código real.

### PR-04. Pruebas de aceptación para las revisiones nuevas

Estas son pruebas propuestas, no ejecutadas sobre código refactorizado. Conviene usar `unittest` y las bases temporales existentes, sin introducir otro framework solo para esta revisión.

| ID | Caso | Resultado esperado |
|---|---|---|
| T01 | Falla creación del cursor después de conectar | La conexión se cierra. |
| T02 | Falla segunda escritura de un caso de uso | Se revierten las escrituras de la transacción. |
| T03 | Repositorios relacionados comparten operación | Misma conexión/cursor; sin confirmación intermedia. |
| T04 | Error de duplicado reconocido y error distinto | Solo el error conocido se traduce a mensaje previsto. |
| T05 | Historial de cambio de tipo con `dni_objetivo` y JSON | El contrato coincide y conserva los datos. |
| T06 | Fechas de reporte inválidas, rango invertido y tipo entero | Error de validación controlado. |
| T07 | Reporte entre dos días en Lima | Incluye todo el último día y excluye el siguiente. |
| T08 | Buscar persona por CUI y nombre completo | Búsqueda coherente con la finalidad del reporte. |
| T09 | Buscar integrante de reserva grupal | Encuentra reserva sin duplicar detalles. |
| T10 | Un préstamo con tres bienes / una reserva con tres recursos | Cuenta tres detalles y una cabecera cuando corresponde. |
| T11 | Ampliar el plazo y consultar el historial | Entrega histórica y plazo vigente diferenciados. |
| T12 | Rectificar y volver a devolver un bien | Recepción original rectificada y nueva recepción distinguibles. |
| T13 | Discrepancia de un solo detalle en préstamo de varios bienes | Solo afecta la cronología del bien correspondiente. |
| T14 | Reserva nueva con historial de creación | Un único evento de registro con responsable. |
| T15 | Reserva histórica sin evento de apertura | Evento sintético sin inventar responsable. |
| T16 | Historial consultado mientras se registra devolución | Datos consistentes en la lectura. |
| T17 | Historial propio por titular e integrante | No incluye eventos de préstamos de terceros. |
| T18 | Exportación propia con DNI ajeno en la URL | Sigue usando identidad de la sesión. |
| T19 | CSV con texto que parece fórmula | No se ejecuta como fórmula; acentos y valores normales se conservan. |
| T20 | PDF de cada reporte con 0, 1 y muchas filas, textos largos | Sin errores de formato ni pérdida silenciosa de filas. |
| T21 | Gráficos después de retirar claves sin uso | Conservan totales, leyenda y proporciones. |
| T22 | Devolución tardía por menos de un minuto | No se clasifica como puntual; tiempo mostrado coherente. |
| T23 | Carga de JS/CSS con cookie de sesión | No consulta cuenta/sesión; cabeceras presentes. |
| T24 | Página privada sin sesión o con sesión cerrada | Redirección o error de acceso previsto; no modifica datos. |
| T25 | Token CSRF ausente, incorrecto o Unicode | Rechazo antes de escribir. |
| T26 | Activación, cambio de contraseña y cierre de sesión | Código de un uso y sesiones antiguas invalidadas. |
| T27 | Página autenticada/exportación privada y archivo estático | Política de caché adecuada para cada caso. |
| T28 | Error en uno de varios formularios de la misma ficha | Solo se recupera el formulario correcto, sin secretos. |
| T29 | Error de edición después de un POST de otra acción | El siguiente POST va a su ruta correcta. |
| T30 | Previsualización de ampliación sin detalle existente | JSON de error con código HTTP adecuado. |
| T31 | Acceso GET a una ruta solo POST | 405 conservando `Allow`. |
| T32 | Cambiar categoría/estado en administración de recursos | Se aplica el filtro automático. |
| T33 | Escribir y limpiar búsqueda de matriz de políticas | Filtra y restaura filas. |
| T34 | Guardar política con error y reintentar | Botón Guardar disponible y datos conservados. |
| T35 | Abrir formulario de devolución de varios bienes | Solo campos pertinentes son requeridos. |
| T36 | Ver ficha y lista en móvil y con teclado | Acciones, navegación y foco utilizables. |
| T37 | `run.ps1` con `DB_NAME` y usuario ya definidos | Conserva base y usuario elegidos; inicia aplicación completa. |
| T38 | Primera instalación y fallo al instalar dependencias | Entorno recuperable y mensaje claro. |
| T39 | `create_app` con SECRET_KEY explícita | No necesita crear o leer archivo de clave local. |
| T40 | Dos procesadores en la misma base | Solo uno ejecuta cada revisión bajo bloqueo. |
| T41 | Una revisión falla y la web se detiene | Continúan las otras revisiones; hilo termina al cerrar. |
| T42 | Migración sobre copia de base antigua e interrupción | Detecta situación y conserva información recuperable. |
| T43 | Migración de mantenimiento sobre base nueva | Mensaje claro; no crea tabla obsoleta. |
| T44 | Primera cuenta administradora simultánea | Solo una cuenta inicial válida. |
| T45 | Aplicar nuevos contratos y nombres | Todas las importaciones, rutas, consumidores y pruebas se adaptan. |

Estas pruebas complementan las de los MD de repositorios, servicios, controladores y base SQL; no es necesario duplicar una prueba existente que ya cubre el caso. Reutilizarla y ampliar su expectativa si es necesario.

## 9. Correspondencia UML y código

Se analizaron ambos JSON `.mdj`, sin abrir StarUML ni modificar las posiciones. Se usaron las últimas propuestas disponibles, no los archivos antiguos contenidos dentro de `docs/uml` del ZIP.

| Archivo | Diagramas | Elementos de tipo clase, enum o interfaz con vista visible |
|---|---:|---|
| `modelo_dominio_simplificado.mdj` | 1 | 22 clases y 16 enumeraciones |
| `arquitectura_extendida_nomenclatura_dominio.mdj` | 1 | 59 clases, 16 enumeraciones y 13 interfaces |

Los nombres de todas las clases/enumeraciones/interfaces visibles, salvo `HistorialEstado`, se encontraron como declaraciones de clase en Python. `HistorialEstado` es un concepto del modelo y una tabla SQL; la implementación actualmente utiliza `FilaHistorialEstado` y filas SQL en lugar de una entidad de ese nombre. No añadir una clase vacía solo para satisfacer el diagrama: decidir si el concepto sigue siendo únicamente conceptual o si se justifica una entidad con comportamiento. El contraste automático verificó nombres y métodos declarados directamente, no firmas completas, métodos heredados ni correspondencia semántica.

### UML-01. Desajustes de nombres que ya corresponden a propuestas

| Clase visible en arquitectura | Operación dibujada que no se encontró declarada directamente con ese nombre en el código original |
|---|---|
| `ServicioAplicacionCuenta` | `proponer_nombre_usuario` |
| `RepositorioBienMaterialSQL` | `validar_numero_serie_por_modelo` |
| `ServicioAplicacionPrestamo` | `procesar_prestamos_vencidos`, `validar_operador_no_participante_en_prestamo` |
| `ServicioAplicacionReserva` | `procesar_reservas_vencidas` |
| `ControladorSancion` | `evaluar_falta_en_detalle_prestamo`, `reevaluar_sancion` |
| `ServicioAplicacionSancion` | `evaluar_falta_en_detalle_prestamo`, `reevaluar_sancion` |
| `Reserva` | `calcular_ventana_atencion` |
| `UsuarioSistema` | `puede_acceder`, `tiene_permiso` (hoy en `CuentaAcceso`) |
| `SolicitudAmpliacion` | `validar_pendiente` |

No son necesariamente defectos de los diagramas: varias operaciones corresponden a las refactorizaciones acordadas. La divergencia existe porque el código aún no se ha actualizado. La decisión final debe reflejar los métodos implementados, con nombres `snake_case`, sin inventar firmas o tipos.

### UML-02. Mantener dos diagramas y evitar una tercera actualización anticipada

Actualizar los dos archivos oficiales únicamente después de implementar las refactorizaciones y ejecutar las pruebas. No generar diagramas adicionales, no recuperar los auxiliares técnicos que se ocultaron y no reordenar automáticamente el diseño que el usuario modificó. Conservar relaciones y cardinalidades del dominio; las vistas de relaciones ocultas no deben eliminarse del modelo subyacente. No representar columnas técnicas generadas de MySQL como atributos de dominio. No convertir `None` o multiplicidades de atributos de implementación en ruido del diagrama conceptual.

Si se decide retirar `CuentaAcceso` o convertir el procesador a función, ajustar el extendido de acuerdo con el código final. Los reportes y archivos compartidos no necesitan representarse como un quinto contexto de negocio. Si se incluye su recorrido técnico en el extendido, mostrar únicamente las clases relevantes, sin introducir nuevos conceptos en el modelo conceptual.

Comprobar después de modificar: exactamente un diagrama por archivo, referencias a modelos existentes, clase y métodos públicos que coinciden con código, dependencias correctas, ausencia de vistas superpuestas nuevas, atributos y cardinalidades correctos, relaciones ocultas preservadas. Abrir ambos archivos en StarUML para inspección visual; no se pudo hacer esa comprobación en este entorno. Actualizar los archivos oficiales en `docs/uml/` y retirar de la guía la ambigüedad sobre cuál versión es la vigente. Las copias antiguas pueden conservarse fuera de los dos diagramas oficiales hasta confirmar el reemplazo.

## 10. Orden final de implementación

La revisión de las capas ya está completada en forma estática. Para aplicar las modificaciones, no es aconsejable cambiar de golpe cada archivo siguiendo el orden de los MD. Varias propuestas atraviesan capas y deben quedar consistentes antes de ejecutar el sistema.

| Etapa | Qué implementar y comprobar |
|---|---|
| 1. Seguridad de los datos | Respaldar base existente, preparar base de pruebas, decidir columnas históricas y aplicar restricciones aprobadas con sus consultas de verificación. |
| 2. Base compartida | Contratos de historial, transacciones, manejo de conexión, validaciones y nombres compartidos. |
| 3. Personas y recursos | Aplicar correcciones de persistencia, autorización, cuentas, inventario, mantenimiento y referencias de DNI; probar que no se pierdan datos. |
| 4. Préstamos y control | Aplicar acuerdos conjuntamente: préstamo/entrega, devoluciones, ampliaciones, sanciones e inventario; un único recorrido por operación y transacción. |
| 5. Reportes e historial | Adaptar lecturas y auditoría a la nueva persistencia, conservar exportaciones y corregir cronología. |
| 6. Presentación y seguridad | Rutas explícitas, recuperación de formularios, campos condicionales, selectores JS, permisos y cabeceras. |
| 7. Arranque y herramientas | `run.ps1` respeta configuración; procesador como función; migraciones revisadas; manuales. |
| 8. Verificación | Pruebas unitarias y de integración MySQL, concurrencia, navegador, instalación nueva y migración de una copia antigua. |
| 9. Limpieza y UML | Retirar solo código con consumidores adaptados, corregir documentación, sincronizar y abrir los dos diagramas. |

Prioridad inmediata: BASE-02/06, REP-07/08/09, SEG-02/06/08, UI-01/02/03, ARR-01/03, más las correcciones de alta prioridad de los MD anteriores (sanciones históricas, recepción propia, pérdida, ampliaciones, integridad del inventario). Las mejoras de rendimiento, índices, despliegue y presentación deben verificarse, no asumirse necesarias para el proyecto local.

## 11. Qué se hizo y qué no se hizo

- Se inspeccionaron los archivos del ZIP, los contratos, las consultas y sus consumidores, los dos diagramas seleccionados y los documentos de acuerdos anteriores. Se ejecutaron las comprobaciones de sintaxis y las 38 pruebas unitarias que pudieron cargarse.
- Se identificaron correcciones de funcionamiento, simplificaciones que no añaden arquitectura y propuestas condicionadas a decisión o medición. Los ejemplos son guías de modificación, no parches aplicados.
- No se modificó el código Python, SQL, HTML, CSS, JavaScript, PowerShell ni los UML originales. No se ejecutó la aplicación con MySQL, Flask, navegador ni PowerShell; las garantías de integración y visuales siguen pendientes.
- Esta revisión no garantiza ausencia de otros errores, especialmente concurrentes. Es una revisión estática integral de los módulos pendientes, con comprobaciones parciales ejecutables en el entorno disponible. La última revisión de código sin uso y la correspondencia semántica completa de UML deben repetirse sobre la versión ya refactorizada.
