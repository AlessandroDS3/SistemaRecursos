# SistemaRecursos: correcciones y observaciones de los repositorios

## 1. Objetivo y alcance

Documento de implementación que reúne las cuatro revisiones de repositorios realizadas sobre `rediseno-y-cierre-pendientes-fd3f50f.zip`. Su propósito es simplificar el código de persistencia, mantener la correspondencia entre el dominio y los repositorios y facilitar el seguimiento de las operaciones durante la exposición del proyecto.

No se trata de reescribir el sistema ni de implementar un repositorio genérico. Se conservan MySQL, las entidades, las reglas acordadas y la estructura de los cuatro contextos.

| Contexto | Repositorios que se conservan |
|---|---|
| Personas y usuarios | `RepositorioPersonaSQL`, `RepositorioCuentaSQL`, `RepositorioAccesoSQL` |
| Recursos | `RepositorioRecursoSQL`, `RepositorioBienMaterialSQL` |
| Préstamos | `RepositorioPrestamoSQL`, `RepositorioReservaSQL`, `RepositorioAmpliacionPrestamoSQL` |
| Control | `RepositorioPoliticaPrestamoSQL`, `RepositorioSancionSQL` |

También se revisa `RepositorioSQL`, que es la base compartida. Los repositorios de reportes e historial especializados quedan fuera de esta revisión, salvo las consultas afectadas por cambios en los datos de auditoría.

Documentos complementarios:

- `ajustes_sanciones_y_levantamiento.md`: reglas y flujo de sanciones.
- `ajustes_controladores_cuatro_contextos.md`: correcciones de presentación y controladores.
- `ajustes_servicios_cuatro_contextos.md`: correcciones de los servicios.
- `guia_nombres_orden_y_seguimiento_revisada.md`: nomenclatura acordada.

**Criterio de aplicación.** Los fragmentos de código siguientes son objetivos de refactorización, no archivos completos para sustituir sin revisar. Los nombres actuales se identifican para poder buscarlos en el ZIP. Las propuestas de simplificación deben adaptarse junto con contratos, consumidores y pruebas. No se modifica Python, SQL ni UML en este documento.

### 1.1. Qué corresponde a cada capa

| Capa | Responsabilidad |
|---|---|
| Controlador | Recibir solicitudes, recuperar formularios y mostrar respuestas. |
| Servicio | Coordinar permisos, casos de uso, transacciones y reglas que afectan a varias entidades. |
| Dominio | Representar entidades, validar sus condiciones y calcular sus cambios. |
| Repositorio | Consultar, bloquear y persistir los datos; comprobar escrituras condicionadas y traducir errores de integridad. |
| MySQL | Mantener restricciones de unicidad, referencias e integridad; confirmar o revertir transacciones. |

No trasladar al repositorio decisiones como quién puede levantar una sanción, si un usuario puede recibir una ampliación o si corresponde realizar un préstamo. Tampoco retirar las restricciones de base de datos por haber validado previamente en el dominio.

### 1.2. Principios compartidos de refactorización

- Mantener las operaciones públicas que expresan una finalidad distinta, aunque compartan SQL.
- Evitar métodos públicos que únicamente repiten una operación de otro repositorio cuando podemos acceder a ese repositorio relacionado con claridad.
- Utilizar una propiedad de repositorio relacionado solo cuando existe una colaboración real. No incorporar propiedades para todos los repositorios ni crear un contenedor general de dependencias.
- En escrituras que afectan a varias tablas o contextos, conservar la conexión y **el mismo cursor de la transacción**. Compartir únicamente el objeto de conexión no garantiza atomicidad.
- No eliminar `FOR UPDATE`, `FOR SHARE`, comprobaciones de filas afectadas ni índices únicos sin comprobar sus efectos.
- Guardar entidades completas cuando el servicio ya las construye; usar una selección explícita de atributos persistentes. Las consultas para listados y proyecciones pueden seguir devolviendo diccionarios.
- Mantener las consultas parametrizadas. No concatenar valores recibidos de formularios en SQL. Las columnas y tablas dinámicas deben proceder de opciones controladas en el código.
- Conservar el historial y el instante de referencia de MySQL en UTC; la interfaz muestra hora de Lima.

## 2. Personas y usuarios

Archivos principales:

- `repositorio/personas_usuarios/repositorio_persona_sql.py`
- `repositorio/personas_usuarios/repositorio_cuenta_sql.py`
- `repositorio/personas_usuarios/repositorio_acceso_sql.py`
- `dominio/gestion_personas_usuarios/contratos_personas_usuarios.py`
- `servicios/personas_usuarios/servicio_persona.py`, `servicio_cuenta.py` y `servicio_acceso.py`

### REP-PER-01. Unificar los fragmentos SQL de personas

**Observación.** `CONSULTA`, `CONSULTA_PARA_PRESTAMO`, `PERSONAS_INSTITUCIONALES` y `TIPO_INSTITUCIONAL` ya contienen partes compartidas. Sin embargo, `buscar_personas()` vuelve a escribir la expresión `CASE` y las uniones con `estudiante`, `docente` y `administrativo`.

**Cambio propuesto.** Renombrar `CONSULTA` a `CONSULTA_PERSONA` y reutilizar las otras dos constantes de composición. Mantener `CONSULTA_PARA_PRESTAMO` porque otros contextos la importan. No añadir el CUI a todas las consultas si solamente se requiere para buscar personas: la proyección de búsqueda puede seleccionarlo expresamente.

```python
CONSULTA_PERSONA = f'''SELECT p.*,e.cui,e.ciclo,e.estado_matricula,
    d.codigo_docente,d.departamento_academico,d.facultad,d.escuela_profesional,
    a.codigo_empleado,a.area,{TIPO_INSTITUCIONAL}
    {PERSONAS_INSTITUCIONALES}'''
```

Ejemplo para `buscar_personas()`:

```python
def buscar_personas(self, termino: str) -> list[dict]:
    sql = f'''SELECT p.dni,p.nombres,p.apellidos,p.estado,e.cui,
        e.estado_matricula,{TIPO_INSTITUCIONAL}
        {PERSONAS_INSTITUCIONALES}
        WHERE p.dni LIKE %s
           OR CONCAT(p.nombres,' ',p.apellidos) LIKE %s
           OR e.cui LIKE %s
        ORDER BY p.apellidos,p.nombres,p.dni LIMIT 20'''
    return self.consultar_sql(sql, (f'%{termino}%',) * 3)
```

En `consultar_personas()` mantener la paginación de 25 registros y los indicadores de total, activas e inactivas. Incorporar la búsqueda del nombre completo con `CONCAT(listado.nombres,' ',listado.apellidos)` sin perder las búsquedas actuales por nombre, apellido, DNI o CUI. Reutilizar exactamente los filtros para el listado y el resumen.

**Se conservan:** `consultar_persona()`, `consultar_personas()` y `buscar_personas()`. Son una ficha individual, un listado paginado y una búsqueda rápida respectivamente. No son duplicaciones funcionales.

### REP-PER-02. Evitar la doble escritura de los datos institucionales

`guardar_persona()` guarda los campos comunes de `persona` y los específicos de la tabla correspondiente. En un cambio de tipo, `cambiar_tipo_persona()` elimina la especialización anterior, inserta la nueva y registra el historial. Después el servicio llama a `guardar_persona()`, que vuelve a actualizar los datos de la especialización recién creada.

La redundancia está en esa última escritura, no en tener una tabla para cada subtipo.

**Cambio propuesto:** mantener `guardar_persona()` para registro y edición ordinarios; hacer que, en el flujo de cambio de tipo, se guarden los datos comunes una sola vez y los datos específicos mediante `cambiar_tipo_persona()` una sola vez. Puede utilizarse un parámetro interno claro para omitir la actualización de la especialización ya guardada, o una pequeña separación privada de la escritura de campos comunes. Elegir la alternativa que menos código duplicado produzca. No crear métodos públicos para guardar cada subtipo.

```mermaid
flowchart TD
    A[Editar persona] --> B[Validar permiso, versión y datos]
    B --> C{Cambia tipo institucional}
    C -->|No| D[guardar_persona: campos comunes y específicos]
    C -->|Sí| E[Guardar campos comunes una vez]
    E --> F[cambiar_tipo_persona: eliminar anterior e insertar nueva]
    F --> G[Registrar historial del tipo anterior]
    D --> H[Confirmar transacción]
    G --> H
```

Conservar estas condiciones del servicio: solo administrador cambia el tipo; se exige motivo; no se permite cambiar simultáneamente DNI y tipo; se guardan los datos institucionales anteriores en el historial; toda la modificación se revierte ante error. El cambio de tipo no implica crear una nueva persona ni una nueva cuenta.

### REP-PER-03. Centralizar las operaciones de cuentas

**Situación actual.** `RepositorioPersonaSQL` y `RepositorioCuentaSQL` exponen `consultar_cuentas_con_bloqueo()` y `cerrar_sesiones_de_cuenta()`. Ambos delegan a las funciones `consultar_y_bloquear_cuentas_para_edicion()` y `cerrar_sesiones_de_cuenta()` del módulo de cuentas. El SQL ya se comparte, pero se repite la interfaz de esas operaciones.

**Propuesta.** Adoptar el mismo patrón que ya utiliza `RepositorioSancionSQL.prestamos` y `RepositorioSancionSQL.bienes`.

```python
# RepositorioPersonaSQL
@property
def cuentas(self):
    return RepositorioCuentaSQL(self.conexion, self._cursor)
```

En `IRepositorioPersona`, declarar la propiedad `cuentas: IRepositorioCuenta` mediante `@property`. Retirar de ese contrato y su implementación los dos métodos delegados una vez adaptados todos los consumidores. Si no quedan otros consumidores directos de las funciones compartidas, integrar su SQL en los métodos de `RepositorioCuentaSQL` y retirar las funciones antiguas.

En `ServicioAplicacionPersona._validar_y_guardar_persona()`:

```python
with self.repositorio.transaccion() as operacion:
    cuentas = (operacion.cuentas.consultar_cuentas_con_bloqueo()
               if bloquear_cuentas else [])
    # Conservar validaciones, comprobación de versión y orden de bloqueos.
    # Cuando corresponda invalidar las sesiones:
    operacion.cuentas.cerrar_sesiones_de_cuenta(id_usuario)
    operacion.guardar_persona(persona, documento_anterior)
```

El fragmento ilustra la colaboración; no sustituye el método completo. El cierre de sesiones se ejecuta únicamente cuando lo exige la lógica existente.

```mermaid
flowchart TD
    A[ServicioAplicacionPersona] --> B[RepositorioPersonaSQL en transacción]
    B --> C[cuentas: RepositorioCuentaSQL con mismo cursor]
    C --> D[Bloquear cuentas y proteger administradores]
    C --> E[Cerrar sesiones si corresponde]
    B --> F[Guardar persona y datos institucionales]
    E --> G[Commit o rollback conjunto]
    F --> G
```

**No perder:** orden de bloqueo cuentas → persona en modificaciones de estado o DNI, protección del último administrador, protección frente a desactivación propia, cierre de sesiones cuando corresponda y regla propuesta en servicios sobre desactivación de fichas administradoras. Esta última regla requiere confirmación como cambio de autorización; no debe introducirse silenciosamente en SQL.

### REP-PER-04. Obtener un indicador de activación sin exponer credenciales

El listado `consultar_personas()` devuelve `id_usuario` y `estado_cuenta`, pero una cuenta activa aún puede estar pendiente de establecer su contraseña inicial. Añadir una proyección booleana derivada de `u.debe_cambiar_clave` o de la representación efectiva de la activación de la cuenta, conservando su semántica actual.

No seleccionar ni enviar `contrasena_hash` al listado de personas o a la plantilla. Los hashes deben continuar disponibles exclusivamente en las operaciones internas que los necesitan para autenticar, verificar códigos o modificar credenciales.

La presentación distingue sin nuevas columnas: sin cuenta, pendiente de activación, con acceso, bloqueada y sin acceso. La cuenta activa no basta si la persona está inactiva o falta activar las credenciales.

### REP-PER-05. Consultar y bloquear la cuenta en una sola lectura durante la activación

En `ServicioAplicacionCuenta.activar_cuenta()`, el flujo actual busca el identificador con `consultar_id_por_nombre_usuario()` y luego recupera la cuenta mediante `consultar_cuenta_para_cambiar_clave()`.

Añadir `consultar_cuenta_para_activar(nombre_usuario)` a `IRepositorioCuenta` y `RepositorioCuentaSQL`. Recuperar los mismos datos de la cuenta y de la persona mediante una sola consulta parametrizada con `WHERE u.nombre_usuario=%s FOR UPDATE`.

```sql
SELECT u.id_usuario,u.dni_persona,u.nombre_usuario,u.rol,
       u.contrasena_hash,u.debe_cambiar_clave,u.estado_cuenta,
       p.estado AS estado_persona
FROM usuario_sistema u
JOIN persona p ON p.dni=u.dni_persona
WHERE u.nombre_usuario=%s FOR UPDATE
```

`consultar_cuenta_para_cambiar_clave(identificador)` permanece para el cambio de contraseña propia. Ambas consultas pueden compartir el SELECT si resulta más claro. `consultar_id_por_nombre_usuario()` también se conserva: todavía se utiliza para comprobar disponibilidad y edición de nombres de usuario. No eliminar las comprobaciones del código de activación, cuenta activa, persona activa, expiración y cierre de sesiones.

### REP-PER-06. Conservar el registro inicial y las actualizaciones de cuentas

- `consultar_persona_para_cuenta()` recupera una proyección pequeña (DNI, correo, estado y CUI). No requiere construir la jerarquía completa de `Persona` para proponer un nombre.
- `buscar_nombres_de_usuario()` conserva el escape de caracteres especiales de `LIKE`.
- `registrar_cuenta_administradora_inicial()` mantiene el `GET_LOCK`, la comprobación de que no existan cuentas, el registro de una persona nueva cuando corresponda y la asignación inicial del rol ADMINISTRADOR. No liberar el bloqueo antes del commit. El bloqueo termina al cerrar la sesión MySQL correspondiente; verificarlo si cambia el manejo de conexiones.
- `guardar_cambios_cuenta()` conserva su conjunto de columnas permitidas. No introducir métodos públicos separados para guardar cada atributo de la cuenta.
- `cerrar_sesiones_de_cuenta()` pertenece a cuentas; `cerrar_sesion()` individual pertenece a acceso.

### REP-PER-07. Acceso y sesiones

`RepositorioAccesoSQL._consultar_cuenta()` reutiliza correctamente la consulta para `consultar_cuenta_por_usuario()` y `consultar_cuenta_por_id()`. Mantener esta función privada y restringir la columna de búsqueda a las dos opciones del código.

Si se aplica el acuerdo anterior de integrar `CuentaAcceso` en `UsuarioSistema`, adaptar la reconstrucción de la entidad, los tipos de retorno de `IRepositorioAcceso`, el servicio, las sesiones y las vistas. Deben conservarse el estado de la persona, los nombres y apellidos y los permisos derivados del rol. No retirar `CuentaAcceso` únicamente de este repositorio dejando consumidores incompatibles.

Conservar `registrar_ultimo_inicio_de_sesion()`, `registrar_sesion()`, `consultar_sesion()`, `registrar_actividad_sesion()` y `cerrar_sesion()`. Las pequeñas transacciones internas de acceso ya reutilizan `transaccion()` si existe un cursor. No crear una transacción independiente si una operación superior requiere que las escrituras sean atómicas.

## 3. Recursos

Archivos: `repositorio/recursos/repositorio_recurso_sql.py`, `repositorio/recursos/repositorio_bien_material_sql.py`, `dominio/gestion_recursos/contratos_recursos.py`, `dominio/gestion_recursos/recurso.py`, `bien_material.py` y los dos servicios de recursos.

### REP-REC-01. Cada repositorio conserva sus operaciones

`RepositorioRecursoSQL.guardar_bien_material()` y `consultar_bienes_materiales()` son delegaciones a `RepositorioBienMaterialSQL`. `contar_bienes_disponibles()` consulta exclusivamente el inventario.

Propuesta: declarar la propiedad `bienes` en `RepositorioRecursoSQL` y su contrato, trasladar `contar_bienes_disponibles()` al repositorio de bienes, y retirar las dos delegaciones después de adaptar las llamadas de servicio, pruebas y UML.

```python
@property
def bienes(self):
    return RepositorioBienMaterialSQL(self.conexion, self._cursor)
```

El servicio conserva su caso de uso de registro de recurso con primer bien material:

```python
with self.repositorio.transaccion() as operacion:
    id_recurso = operacion.guardar_recurso(recurso)
    if bien is not None:
        bien.id_recurso = id_recurso
        operacion.bienes.guardar_bien_material(bien)
```

La variable `bien` representa una entidad ya validada por el servicio; construirla cuando exista información del primer ejemplar. Si se introduce número de serie, ubicación o descripción sin código de inventario, devolver un error antes de persistir, conforme al acuerdo de servicios. Si falla el ejemplar, revertir el recurso. No abrir una nueva conexión dentro de `bienes`.

### REP-REC-02. Unificar búsqueda de recursos e inventario

`consultar_recursos()` incluye nombre, marca, modelo y código de inventario. `consultar_bienes_materiales()` incluye también número de serie e identificador del sistema.

Ampliar la condición `EXISTS` de `consultar_recursos()` para buscar `b.codigo_inventario`, `b.numero_serie` y `b.identificador_sistema`. Mantener el filtro de disponibilidad/estado en la subconsulta del bien. Adaptar los parámetros en el orden exacto de los marcadores SQL.

```sql
AND (
    r.nombre LIKE %s OR r.marca LIKE %s OR r.modelo LIKE %s
    OR EXISTS (
        SELECT 1 FROM bien_material b
        WHERE b.id_recurso=r.id_recurso
          AND (b.codigo_inventario LIKE %s
               OR b.numero_serie LIKE %s
               OR b.identificador_sistema LIKE %s)
    )
)
```

La consulta real debe incorporar los filtros de estado dentro de la subconsulta cuando correspondan y el filtro de categoría/recurso al nivel del recurso. Verificar que la agrupación de los bienes en la administración no descarte el resultado de búsqueda.

Conservar `consultar_recursos(filtros, contar_bienes=True)`: los conteos por recurso se usan en el catálogo, mientras que la gestión de recursos puede omitirlos. No confundir estos conteos con el total general de bienes disponibles.

### REP-REC-03. Persistencia explícita de Recurso y CategoriaRecurso

`guardar_recurso()` utiliza `asdict(recurso)`. El dominio ya declara `CAMPOS_RECURSO`. Sustituir únicamente la construcción de `datos` por:

```python
datos = {campo: getattr(recurso, campo) for campo in CAMPOS_RECURSO}
identificador = recurso.id_recurso
```

Conservar la asignación del identificador al registrar, la lectura bloqueada del recurso anterior y la verificación de números de serie si cambia marca/modelo. No convertir toda la clase en un CRUD genérico.

`guardar_categoria(nombre, descripcion, identificador)` recibe campos separados, aunque el servicio ya construye `CategoriaRecurso`. Cambiar la firma a:

```python
def guardar_categoria(self, categoria: CategoriaRecurso) -> int:
    if categoria.id_categoria is None:
        return self.insertar_fila_sql('categoria_recurso', {
            'nombre': categoria.nombre,
            'descripcion': categoria.descripcion or None,
        })
    self.ejecutar_escritura_sql(
        'UPDATE categoria_recurso SET nombre=%s,descripcion=%s WHERE id_categoria=%s',
        (categoria.nombre, categoria.descripcion or None, categoria.id_categoria),
    )
    return categoria.id_categoria
```

Adaptar `IRepositorioRecurso`, `ServicioAplicacionRecurso._validar_y_guardar_categoria()` y pruebas directas del repositorio. No crear un repositorio de categorías.

### REP-REC-04. Identificadores, número de serie y recurso existente

Se conservan `codigo_inventario`, `numero_serie` e `identificador_sistema` porque representan tres datos diferentes. `guardar_bien_material()` ya selecciona `CAMPOS_DESCRIPTIVOS_BIEN`; mantener ese criterio. No permitir que una edición de datos descriptivos cambie accidentalmente el estado, el identificador del sistema o el recurso asociado.

Renombrar `validar_serie_por_modelo()` a `validar_numero_serie_por_modelo()` en las dos llamadas actuales: registro/edición de bien y modificación de marca/modelo del recurso. La validación es de persistencia porque requiere verificar otros ejemplares y bloquear registros. No imponer restricciones de serie nuevas sin acuerdo.

`_insertar_bien_con_identificador_de_sistema()` genera un identificador y reintenta ante colisión (límite actual de ocho intentos). Conservar el método aunque tenga un solo consumidor: separa un comportamiento técnico específico. Ajustar el reconocimiento de colisión a `errno == 1062` y al nombre exacto del índice único correspondiente, comprobándolo en el esquema y el error real de MySQL. No reintentar por código de inventario repetido ni por otro error de integridad.

Comprobar que exista el recurso al guardar un bien nuevo, incluso cuando el número de serie esté vacío. Reutilizar una lectura bloqueada cuando sea necesaria; producir `NoEncontrado` o un conflicto comprensible, manteniendo la FK como respaldo. Revisar el índice compuesto `(marca, modelo)` y el orden de los bloqueos de `validar_numero_serie_por_modelo()` con pruebas concurrentes antes de modificar el esquema. Un índice no reemplaza una garantía de unicidad ni elimina por sí solo los interbloqueos.

### REP-REC-05. Una operación de persistencia de estados de bienes materiales

Conservar `cambiar_estado_bien_material()` para guardar estado e historial en una misma transacción. El servicio y el dominio deciden si la transición está permitida. El repositorio debe persistir la transición esperada.

En coordinación con REP-PRE-04, incorporar una actualización condicionada:

```python
def cambiar_estado_bien_material(self, identificador, anterior, nuevo,
                                motivo, dni_responsable, *, datos=None):
    self.ejecutar_escritura_sql(
        'UPDATE bien_material SET estado=%s WHERE id_bien=%s AND estado=%s',
        (nuevo, identificador, anterior),
    )
    if self._cursor.rowcount != 1:
        raise Conflicto('El estado del bien cambió durante la operación.')
    self.registrar_historial_estado(
        'BIEN_MATERIAL', identificador, anterior, nuevo,
        dni_responsable, motivo, datos=datos,
    )
```

El fragmento presupone una transición real. Si algún consumidor registra un evento legítimo sin cambiar estado, debe registrar el historial de ese evento sin exigir que MySQL cuente una fila modificada; revisar esos consumidores antes de aplicar el ejemplo. No usar `lastrowid` como número de filas afectadas.

El parámetro `actor` de este método representa el DNI del responsable. Usar `dni_responsable`, coherente con `registrar_historial_estado()`. No sustituirlo por `rol`, pues un rol no identifica a quien ejecutó el movimiento.

Conservar `consultar_prestamo_pendiente()`, `consultar_danio_pendiente()` y `consultar_relaciones_bien_material()`: aunque consulten otras tablas, responden a necesidades del inventario. No trasladar cada SELECT a otro repositorio por el solo hecho de usar JOIN.

**Corrección vinculada a sanciones:** un bien PERDIDO repuesto no vuelve a DISPONIBLE mediante cambio manual. Su recuperación se registra por el procedimiento específico, pasando a MANTENIMIENTO y conservando el reemplazo. Las reglas se aplican en el servicio/dominio y la transición se persiste aquí.

### REP-REC-06. Eliminaciones con comprobación de relaciones

| Entidad | Consultar antes de eliminar |
|---|---|
| Categoría | Recursos y políticas asociadas. |
| Recurso | Bienes materiales y detalles de reservas. |
| Bien material | Préstamos, reservas e historial, además del estado permitido. |

Mantener `consultar_relaciones_categoria()`, `consultar_relaciones_recurso()` y `consultar_relaciones_bien_material()`. Las consultas bloqueadas se utilizan al efectuar una eliminación; las consultas de visualización no deben abrir una transacción de escritura innecesaria. Las FK siguen siendo la protección final frente a referencias concurrentes. Una operación fallida no elimina historial.

## 4. Préstamos

Archivos principales: `repositorio/prestamos/repositorio_prestamo_sql.py`, `repositorio_reserva_sql.py`, `repositorio_ampliacion_prestamo_sql.py`, `dominio/gestion_prestamos/contratos_prestamos.py` y sus entidades y servicios correspondientes.

### REP-PRE-01. Consultas de préstamo: conservar las proyecciones necesarias y retirar la antigua

| Método | Decisión |
|---|---|
| `consultar_prestamos()` | Conservar; listado con filtros. |
| `consultar_resumen_prestamos()` | Conservar; indicadores. |
| `consultar_prestamo()` | Conservar; ficha completa. |
| `consultar_prestamo_operativo_con_bloqueo()` | Conservar; modificar con bloqueos. |
| `consultar_condiciones_prestamo()` | Candidato a retirar; actualmente sin consumidores de producción en la aplicación web. |

Actualizar las pruebas que utilizan `consultar_condiciones_prestamo()` para verificar el mismo comportamiento mediante `consultar_cupo_persona()` y, cuando corresponda, las consultas vigentes de condiciones. No retirar comprobaciones de cupo, elegibilidad ni restricciones solo para eliminar una prueba. Después eliminar el método del servicio, interfaz, repositorio y UML si la búsqueda global confirma que no quedan consumidores.

Revisar el parámetro `bloquear=False` de `consultar_prestamo()`: no se encontró un consumidor que lo use con `True` en la revisión. Si se confirma también en pruebas y utilidades, retirar ese parámetro del contrato y la implementación. Las modificaciones siguen usando la consulta operativa bloqueada. No eliminar el parámetro de otras consultas que sí lo necesitan.

### REP-PRE-02. Guardar la entidad Prestamo, no construirla dentro del SQL

Actualmente `guardar_entrega_prestamo(solicitud, plan, fecha)` construye los registros de `prestamo`, `detalle_prestamo` y `participante_prestamo` directamente a partir de `SolicitudPrestamo` y `DetalleEntregaPlanificado`.

**Propuesta de refactorización gradual.** El servicio construye `Prestamo`, sus `DetallePrestamo` y `ParticipantePrestamo` después de validar la solicitud y calcular sus plazos. La firma objetivo del repositorio es `guardar_entrega_prestamo(prestamo: Prestamo) -> int` siempre que la entidad conserve toda la información requerida. Si todavía falta información operativa (por ejemplo, estado previo de cada bien para distinguir DISPONIBLE de RESERVADO), conservar el plan como dato de coordinación hasta adaptar la entidad o la firma. No inventar atributos ni suponer que basta el estado ACTIVO del préstamo.

El repositorio persiste:

1. Cabecera, titular, encargado, modalidad, fechas, observaciones y estado inicial.
2. Detalles con bien, política aplicada, fecha límite, condición y observaciones de entrega.
3. Participantes adicionales en préstamos grupales.
4. Cambio de los bienes a PRESTADO e historial de cada movimiento.
5. Historial de entrega del préstamo.

```mermaid
flowchart TD
    A[Servicio de préstamos o entrega de reserva] --> B[Validar solicitud y disponibilidad]
    B --> C[Calcular condiciones y construir préstamo]
    C --> D[guardar_entrega_prestamo]
    D --> E[Guardar cabecera y detalles]
    D --> F[Guardar participantes]
    D --> G[Cambiar estado de bienes e historial]
    E --> H[Confirmar o revertir todo]
    F --> H
    G --> H
```

Conservar la reutilización de `registrar_entrega_prestamo_en_transaccion()` desde reservas. No crear un registro de préstamo exclusivo para cada modalidad. `SolicitudPrestamo` puede seguir representando los datos de entrada; retirar `DetalleEntregaPlanificado` solo si deja de ser necesario tras revisar consumidores y pruebas.

### REP-PRE-03. Guardar devoluciones y rectificaciones con trazabilidad

`guardar_devolucion()` comprueba que el detalle no fue devuelto ni regularizado mediante `WHERE fecha_devolucion IS NULL AND fecha_regularizacion IS NULL` y comprueba `rowcount`. Mantenerlo.

El cambio de estado del bien actualmente utiliza un UPDATE por `id_bien` sin comprobar el estado anterior. En la revisión no se demostró un fallo de concurrencia porque el servicio ya bloquea registros; se propone una protección adicional consistente con la entrega. Utilizar REP-REC-05 y REP-PRE-04 para guardar el estado esperado, incluidos los casos de recuperación de un bien PERDIDO que procede regularizar.

**Rectificación.** El dominio ya calcula el detalle rectificado, pero el repositorio establece manualmente los campos de devolución a NULL. Adaptar `rectificar_devolucion()` para guardar los atributos del detalle rectificado, preservando los valores anteriores antes de sustituirlos. Mantener la comprobación de otro préstamo pendiente del mismo bien y la verificación del último movimiento; no permitir rectificar si existe una operación posterior incompatible.

Evitar identificar una recepción por `observacion.startswith(...)`. La descripción puede cambiar sin que cambie el evento. Guardar identificadores en `historial_estado.datos` para todas las recepciones, no únicamente cuando hay evaluación de daño:

```python
datos = {
    'evento': 'DEVOLUCION',
    'id_prestamo': detalle.id_prestamo,
    'id_detalle': detalle.id_detalle,
    'fecha_devolucion': detalle.fecha_devolucion.isoformat(),
}
if evaluacion_danio is not None:
    datos['evaluacion_danio'] = evaluacion_danio
```

Mantener la auditoría de `RECTIFICACION_DEVOLUCION` con fecha, condición, observación y responsable originales. Actualizar también la visualización de historial/reportes para distinguir la recepción rectificada de una recepción vigente. Si hay datos históricos sin `evento`, mantener una compatibilidad explícita o migrarlos con una comprobación fiable; no borrar registros ni adivinar a qué detalle pertenecen.

Para discrepancias, registrar `id_detalle` y `id_prestamo` en los datos del evento y filtrar los movimientos por el detalle correcto. La discrepancia no equivale a devolución ni a pérdida confirmada. Coordinar con la corrección del servicio sobre evaluación de daños propios: los datos de historial deben reflejar una evaluación realizada por quien esté autorizado.

### REP-PRE-04. Centralizar las escrituras del estado del bien

Actualmente estas operaciones modifican directamente `bien_material`:

| Repositorio | Método |
|---|---|
| Préstamos | `guardar_entrega_prestamo()`, `guardar_devolucion()`, `rectificar_devolucion()`, `registrar_perdida_bien_material()` |
| Reservas | `cambiar_estado_bien_reservado()` |
| Bienes materiales | `cambiar_estado_bien_material()` |

Conservar las operaciones de préstamo y reserva porque también escriben sus propias tablas. Reutilizar internamente el método común de `RepositorioBienMaterialSQL` con mismo cursor. Puede exponerse la propiedad `bienes` en los repositorios y contratos que realmente necesitan esa colaboración; si solo se usa internamente, basta un acceso privado local sencillo. No convertir cada repositorio en un objeto que contenga todos los demás.

Antes de reemplazar el SQL, comprobar que se conservan las restricciones de estado esperado, los datos adicionales del movimiento, la justificación, el identificador del préstamo/reserva/detalle y las comprobaciones de filas afectadas. `cambiar_estado_bien_reservado()` puede mantenerse como operación de reserva si añade datos de auditoría propios; si queda como delegación sin comportamiento adicional, adaptar sus consumidores y retirar únicamente esa delegación.

La pérdida confirmada debe mantener pendiente el detalle hasta devolución/recuperación/reposición, tal como exige el flujo acordado. Un cambio de inventario no debe cerrar automáticamente un préstamo sin comprobar sus detalles.

### REP-PRE-05. Cupo compartido y autorizaciones propias

Mantener `_consultar_bienes_pendientes()`, `_contar_reservas_activas()` y `consultar_cupo_persona()`. El repositorio recupera cantidades; el dominio decide si se supera el límite. El cupo se valida para titular e integrantes, contando bienes pendientes y reservas activas. Excluir la reserva origen al transformarla en préstamo, para no contar dos veces los mismos bienes.

Conservar `contar_disponibles_y_reservas_en_espera()` porque se utiliza en préstamo y ampliación. No sustituirlo por el total general de bienes disponibles, pues intervienen las reservas y el recurso específico.

Conservar `es_participante()`, `es_operador_autorizable()`, `guardar_autorizacion_propia()`, `consultar_autorizacion_propia()` y `consumir_autorizacion_propia()`. Los controles de autorización propia se utilizan desde varios casos de uso. La autorización se consume en la misma transacción en que se utiliza, no después de confirmar los cambios de inventario. Mantener restricciones de unicidad, vigencia y uso único.

### REP-RES-01. Conservar el registro de Reserva con sus detalles

`registrar_reserva(reserva: Reserva)` ya recibe una entidad, inserta la cabecera y sus detalles. Es la referencia para adaptar el registro de préstamos.

No crear repositorios para `DetalleReserva` ni para cada acción de la reserva. Mantener `preparar`, `entregar`, `cancelar`, `rechazar` y `expirar` como operaciones distintas del servicio. Las escrituras de estado del bien se coordinan mediante REP-PRE-04.

Renombrar `consultar_lineas_de_reserva()` a `consultar_detalles_de_reserva()` cuando se aplique la nomenclatura de `DetalleReserva`. Actualizar `IRepositorioReserva`, servicios, pruebas y UML; conservar la opción de bloqueo si se usa. Revisar `LineaReserva` y `ResumenReserva` como proyecciones de consulta, no como nuevas entidades. No eliminarlas mientras existan consumidores.

### REP-RES-02. Reducir consultas reiteradas durante la validación

`consultar_datos_para_validar_reserva(documento, recurso)` recupera recurso, persona, política, existencia de préstamos vencidos, reserva duplicada y sanciones. El servicio lo utiliza para cada recurso e integrante; parte de la información común se repite, y la política de un recurso no siempre se utiliza para validar un integrante adicional.

Propuesta: recuperar los datos comunes de cada persona una vez por operación y consultar las políticas y reservas duplicadas por recurso cuando corresponda. Reutilizar la consulta bloqueada del recurso/persona dentro de la misma transacción. Mantener la política aplicable al titular, elegibilidad de todos los integrantes, restricciones de salida, cupo, sanciones y prioridad de espera.

No es obligatorio agrupar todo en una consulta gigante ni añadir una clase para construir consultas. Antes de sustituir el flujo, verificar el orden de bloqueo de recursos/personas y que la nueva lectura no omita registros insertados concurrentemente.

### REP-RES-03. Referencias a participantes de reservas en JSON

El esquema guarda los DNI de integrantes adicionales en `reserva.participantes` (JSON). La edición del DNI está admitida en `guardar_persona()` y su servicio. Las FK relacionales con `ON UPDATE CASCADE` no actualizan automáticamente las referencias almacenadas en JSON.

Ejemplo: un integrante con DNI `12345678` corrige su documento a `12345679`; la reserva podría continuar apuntando al documento anterior. Esto afecta la identificación de reservas propias, el cupo y la entrega.

Conservar por ahora la estructura JSON, como se acordó. Cuando se cambia DNI, actualizar las referencias de participantes de las reservas correspondientes dentro de la misma transacción de edición de persona. Buscar de forma exacta en el array JSON y reemplazar únicamente ese documento, sin cambiar otros integrantes ni alterar la representación original (verificar si los elementos son cadenas). No utilizar `REPLACE()` de texto sobre todo el JSON. Bloquear las filas a modificar y evitar sobrescribir cambios simultáneos. Preservar la información histórica de cambios de DNI y no reescribir datos de auditoría que representan hechos pasados.

Revisar el tratamiento de reservas cerradas: si el JSON es referencia de identidad, mantener su correspondencia; si se conserva como instantánea histórica, mantenerlo como tal y asegurar que las consultas posteriores resuelvan la identidad correctamente. No agregar una tabla nueva en esta etapa. Esta corrección debe probarse también en reservas grupales atendidas, canceladas y activas.

### REP-AMP-01. Consultas y registro de solicitudes de ampliación

Conservar `consultar_datos_para_ampliar()` y `consultar_restricciones_ampliacion()`: la primera obtiene préstamo, detalle, política y horario; la segunda obtiene restricciones de los participantes, sanciones y demanda de reservas.

`registrar_solicitud_ampliacion(prestamo, detalle, solicitante, solicitud, fecha_anterior)` recibe por separado datos que ya tienen campos en `SolicitudAmpliacion`. Construir la entidad con esos atributos en el servicio y utilizar la firma objetivo:

```python
def registrar_solicitud_ampliacion(self, solicitud: SolicitudAmpliacion) -> int:
    return self.insertar_fila_sql('solicitud_ampliacion', {
        'id_prestamo': solicitud.id_prestamo,
        'id_detalle': solicitud.id_detalle,
        'dni_solicitante': solicitud.dni_solicitante,
        'cantidad': solicitud.cantidad,
        'unidad': solicitud.unidad,
        'motivo': solicitud.motivo,
        'fecha_solicitud': solicitud.fecha_solicitud,
        'fecha_limite_anterior': solicitud.fecha_limite_anterior,
    })
```

Obtener `fecha_solicitud` del reloj de MySQL dentro de la transacción. Validar que los identificadores y fecha anterior estén completos antes de registrar. Adaptar los contratos y consumidores. Conservar la restricción SQL de una solicitud pendiente por detalle.

`guardar_ampliacion_detalle()` y `resolver_solicitud_ampliacion()` ya reciben entidades y verifican las condiciones de escritura. Mantener fecha anterior esperada, no ampliación previa, devolución/regularización nulas, plazo vigente y estado PENDIENTE de la solicitud. No crear la entidad `AmpliacionPrestamo`: la ampliación efectiva sigue en `DetallePrestamo` e historial.

### REP-AMP-02. Rechazar solicitudes cuando el bien se pierde

`consultar_detalles_con_solicitudes_improcedentes()` no considera `PERDIDO`. Además, `rechazar_pendiente_del_detalle()` obtiene únicamente `detalle_prestamo`, por lo que `SolicitudAmpliacion.causa_de_rechazo()` no recibe el estado real del bien.

Aplicar conjuntamente:

- Agregar JOIN con `bien_material` en la selección de candidatos y considerar `b.estado='PERDIDO'`.
- Recuperar `b.estado AS estado_bien` al consultar y bloquear el detalle para rechazar la solicitud.
- En `SolicitudAmpliacion.causa_de_rechazo()`, devolver un motivo cuando el estado sea PERDIDO.
- Reutilizar `_rechazar_ampliacion_pendiente()` desde el registro de pérdida una vez persistido el nuevo estado del bien, con el mismo cursor. El procesamiento periódico debe cubrir también casos pendientes anteriores.

Mantener el historial `RECHAZO_AUTOMATICO_AMPLIACION` con identificadores del préstamo, detalle y solicitud. El rechazo no debe ejecutarse por error sobre solicitudes ya aprobadas o rechazadas. Coordinar con el acuerdo de ampliaciones: si hay una solicitud pendiente, resolverla por el flujo de aprobación/rechazo en lugar de ampliar directamente y después comunicar un rechazo contradictorio. La autorización propia se valida en el servicio, no en el repositorio.

### REP-AMP-03. Contador exacto y consultas de solo lectura

`consultar_solicitudes_ampliacion()` ordena y limita la lista a 200 registros. Inicio usa la longitud de ese listado como contador. Añadir un método específico en el contrato, repositorio y servicio:

```python
def contar_solicitudes_ampliacion_pendientes(self) -> int:
    fila = self.consultar_sql(
        "SELECT COUNT(*) AS total FROM solicitud_ampliacion WHERE estado='PENDIENTE'",
        una=True,
    )
    return fila['total']
```

Usar el contador desde Inicio. El listado puede conservar su límite o paginarse posteriormente, pero no debe emplearse como conteo total. El límite de 200 de la consulta de candidatos automáticos es diferente: es un lote de procesamiento; conservar un orden estable y comprobar que sucesivas ejecuciones procesen todos los candidatos.

Conservar la consulta del repositorio `consultar_solicitudes_ampliacion(estado=None, prestamo=None)` y adaptar el servicio para centralizar sus dos consultas de listado. Las consultas de lectura no deberían resolver solicitudes implícitamente. El procesador y las operaciones de escritura deben verificar su vigencia.

## 5. Control

Archivos: `repositorio/control/repositorio_politica_prestamo_sql.py`, `repositorio_sancion_sql.py`, `dominio/gestion_control/contratos_control.py`, `politica_prestamo.py`, `sancion.py`, `servicios/control/servicio_politica_prestamo.py`, `servicio_sancion.py` y `operaciones_sancion.py`.

### REP-POL-01. Versionado y persistencia de políticas

Conservar `registrar_politica_prestamo()`, `desactivar_politica_prestamo()` y `eliminar_politica_prestamo()`.

Editar una política vigente crea una versión nueva y desactiva la anterior en una misma transacción. La política histórica sigue referenciada por los detalles de préstamo. Si la nueva versión falla, la anterior continúa vigente después del rollback. Mantener la restricción única de política vigente por categoría y tipo de persona. La eliminación debe seguir devolviendo un conflicto comprensible cuando la política está referenciada; no eliminar los detalles históricos asociados.

Sustituir `asdict(politica)` por la selección de atributos reales de `PoliticaPrestamo`:

```python
def registrar_politica_prestamo(self, politica: PoliticaPrestamo) -> int:
    return self.insertar_fila_sql('politica_prestamo', {
        'tipo_persona': politica.tipo_persona,
        'id_categoria': politica.id_categoria,
        'plazo_maximo': politica.plazo_maximo,
        'unidad_plazo': politica.unidad_plazo,
        'permite_salida': politica.permite_salida,
        'vigente': politica.vigente,
    })
```

No modificar el plazo de un préstamo ya registrado por editar su política actual.

### REP-POL-02. Centralizar horario y plazos de reservas sin perder los bloqueos

`RepositorioPoliticaPrestamoSQL.consultar_horario_y_plazos_de_reserva(bloquear=False)` consulta `configuracion_general` normalmente o con `FOR UPDATE`. `RepositorioReservaSQL.consultar_horario_y_plazos_de_reserva()` consulta la misma fila con `FOR SHARE`.

Centralizar en políticas solo si conserva explícitamente las tres modalidades de lectura. Una firma sencilla podría ser `consultar_horario_y_plazos_de_reserva(bloquear=False, *, compartido=False)`. No permitir simultáneamente ambos tipos de bloqueo; no concatenar un tipo de bloqueo recibido de la interfaz.

| Modalidad | Uso |
|---|---|
| Sin bloqueo | Mostrar configuración. |
| FOR SHARE | Leer condiciones consistentes dentro de la transacción de registro. |
| FOR UPDATE | Editar la configuración. |

Adaptar los consumidores de reservas con una propiedad `politicas` que utilice el mismo cursor si se retira la delegación. Los préstamos y las ampliaciones tienen otras consultas de horario con proyecciones/bloqueos propios; verificar si pueden reutilizar la centralizada sin modificar su comportamiento. No cambiar de FOR UPDATE a FOR SHARE en ampliaciones sin analizar el orden de bloqueos y las pruebas de concurrencia.

### REP-POL-03. Actualizar únicamente los campos de la configuración correspondiente

`guardar_horario_y_plazos_de_reserva()` forma el SET de SQL con las claves de `datos`. El servicio actual entrega campos controlados. La propuesta refuerza los límites de responsabilidad del repositorio.

```python
CAMPOS_HORARIO_Y_RESERVAS = (
    'hora_apertura', 'hora_cierre', 'dias_atencion',
    'plazo_espera', 'unidad_espera', 'plazo_retiro', 'unidad_retiro',
)
```

Validar que solo se guarden esos campos, construir el SQL a partir de la lista conocida y conservar el comportamiento de registro inicial si falta `id_configuracion=1`. No modificar `dias_leve`, `dias_grave` ni `dias_espera_perdida` al guardar horario/reservas. El repositorio de sanciones actualiza exclusivamente esos tres últimos campos. Mantener una sola tabla `configuracion_general`.

Si se aprueba la propuesta de control de versión de las configuraciones generales y límites, reutilizar la validación optimista existente en el servicio y leer la versión dentro de la transacción apropiada. No añadir una columna o clase nueva por defecto.

### REP-POL-04. Límites de artículos

`consultar_limites_articulos()` y `guardar_limite_articulos()` se conservan. El límite es independiente de la categoría y no debe confundirse con el plazo de cada política.

Corregir `IRepositorioPoliticaPrestamo.guardar_limite_articulos(tipo: str, cantidad: int | None)` para que su contrato pueda representar el valor nulo que admite la tabla y el dominio. Mantener `None` como límite no configurado, nunca como cupo ilimitado. Esto no autoriza por sí mismo enviar un nulo desde la interfaz: el servicio sigue validando el formulario y la regla de negocio vigente.

### REP-SAN-01. Diferenciar consultas de listado y entidad

| Método | Finalidad |
|---|---|
| `consultar_sanciones()` | Listado con filtros. |
| `consultar_detalle_sancion()` | Ficha, bien, préstamo, política y participantes. |
| `consultar_sancion()` | Reconstruir entidad Sancion para modificarla. |
| `consultar_sancion_por_detalle_prestamo()` | Localizar sanción activa o antecedente, con filtro opcional de causa y bloqueo. |
| `existen_sanciones_activas()` | Comprobar restricciones del titular y los integrantes. |

Conservar los cinco métodos. No reconstruir una entidad completa únicamente para mostrar cada fila de un listado. Las constantes `TABLAS` y `CAMPOS` ya reutilizan las uniones y proyecciones SQL; conservarlas o darles nombres más descriptivos si se aplica la nomenclatura de todo el proyecto.

### REP-SAN-02. Buscar sanciones por cualquier integrante del préstamo grupal

`consultar_sanciones()` busca actualmente el nombre o DNI del titular y el número de préstamo. La restricción por sanciones sí afecta a los integrantes, pero el listado no los encuentra por sus datos.

Ampliar el filtro con `EXISTS` para `participante_prestamo` unido a `persona`. No realizar un JOIN directo que multiplique las filas de sanciones por cada integrante.

```sql
OR EXISTS (
    SELECT 1
    FROM participante_prestamo pp
    JOIN persona integrante ON integrante.dni=pp.dni_persona
    WHERE pp.id_prestamo=pr.id_prestamo
      AND (integrante.dni LIKE %s
           OR CONCAT(integrante.nombres,' ',integrante.apellidos) LIKE %s)
)
```

La nueva condición se agrega al mismo grupo OR de búsqueda del titular y el identificador de préstamo; los filtros de estado se mantienen. Parametrizar ambos términos. Verificar que una sanción aparezca una sola vez aunque coincidan varios integrantes.

### REP-SAN-03. Reducir escrituras públicas de sanciones

Actualmente `guardar_sancion(sancion)` delega en `guardar_cambios_sancion(id, datos)` usando `CAMPOS_EDITABLES`. El único consumidor externo identificado de la escritura por diccionario es `ServicioAplicacionSancion.registrar_recuperacion_del_bien_original()`.

Propuesta: utilizar la entidad bloqueada y su modificación para registrar `fecha_recuperacion_original`; como `Sancion` es inmutable, usar su comportamiento de dominio o `dataclasses.replace` tras validar el caso de uso. Guardar con `guardar_sancion()`. No alterar otros atributos del cierre o la reposición por recuperar el original.

```python
# Dentro del servicio y la misma transacción que mueve el bien a MANTENIMIENTO.
sancion = op.consultar_sancion(identificador, bloquear=True)
# Conservar las comprobaciones de la recuperación, identidad y permisos.
actualizada = replace(sancion, fecha_recuperacion_original=op.consultar_fecha_actual())
op.guardar_sancion(actualizada)
```

Tras adaptar ese consumidor, trasladar el UPDATE de `guardar_cambios_sancion()` a `guardar_sancion()` o conservarlo únicamente como auxiliar privado si aporta claridad. Retirar la operación pública de `IOperacionesSancion`, `RepositorioSancionSQL`, pruebas y UML. No retirar la lista `CAMPOS_EDITABLES`: protege los campos inmutables de la sanción.

En `registrar_sancion()` sustituir `asdict()` por la selección explícita de los campos persistentes de la entidad, incluidas las fechas, causa, gravedad, estado, motivo, datos de regularización/cierre y los tres parámetros históricos de `configuracion`. Contrastar la lista completa con `Sancion` y el CREATE TABLE antes de sustituir el código; no limitar el INSERT a `CAMPOS_EDITABLES`, pues faltan los datos iniciales. Preservar la configuración histórica y la fecha original de aplicación.

### REP-SAN-04. Corregir la generación de sanciones por retraso

**Error funcional verificado en el código.** `consultar_detalles_de_prestamo_vencidos()` descarta cualquier detalle con una sanción anterior:

```sql
AND NOT EXISTS(SELECT 1 FROM sancion s WHERE s.id_detalle=d.id_detalle)
```

Además, `registrar_sancion_por_retraso()` descarta el caso si `consultar_sancion_por_detalle_prestamo()` devuelve cualquier antecedente. Cambiar únicamente el SQL no resuelve el error.

Ejemplo: se anula una sanción por custodia aplicada por equivocación; después vence el préstamo. El retraso es una falta diferente, pero el proceso no genera su sanción por existir el registro anterior.

Modificar en conjunto `repositorio_sancion_sql.py`, `servicios/control/operaciones_sancion.py` y las reglas de dominio que identifican el retraso. Preservar una sola sanción ACTIVA por detalle mediante `uq_sancion_activa_detalle (id_detalle, activa_unica)`.

| Situación | Resultado esperado |
|---|---|
| Detalle vencido y sin antecedentes | Generar la sanción de retraso cuando corresponda. |
| Antecedente cerrado de otra causa y retraso nuevo | No bloquear la nueva evaluación solo por ese antecedente. |
| Sanción ACTIVA por otra causa | No insertar una segunda sanción activa; respetar la reevaluación y las reglas acordadas. |
| Retraso ya sancionado y posteriormente levantado/anulado | No volver a generar automáticamente la misma falta. |
| Retraso reevaluado por otra causa | Reconocer el antecedente a partir de la aplicación y reevaluación históricas, sin confiar únicamente en la causa actual. |
| Detalle recibido o regularizado | No generar por el procesador un retraso nuevo sobre un detalle cerrado; conservar la evaluación de una devolución tardía durante su registro. |

No sustituir la condición por `NOT EXISTS(... estado='ACTIVA')` sin tratar la identidad del hecho. No sustituirla tampoco únicamente por `causa='RETRASO'` si una reevaluación cambia esa causa. El criterio de identificación debe ser común para el procesador y el registro de devolución. Usar los eventos de historial y las fechas/identificadores persistidos; si los registros antiguos no permiten distinguir un hecho, mantener una decisión conservadora y documentarla antes de migrar datos.

**Importante:** el lote de 100 candidatos debe excluir o resolver de forma estable los casos ya procesados. Si los mismos candidatos descartados ocupan siempre el límite, las sanciones siguientes no se procesarán. Probar más de 100 detalles y varias ejecuciones del procesador. La solución exacta del predicado depende de cómo se identifique el hecho en el historial; no introducir una nueva tabla de sanciones o incidencias solo para esta corrección.

### REP-SAN-05. Cierre, levantamiento y cumplimiento automático

El repositorio no autoriza levantamientos. Aplicar la regla acordada en `ajustes_sanciones_y_levantamiento.md`:

| Operación | Encargado | Administrador |
|---|---|---|
| Levantar LEVE regularizada | Sí | Sí |
| Levantar GRAVE regularizada antes del plazo | No | Sí |
| Levantar MUY_GRAVE regularizada | No | Sí |
| Anular por error | No | Sí |

Todo levantamiento exige sanción activa, regularización, justificación y operador no participante. `Sancion.cerrar()` y el servicio aplican estas condiciones. El repositorio guarda el nuevo estado, fecha, responsable y justificación sin borrar la sanción. El bloqueo asociado a esa sanción termina, pero otras sanciones activas pueden mantener restringida a la persona.

```mermaid
flowchart TD
    A[levantar_sancion en servicio] --> B[Bloquear préstamo y sanción]
    B --> C[Validar permiso, rol, regularización y participación]
    C --> D[Sancion.cerrar]
    D --> E[guardar_sancion]
    E --> F[Registrar historial del cierre]
    F --> G[Confirmar transacción]
```

Conservar `consultar_sanciones_activas_para_revision()`: busca sanciones activas no muy graves, regularizadas y con `fecha_fin<=UTC_TIMESTAMP()`. El cumplimiento automático no cambia porque el administrador pueda levantar una grave anticipadamente. Las muy graves son indefinidas y requieren resolución autorizada.

### REP-SAN-06. Conservar las colaboraciones de repositorio existentes

`RepositorioSancionSQL.prestamos` y `RepositorioSancionSQL.bienes` ya construyen el repositorio relacionado usando `self.conexion` y `self._cursor`.

```mermaid
flowchart TD
    A[RepositorioSancionSQL en transacción] --> B[prestamos: RepositorioPrestamoSQL]
    A --> C[bienes: RepositorioBienMaterialSQL]
    A --> D[Guardar sanción]
    B --> E[Mismo cursor y misma transacción]
    C --> E
    D --> E
```

Conservar este patrón. Al aceptar reparación, reposición, recuperación o verificación, las escrituras de sanción, inventario, detalle de préstamo e historial deben confirmarse o revertirse juntas. No volver a introducir `RepositorioProcesadorSQL` ni una entidad `Incidencia` o `Mantenimiento` separada.

## 6. RepositorioSQL y contratos compartidos

Archivos: `repositorio/base_datos/base_sql.py`, `conexion_mysql.py`, `dominio/compartido/contratos.py`.

### REP-BASE-01. Conservar la mecánica SQL compartida

| Operación | Decisión |
|---|---|
| `transaccion()` | Conservar; reutiliza el cursor existente o crea una instancia del mismo repositorio en una sesión. |
| `consultar_sql()` | Conservar; ejecuta lecturas parametrizadas. |
| `ejecutar_escritura_sql()` | Conservar; exige transacción y traduce errores de integridad conocidos. |
| `insertar_fila_sql()` | Conservar; construye INSERT con identificadores SQL controlados. |
| `consultar_fecha_actual()` | Conservar; hora UTC del servidor MySQL. |
| `registrar_historial_estado()` | Conservar; auditoría de los contextos. |
| `consultar_historial_estado()` | Conservar; consulta de historial. |
| `consultar_cuenta_con_rol()` | Conservar por ahora como excepción compartida de autorización. |

`consultar_cuenta_con_rol()` pertenece conceptualmente a cuentas, no a la mecánica SQL general. Sin embargo, la utilizan servicios de distintos contextos. No trasladarla si el resultado es crear propiedades, dependencias y llamadas adicionales en todos los repositorios únicamente para esconder una consulta compartida. La autorización permanece en el servicio/dominio; la consulta recupera la cuenta y sus permisos derivados. El nombre se conserva por ser claro.

Las operaciones SQL con `FOR UPDATE` o `FOR SHARE` requieren una transacción real si se pretende conservar los bloqueos durante varias escrituras. No llamar a una lectura bloqueada sobre una instancia sin cursor esperando que conserve el bloqueo al regresar.

### REP-BASE-02. Corregir el contrato de historial

La implementación de `registrar_historial_estado()` admite `identificador=None`, `dni_objetivo` y `datos`, y devuelve el identificador de la escritura. `IRepositorioTransaccional` no declara `dni_objetivo` y exige un identificador entero, aunque el cambio de tipo de persona registra `None`.

Firma objetivo, adaptada a la implementación:

```python
def registrar_historial_estado(
    self,
    entidad: str,
    identificador: int | None,
    anterior: str | None,
    nuevo: str,
    dni_responsable: str | None,
    observacion: str,
    *,
    dni_objetivo: str | None = None,
    datos: dict[str, object] | None = None,
) -> int: ...
```

Verificar los casos reales que admitan estado nuevo u observación nulos antes de ampliar esos tipos. Alinear `IOperacionesSancion` con la firma compartida sin duplicar definiciones innecesarias; se puede reutilizar el contrato existente si no introduce capacidades que los consumidores o dobles de prueba no implementan.

`FilaHistorialEstado` actualmente describe cinco claves, aunque `consultar_historial_estado()` selecciona `h.*` y `responsable`. Revisar los campos utilizados (identificadores, `dni_responsable`, `dni_objetivo`, `datos`, entidad y estados) y su nulabilidad. El campo JSON puede llegar como texto o como estructura según el conector; definir el tipo y la conversión real en un lugar coherente con los consumidores. No declarar que siempre es un diccionario si el conector devuelve texto.

## 7. Orden de métodos y correspondencia con UML

No ordenar alfabéticamente. Agrupar por flujo funcional, conservar los nombres completos de las entidades y colocar auxiliares privados al final. Las propiedades de repositorios relacionados pueden quedar al principio. Las listas siguientes describen el objetivo después de aplicar los cambios; no son una afirmación de que ya existan todos esos métodos en el ZIP.

| Repositorio | Orden funcional propuesto |
|---|---|
| Persona | `cuentas`; `consultar_personas`, `buscar_personas`, `consultar_persona`, `guardar_persona`, `cambiar_tipo_persona`, `consultar_cambios_tipo_persona`. |
| Cuenta | `consultar_persona_para_cuenta`, `buscar_nombres_de_usuario`, `consultar_id_por_nombre_usuario`, `consultar_cuenta`, `consultar_cuentas_con_bloqueo`, `registrar_cuenta`, `registrar_cuenta_administradora_inicial`, `consultar_cuenta_para_activar`, `consultar_cuenta_para_cambiar_clave`, `guardar_cambios_cuenta`, `cerrar_sesiones_de_cuenta`, `_insertar_cuenta`. |
| Acceso | `consultar_cuenta_por_usuario`, `consultar_cuenta_por_id`, `registrar_ultimo_inicio_de_sesion`, `registrar_sesion`, `consultar_sesion`, `registrar_actividad_sesion`, `cerrar_sesion`, `_consultar_cuenta`. |
| Recurso | `bienes`; `consultar_recursos`, `consultar_recurso`, `guardar_recurso`, `existe_prestamo_pendiente_del_recurso`, `consultar_relaciones_recurso`, `eliminar_recurso`, `consultar_categorias`, `consultar_categoria`, `guardar_categoria`, `consultar_relaciones_categoria`, `eliminar_categoria`. |
| Bien material | `consultar_bienes_materiales`, `consultar_bien_material`, `contar_bienes_disponibles`, `guardar_bien_material`, `validar_numero_serie_por_modelo`, `consultar_prestamo_pendiente`, `consultar_danio_pendiente`, `cambiar_estado_bien_material`, `consultar_relaciones_bien_material`, `eliminar_bien_material`, `_insertar_bien_con_identificador_de_sistema`. |
| Préstamo | `sanciones` y acceso a `bienes` si se aplica; `consultar_prestamos`, `consultar_resumen_prestamos`, `consultar_prestamo`, `consultar_prestamo_operativo_con_bloqueo`, `consultar_politica_aplicada`, `consultar_cupo_persona`, `contar_disponibles_y_reservas_en_espera`, `consultar_datos_para_validar_prestamo`, `guardar_entrega_prestamo`, `guardar_devolucion`, `consultar_evaluacion_danio`, `consultar_ultimo_movimiento_bien`, `rectificar_devolucion`, `registrar_perdida_bien_material`, `cerrar_detalle_por_reposicion`, `consultar_prestamos_por_marcar_vencidos`, `guardar_estado_prestamo`, operaciones de autorización propia; auxiliares al final. |
| Reserva | `prestamos` y colaboradores necesarios; `consultar_recursos_para_reserva`, `consultar_reservas`, `contar_reservas_pendientes`, `consultar_reserva`, `consultar_detalles_de_reserva`, `consultar_datos_para_validar_reserva`, lectura de horario mediante políticas si se aplica, `registrar_reserva`, `consultar_primera_reserva_en_espera`, `consultar_bien_disponible`, `asignar_bien_a_detalle`, `cambiar_estado_bien_reservado` si sigue siendo necesario, `guardar_cambios_reserva`, `consultar_reservas_vencidas`, `bloquear_recurso`, `bloquear_persona`. |
| Ampliación | `consultar_solicitudes_ampliacion`, `contar_solicitudes_ampliacion_pendientes`, `consultar_solicitud_ampliacion`, `consultar_datos_para_ampliar`, `consultar_restricciones_ampliacion`, `registrar_solicitud_ampliacion`, `guardar_ampliacion_detalle`, `resolver_solicitud_ampliacion`, `consultar_detalles_con_solicitudes_improcedentes`, `rechazar_pendiente_del_detalle`. |
| Política | `consultar_politicas_prestamo`, `consultar_politica_prestamo`, `registrar_politica_prestamo`, `desactivar_politica_prestamo`, `eliminar_politica_prestamo`, `consultar_limites_articulos`, `guardar_limite_articulos`, `consultar_horario_y_plazos_de_reserva`, `guardar_horario_y_plazos_de_reserva`. |
| Sanción | `prestamos`, `bienes`; `consultar_sanciones`, `consultar_detalle_sancion`, `consultar_sancion`, `consultar_sancion_por_detalle_prestamo`, `existen_sanciones_activas`, `registrar_sancion`, `guardar_sancion`, `consultar_detalles_de_prestamo_vencidos`, `consultar_sanciones_activas_para_revision`, `consultar_configuracion_sanciones`, `guardar_configuracion_sanciones`. |

En el UML extendido mantener las operaciones públicas reales con los mismos nombres snake_case del código, sus contratos y las colaboraciones necesarias. Ocultar auxiliares privados y detalles de construcción si no aportan a la exposición. No eliminar del modelo conceptual entidades ni relaciones por una refactorización de persistencia. Actualizar los dos diagramas existentes únicamente cuando se confirme la implementación.

### 7.1. Resumen de métodos que cambian

| Actual | Objetivo |
|---|---|
| `RepositorioPersonaSQL.consultar_cuentas_con_bloqueo` / `cerrar_sesiones_de_cuenta` | Acceder a `operacion.cuentas` y retirar delegaciones. |
| `RepositorioCuentaSQL.consultar_id_por_nombre_usuario` seguido de `consultar_cuenta_para_cambiar_clave` al activar | Nueva consulta `consultar_cuenta_para_activar`; conservar los dos métodos existentes para sus otros consumidores. |
| `RepositorioRecursoSQL.guardar_bien_material` / `consultar_bienes_materiales` | Acceder a `operacion.bienes`; retirar delegaciones. |
| `RepositorioRecursoSQL.contar_bienes_disponibles` | Trasladar a `RepositorioBienMaterialSQL`. |
| `guardar_categoria(nombre, descripcion, identificador)` | `guardar_categoria(categoria: CategoriaRecurso)`. |
| `validar_serie_por_modelo` | `validar_numero_serie_por_modelo`. |
| `consultar_condiciones_prestamo` | Retirar si las pruebas equivalentes y todos los consumidores se adaptaron. |
| `guardar_entrega_prestamo(solicitud, plan, fecha)` | Persistir `Prestamo`; mantener información operativa necesaria. |
| `consultar_lineas_de_reserva` | `consultar_detalles_de_reserva`. |
| `registrar_solicitud_ampliacion(prestamo, detalle, solicitante, solicitud, fecha_anterior)` | Recibir `SolicitudAmpliacion` completa. |
| Conteo de listado limitado de ampliaciones | Añadir `contar_solicitudes_ampliacion_pendientes`. |
| Consultas duplicadas de horario | Centralizar en políticas si conserva los bloqueos. |
| `guardar_cambios_sancion` público | `guardar_sancion` tras adaptar recuperación del original. |

## 8. Prioridades y orden de implementación

No aplicar todos los cambios simultáneamente. Primero corregir fallos de funcionamiento; luego simplificar interfaces y finalmente cambiar representación de entidades.

| Etapa | Cambios |
|---|---|
| 1. Integridad y contratos | REP-BASE-02; mantener bloqueos y atomicidad de REP-BASE-01; REP-PER-03 y REP-REC-01 sin romper transacciones. |
| 2. Fallos funcionales | REP-RES-03, REP-AMP-02, REP-AMP-03, REP-SAN-04, REP-SAN-02, REP-REC-02 y el indicador de activación de REP-PER-04. |
| 3. Inventario e historial | REP-PRE-03, REP-REC-05 y REP-PRE-04; verificar devolución, rectificación, pérdida, mantenimiento y reposición. |
| 4. Consultas y persistencia | REP-PER-01/02/05, REP-REC-03/04, REP-PRE-01, REP-RES-01/02, REP-AMP-01, REP-POL-01/02/03/04, REP-SAN-03. |
| 5. Refactorización del dominio | REP-PRE-02 y adaptación de `CuentaAcceso` si se confirma el cambio; integrar acuerdos de servicios y sanciones. |
| 6. Nomenclatura y UML | Actualizar contratos, consumidores, pruebas y diagramas con los nombres realmente implementados. |

No retrasar la corrección de la sanción automática ni la pérdida de referencias JSON hasta completar una refactorización grande. El levantamiento administrativo de sanciones graves se implementa en dominio y servicio según el documento de sanciones; no es una regla SQL nueva.

## 9. Pruebas de aceptación

Ejecutar primero las pruebas actuales como referencia. Después añadir o adaptar las siguientes pruebas. Las pruebas que dependen de MySQL deben ejecutarse con una base de pruebas aislada y conexiones independientes cuando se comprueba concurrencia.

| ID | Caso | Resultado esperado |
|---|---|---|
| PER-01 | Registrar estudiante, docente y administrativo. | Una fila de persona y su especialización correcta. |
| PER-02 | Cambiar tipo institucional con motivo. | Una sola especialización nueva, campos comunes actualizados e historial anterior. |
| PER-03 | Fallar al insertar nueva especialización. | Se revierte el cambio completo. |
| PER-04 | Buscar un nombre completo, DNI y CUI. | Listado y búsqueda rápida encuentran la persona; se mantiene paginación. |
| PER-05 | Desactivar persona con cuenta y sesiones activas. | Se guardan cambios y se cierran sesiones en la misma transacción. |
| PER-06 | Forzar error al guardar persona después del cierre de sesiones. | Las sesiones y el estado conservan sus valores anteriores tras rollback. |
| PER-07 | Intentar desactivar simultáneamente a los últimos administradores. | Se conserva al menos un administrador válido. |
| PER-08 | Registrar primera cuenta administradora desde dos conexiones. | Solo una inicialización tiene éxito. |
| PER-09 | Activar cuenta por nombre de usuario, con código válido y luego inválido. | Se activa solo cuando corresponde; no se pierden las restricciones de seguridad. |
| PER-10 | Mostrar persona con cuenta pendiente de activación. | Indicador correcto, sin hash en listado ni plantilla. |
| PER-11 | Cambiar contraseña propia y restablecer otra cuenta. | Se conservan validaciones y cierre de sesiones. |
| REC-01 | Registrar recurso sin ejemplar. | Solo se registra el recurso. |
| REC-02 | Registrar recurso con primer ejemplar válido. | Se guardan ambos, con su relación. |
| REC-03 | Registrar recurso con datos parciales del primer bien y sin código. | Error comprensible, no se descartan los datos. |
| REC-04 | Fallar el registro del primer bien por código duplicado. | Se revierte también el recurso. |
| REC-05 | Buscar código, serie e identificador de sistema. | Resultado coherente entre catálogo e inventario. |
| REC-06 | Guardar categoría nueva y editarla. | Se persisten los atributos correctos, sin columnas extras. |
| REC-07 | Registrar números de serie iguales para misma marca/modelo simultáneamente. | No se admiten duplicados prohibidos; verificar bloqueos y manejo de conflictos. |
| REC-08 | Cambiar marca/modelo de un recurso con ejemplares que colisionarían. | Rechazo y rollback. |
| REC-09 | Forzar colisión del identificador del sistema. | Reintento solo por ese índice; otros errores no se reintentan. |
| REC-10 | Registrar bien de recurso inexistente. | Error controlado, ninguna fila huérfana. |
| REC-11 | Enviar/recibir de mantenimiento y fallar el historial. | Estado e historial consistentes; rollback ante error. |
| REC-12 | Eliminar categoría, recurso o bien referenciado. | Se rechaza y conserva historial. |
| PRE-01 | Registrar préstamo individual y grupal. | Cabecera, detalles, participantes, estado PRESTADO e historial correctos. |
| PRE-02 | Entregar reserva preparada. | Usa su reserva origen, mantiene cupo y transforma bienes RESERVADO a PRESTADO. |
| PRE-03 | Dos entregas simultáneas del mismo bien. | Solo una operación puede disponer del ejemplar. |
| PRE-04 | Devolver el mismo detalle dos veces. | La segunda operación se rechaza sin movimientos adicionales. |
| PRE-05 | Registrar devolución con estado anterior incompatible. | No se guarda el detalle ni el cambio de estado. |
| PRE-06 | Devolver varios bienes y forzar fallo en uno. | Se respeta la atomicidad del caso de uso. |
| PRE-07 | Rectificar una recepción sin operaciones posteriores. | Se restauran los datos válidos y se conserva la recepción anterior en historial. |
| PRE-08 | Rectificar con otro préstamo o movimiento posterior incompatible. | Rechazo sin modificar inventario. |
| PRE-09 | Registrar discrepancia de un solo detalle. | Solo ese detalle muestra el evento correspondiente. |
| PRE-10 | Registrar pérdida confirmada. | Bien PERDIDO, detalle pendiente y sanción según corresponda. |
| PRE-11 | Recibir un bien propio con autorización. | No se permite decidir unilateralmente la atribución del daño propio. |
| PRE-12 | Consumir dos veces una autorización propia. | Solo un uso válido, con rollback ante fallo del caso de uso. |
| RES-01 | Registrar reserva con varios detalles e integrantes. | Todos se registran o se revierte el conjunto. |
| RES-02 | Preparar dos reservas que compiten por el último bien. | Se respeta prioridad y disponibilidad. |
| RES-03 | Cancelar, rechazar y expirar reservas. | Estado correcto, liberación de bienes cuando procede e historial. |
| RES-04 | Corregir DNI de integrante de reserva activa. | Se actualiza la referencia JSON y se conserva cupo/consulta/entrega. |
| RES-05 | Corregir DNI con error durante actualización de referencias. | Se revierte la edición completa. |
| RES-06 | Transformar reserva en préstamo sin doble conteo. | La exclusión de reserva origen funciona para todos los integrantes. |
| AMP-01 | Registrar solicitud con entidad completa. | Identificadores, motivo, cantidad y fechas guardados correctamente. |
| AMP-02 | Aprobar dos veces o simultáneamente la misma ampliación. | Una sola ampliación efectiva. |
| AMP-03 | Intentar ampliar un detalle devuelto, vencido o regularizado. | Rechazo. |
| AMP-04 | Reportar pérdida de bien con solicitud pendiente. | Solicitud rechazada con motivo e historial en la misma transacción. |
| AMP-05 | Crear más de 200 solicitudes pendientes. | El contador de Inicio devuelve el total real. |
| AMP-06 | Consultar solicitudes sin escribir cambios. | La consulta no modifica estados; el procesador/caso de uso los resuelve. |
| AMP-07 | Resolver solicitud de préstamo propio o ampliar directamente con solicitud pendiente. | Aplicar las reglas acordadas en servicios una vez aprobadas. |
| POL-01 | Editar política vigente. | Nueva versión vigente; la anterior permanece referenciada. |
| POL-02 | Fallar al crear la versión nueva. | Se conserva la versión anterior vigente. |
| POL-03 | Eliminar política referenciada. | Conflicto comprensible, sin borrar historial. |
| POL-04 | Guardar horario y plazos de reserva. | No cambia la configuración de sanciones. |
| POL-05 | Editar horario mientras se registra préstamo/reserva. | Lecturas y escrituras conservan bloqueos y coherencia. |
| POL-06 | Límite no configurado. | No se interpreta como ilimitado. |
| SAN-01 | Buscar sanción por titular e integrantes. | Una sola fila por sanción coincidente. |
| SAN-02 | Procesar retraso sin sanciones anteriores. | Se crea una sola sanción de retraso. |
| SAN-03 | Procesar retraso nuevo tras anular una falta distinta. | El antecedente no impide la nueva sanción. |
| SAN-04 | Procesar repetidamente retraso ya sancionado y levantado/anulado. | No se repite la sanción por el mismo hecho. |
| SAN-05 | Procesar retraso cuya sanción fue reevaluada a otra causa. | No se repite la falta por ignorar su historial. |
| SAN-06 | Procesar detalle con sanción activa de otra causa. | No se insertan dos sanciones activas. |
| SAN-07 | Procesar más de 100 detalles candidatos. | Los lotes sucesivos avanzan sin quedar atascados. |
| SAN-08 | Cambiar configuración de sanciones. | Las sanciones anteriores mantienen sus valores históricos. |
| SAN-09 | Levantar grave regularizada antes del plazo como administrador. | Estado LEVANTADA, responsable y justificación en historial. |
| SAN-10 | Intentar el mismo levantamiento como encargado o participante. | Rechazo. |
| SAN-11 | Cumplimiento automático de leve/grave regularizada vencida. | CUMPLIDA; no se altera el criterio automático. |
| SAN-12 | Recuperar original después de reposición. | Original en MANTENIMIENTO; reemplazo conservado; fecha registrada en entidad sanción. |
| SAN-13 | Fallar durante regularización/reposición/recuperación. | Sanción, préstamo e inventario revierten juntos. |
| SAN-14 | Levantar una sanción cuando la persona tiene otra activa. | La otra sanción sigue bloqueando las operaciones. |
| BASE-01 | Registrar historial de cambio de tipo con id de entidad nulo y DNI objetivo. | Contrato e implementación compatibles. |
| BASE-02 | Consultar y recuperar datos JSON de historial. | Tipos y datos coherentes, sin perder registros antiguos. |

## 10. Resultado esperado y límites

La estructura final conserva diez repositorios de los cuatro contextos (tres de personas y usuarios, dos de recursos, tres de préstamos y dos de control), más la base SQL existente. No se necesitan nuevos repositorios genéricos, controladores, entidades, tablas ni capas por las correcciones propuestas. Las mejoras principales son la asignación clara de responsabilidades, la reducción de delegaciones repetidas, las escrituras explícitas y el mantenimiento de las reglas transaccionales.

Se han consolidado las observaciones de las cuatro revisiones anteriores y contrastado los métodos, consultas y contratos relevantes con los archivos extraídos del ZIP. Se mantienen como propuestas las firmas objetivo, la centralización de bloqueos, el uso de entidades completas y la adaptación de referencias JSON. En particular, no se presenta la actualización de estado sin condición como una carrera reproducida: es una protección adicional cuya necesidad y compatibilidad deben verificarse con los bloqueos existentes. Tampoco se impone una solución de esquema nueva para distinguir sanciones históricas; debe comprobarse la identidad del hecho mediante los datos existentes y su historial.

No se han aplicado cambios a la aplicación ni a los UML. No se han ejecutado nuevas pruebas de integración con MySQL en esta consolidación. Las pruebas de aceptación anteriores son casos pendientes de ejecutar una vez implementados los cambios, no resultados de pruebas pasadas.
