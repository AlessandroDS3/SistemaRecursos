# Observaciones y ajustes de la base de datos

Sistema de préstamo de recursos | MySQL 8

## 1. Alcance y criterio de revisión

Este documento consolida la revisión de la base de datos de `rediseno-y-cierre-pendientes-fd3f50f.zip`. Sirve como guía de implementación junto con los documentos de dominio, controladores, servicios, repositorios y sanciones. Los cambios todavía no se han aplicado.

Archivos de referencia:

- `sql/schema.sql`: estructura para una instalación nueva de `prestamos_escuela`.
- `sql/datos_prueba.sql`: estructura y datos de demostración de `prestamos_escuela_pruebas`.
- `sql/reportes_consultas_aplicacion.sql`: consultas de referencia; no sustituye las consultas que ejecutan los repositorios.
- `repositorio/personas_usuarios/`, `repositorio/recursos/`, `repositorio/prestamos/`, `repositorio/control/` y `repositorio/reportes/`.
- `dominio/gestion_personas_usuarios/`, `dominio/gestion_recursos/`, `dominio/gestion_prestamos/` y `dominio/gestion_control/`.
- `herramientas/migrar_sanciones.py` y las demás herramientas de migración que resulten afectadas.

Criterio: mantener el diseño sencillo, corregir inconsistencias, aprovechar las restricciones de MySQL y dejar las reglas de negocio en el dominio y los servicios. No incorporar triggers, repositorios genéricos ni nuevas tablas solo para resolver estas observaciones.

**Clasificación de las propuestas:**

- **Corrección:** problema de integridad, comportamiento o mantenimiento que conviene resolver.
- **Simplificación propuesta:** cambio que requiere decidir si se conserva información existente o una funcionalidad.
- **Conservar:** estructura que ya cumple una responsabilidad distinta.
- **Evaluar:** medida técnica cuya utilidad o compatibilidad debe comprobarse en MySQL.

Los ejemplos SQL que siguen ilustran el diseño objetivo. No constituyen un script de migración ejecutado ni listo para importar sin comprobar los datos y las dependencias de cada instalación.

## 2. Estructura general

El esquema contiene 20 tablas:

| Contexto | Tablas | Cantidad |
|---|---|---:|
| Personas y usuarios | `persona`, `estudiante`, `docente`, `administrativo`, `usuario_sistema`, `sesion_usuario` | 6 |
| Recursos | `categoria_recurso`, `recurso`, `bien_material` | 3 |
| Préstamos | `prestamo`, `detalle_prestamo`, `participante_prestamo`, `reserva`, `detalle_reserva`, `solicitud_ampliacion` | 6 |
| Control | `politica_prestamo`, `limite_articulos_prestamo`, `configuracion_general`, `sancion` | 4 |
| Compartido | `historial_estado` | 1 |
| Total | | 20 |

**Conservar las 20 tablas.** No recuperar tablas separadas de incidencia, mantenimiento, ampliación efectiva, rol o procesador. Las columnas generadas que sirven para restricciones de unicidad son mecanismos de persistencia, no entidades ni atributos de negocio que deban aparecer necesariamente en el UML.

## 3. Personas y usuarios

### BD-01. Garantizar una única especialización de Persona

**Corrección.** Las tres tablas institucionales tienen una clave primaria que también es clave foránea hacia `persona.dni`. Sin embargo, las restricciones independientes no impiden que una persona pertenezca a dos especializaciones simultáneamente o a ninguna.

```mermaid
erDiagram
    PERSONA ||--o| ESTUDIANTE : especializacion
    PERSONA ||--o| DOCENTE : especializacion
    PERSONA ||--o| ADMINISTRATIVO : especializacion
    PERSONA ||--o| USUARIO_SISTEMA : tiene
    USUARIO_SISTEMA ||--o{ SESION_USUARIO : registra
```

La exclusividad es una regla adicional: entre estudiante, docente y administrativo debe existir exactamente una especialización por persona.

Mantener la estructura. El servicio de personas y `RepositorioPersonaSQL` deben registrar los campos comunes y la especialización dentro de la misma transacción. Si cambia el tipo, eliminar la fila anterior, insertar la nueva, guardar los campos comunes y registrar el historial. Si falla una escritura, revertir toda la operación. No duplicar la actualización de la especialización recién insertada, según el acuerdo de repositorios.

Consulta de comprobación de datos:

```sql
SELECT p.dni,
       (e.dni IS NOT NULL) + (d.dni IS NOT NULL)
         + (a.dni IS NOT NULL) AS especializaciones
FROM persona p
LEFT JOIN estudiante e ON e.dni = p.dni
LEFT JOIN docente d ON d.dni = p.dni
LEFT JOIN administrativo a ON a.dni = p.dni
WHERE (e.dni IS NOT NULL) + (d.dni IS NOT NULL)
        + (a.dni IS NOT NULL) <> 1;
```

El resultado esperado es cero filas. Esta consulta verifica los datos; no convierte por sí sola la regla en una restricción de base de datos. No añadir triggers.

### BD-02. Actualizar integrantes de reservas al corregir el DNI

**Corrección de integridad.** Las referencias relacionales al DNI utilizan `ON UPDATE CASCADE`, pero `reserva.participantes` es una columna JSON. MySQL no cambia automáticamente los valores almacenados dentro de ese arreglo.

Ejemplo: una persona pasa del DNI `12345678` a `12345679`. Sus préstamos y referencias con clave foránea se actualizan, pero una reserva grupal puede conservar `12345678` como integrante.

Efectos posibles: búsqueda de reservas propias incorrecta, cálculo del cupo incompleto y fallo de validación al entregar una reserva.

Propuesta:

1. Mantener por ahora el arreglo JSON para no introducir una tabla adicional.
2. Durante `guardar_persona(persona, documento_anterior)`, cuando cambie el DNI, consultar y bloquear las reservas que contengan el DNI anterior.
3. Sustituir exactamente ese elemento del arreglo por el nuevo DNI, sin modificar los demás integrantes ni duplicar participantes.
4. Guardar las referencias de reservas y la edición de la persona dentro de la misma transacción. Coordinar los bloqueos con el registro y entrega de reservas para que no se cree una nueva referencia al DNI anterior durante la edición.
5. Conservar el historial de cambio. No reemplazar indiscriminadamente DNI dentro de todo `historial_estado.datos`, pues algunos valores describen acontecimientos históricos.

Consulta para localizar las reservas afectadas (parámetro del conector MySQL):

```sql
SELECT id_reserva, participantes
FROM reserva
WHERE JSON_CONTAINS(participantes, JSON_QUOTE(%s))
ORDER BY id_reserva
FOR UPDATE;
```

Puede reconstruirse el arreglo en Python y guardarse con parámetros SQL. No utilizar `REPLACE` sobre el texto JSON completo, ya que podría modificar cadenas que no son el DNI buscado. Conservar los códigos con ceros iniciales como cadenas.

Archivos afectados: `repositorio/personas_usuarios/repositorio_persona_sql.py`, `servicios/personas_usuarios/servicio_persona.py`, contrato correspondiente y pruebas de personas, reservas y cupo. No abrir una conexión independiente para la actualización de reservas.

### BD-03. Conservar la cuenta y sus estados independientes

**Conservar.** No eliminar atributos de `usuario_sistema` por considerar que duplican `persona`.

| Atributo | Responsabilidad |
|---|---|
| `id_usuario` | Identificar una cuenta. |
| `dni_persona` | Asociarla a una persona. |
| `nombre_usuario` | Identificación para autenticarse. |
| `contrasena_hash` | Guardar la credencial protegida. |
| `debe_cambiar_clave` | Activación y restablecimiento del acceso. |
| `rol` | Permisos fijos del sistema. |
| `estado_cuenta` | Estado administrativo de la cuenta. |
| `ultimo_acceso` | Último inicio de sesión. |

Una persona puede estar activa y tener una cuenta bloqueada o inactiva. Mantener ambos estados, los tres roles fijos, la protección del último administrador y las sesiones. No añadir una tabla `rol`. La simplificación de `CuentaAcceso` en Python no exige cambiar estas tablas.

## 4. Recursos

### BD-04. Hacer obligatorio el identificador del sistema

**Corrección propuesta.** `bien_material.identificador_sistema` admite `NULL`, aunque `RepositorioBienMaterialSQL._insertar_bien_con_identificador_de_sistema()` genera el identificador durante el registro.

Conservar las cuatro identificaciones:

| Campo | Finalidad |
|---|---|
| `id_bien` | Clave primaria interna. |
| `codigo_inventario` | Identificación institucional. |
| `identificador_sistema` | Identificación generada por el sistema. |
| `numero_serie` | Identificación del fabricante, cuando existe. |

Antes de modificar la columna, verificar los registros existentes:

```sql
SELECT id_bien, codigo_inventario
FROM bien_material
WHERE identificador_sistema IS NULL
   OR TRIM(identificador_sistema) = '';
```

Completar esos identificadores utilizando la lógica de generación existente, conservando los ya asignados y comprobando colisiones. Mantener `uq_bien_identificador_sistema`.

**Atención a los datos de prueba:** actualmente `datos_prueba.sql` inserta los bienes sin `identificador_sistema` y después lo asigna mediante un `UPDATE`. Si se convierte la columna en obligatoria, esa carga fallará. Adaptar los `INSERT` de demostración para que incluyan un identificador válido y único desde el inicio; adaptar también herramientas y pruebas que inserten bienes directamente. No usar una cadena vacía como valor provisional.

Cuando los datos y consumidores estén preparados, la definición objetivo es:

```sql
identificador_sistema VARCHAR(20) NOT NULL,
UNIQUE KEY uq_bien_identificador_sistema (identificador_sistema)
```

En una base existente, el cambio de nulabilidad se realiza después de la limpieza:

```sql
ALTER TABLE bien_material
MODIFY COLUMN identificador_sistema VARCHAR(20) NOT NULL;
```

No eliminar el mecanismo de reintento por colisión del identificador.

### BD-05. Revisar el índice por marca y modelo

**Evaluar.** El repositorio comprueba que la serie no se repita para la misma marca y modelo mediante lecturas con bloqueo. `recurso` no tiene un índice compuesto para esa búsqueda.

Candidato:

```sql
CREATE INDEX idx_recurso_marca_modelo
ON recurso (marca, modelo);
```

Comprobar el plan de ejecución con `EXPLAIN` y las pruebas de concurrencia. Un índice puede mejorar la búsqueda y reducir el alcance de ciertos bloqueos, pero por sí solo no garantiza la unicidad del número de serie entre tablas. Mantener la validación actual y su coordinación transaccional al registrar un bien o editar su recurso.

No declarar `numero_serie` como `UNIQUE` global: la regla vigente se aplica a la combinación de marca, modelo y serie. Tampoco declarar marca y modelo como únicos si pueden existir distintos recursos que compartan esos datos.

### BD-06. Conservar los estados del inventario

**Conservar.** `DISPONIBLE`, `PRESTADO`, `RESERVADO`, `DANADO`, `MANTENIMIENTO`, `PERDIDO`.

No añadir `condicion_actual` ni una tabla de mantenimiento. La información sobre reparaciones, responsables y cambios de estado se registra en `historial_estado`.

Corregir, en los servicios y repositorios, el cambio manual de un bien `PERDIDO` que ya fue repuesto: la recuperación del original debe seguir la operación acordada en sanciones y pasar por la revisión correspondiente. El estado por sí solo no permite distinguir todos los casos de pérdida y reposición. No intentar resolver esta regla con un `CHECK` que consulte otras tablas.

## 5. Préstamos

### BD-07. Revisar `fecha_solicitud` de prestamo

**Simplificación propuesta, pendiente de decisión.** Actualmente `prestamo` guarda `fecha_solicitud` y `fecha_entrega`. `guardar_entrega_prestamo()` asigna la misma fecha a ambas. No hay un préstamo pendiente de aprobación: la operación se registra al entregar los bienes.

```sql
fecha_solicitud DATETIME NOT NULL,
fecha_entrega DATETIME
```

Propuesta: si el préstamo nace exclusivamente con la entrega, utilizar `fecha_entrega` como fecha principal y prescindir de `fecha_solicitud` del préstamo. Sin embargo, `datos_prueba.sql` sí contiene valores diferentes para las dos fechas. No eliminar información histórica sin confirmar que ya no se necesita.

```sql
SELECT id_prestamo, fecha_solicitud, fecha_entrega
FROM prestamo
WHERE fecha_entrega IS NULL
   OR NOT (fecha_solicitud <=> fecha_entrega);
```

Si se acepta el cambio:

- Adaptar `Prestamo`, sus conversiones, `guardar_entrega_prestamo()`, consultas, plantillas, reportes, pruebas y herramientas de migración.
- Verificar que todos los préstamos tienen fecha de entrega; evaluar `fecha_entrega DATETIME NOT NULL` si esa es la regla definitiva.
- Preservar o exportar las fechas históricas diferentes antes de retirar la columna. Modificar las inserciones de `datos_prueba.sql`.

**No confundir:** `reserva.fecha_solicitud` y `solicitud_ampliacion.fecha_solicitud` siguen siendo necesarias. El cambio propuesto afecta únicamente al préstamo.

### BD-08. Revisar `condicion_entrega`

**Simplificación propuesta, pendiente de decisión.** `detalle_prestamo.condicion_entrega` admite `BUENO` y `DANADO`, con valor predeterminado `BUENO`. El registro de entrega actual siempre guarda `CondicionBien.BUENO` porque selecciona bienes disponibles.

```sql
SELECT id_detalle, id_bien, condicion_entrega
FROM detalle_prestamo
WHERE condicion_entrega <> 'BUENO';
```

Si la regla definitiva establece que todos los bienes se entregan en buen estado y no se requiere registrar la condición explícita en el comprobante o historial, puede retirarse el atributo. Antes de hacerlo, revisar `DetallePrestamo`, consultas, reportes, plantillas, importaciones, datos históricos y pruebas. Si existen condiciones históricas diferentes o la comparación entre entrega y devolución necesita el dato explícito, conservarlo.

Mantener `condicion_devolucion`, `observaciones_entrega` y `observaciones_devolucion`. Mantener la enumeración `CondicionBien`, pues se utiliza para la recepción y regularización de bienes. No sustituir la condición de devolución por el estado actual de inventario.

### BD-09. Impedir dos préstamos pendientes del mismo bien

**Corrección de integridad.** Actualmente `UNIQUE (id_prestamo,id_bien)` impide repetir un bien en un mismo préstamo, pero no garantiza su exclusividad entre diferentes préstamos abiertos.

El repositorio ya bloquea los bienes para validar la entrega. La nueva restricción sería una defensa adicional, no un sustituto del bloqueo.

Primero comprobar datos:

```sql
SELECT id_bien, COUNT(*) AS detalles_pendientes
FROM detalle_prestamo
WHERE fecha_devolucion IS NULL
  AND fecha_regularizacion IS NULL
GROUP BY id_bien
HAVING COUNT(*) > 1;
```

Resolver cualquier resultado mediante una revisión del préstamo real, no eliminando filas automáticamente.

Definición objetivo para `detalle_prestamo`:

```sql
bien_pendiente INT GENERATED ALWAYS AS (
    CASE
        WHEN fecha_devolucion IS NULL
         AND fecha_regularizacion IS NULL
        THEN id_bien
        ELSE NULL
    END
) STORED,
UNIQUE KEY uq_bien_pendiente (bien_pendiente)
```

MySQL permite varios `NULL` en un índice único. Por ello pueden conservarse varios préstamos históricos del mismo bien, pero solo un detalle pendiente.

Casos a comprobar: entrega simultánea, devolución parcial, pérdida sin regularización, reposición, nueva entrega después de devolver y rectificación de una devolución. Si el bien ya tiene otro préstamo pendiente, una rectificación que reabra el anterior debe rechazarse de forma comprensible y revertir sus cambios. No incluir `bien_pendiente` en las escrituras ni en la entidad de dominio.

### BD-10. Conservar el estado de prestamo

**Conservar.** `ACTIVO`, `VENCIDO`, `DEVUELTO`, `PARCIALMENTE_DEVUELTO`, `REGULARIZADO`.

Aunque el estado puede deducirse de los detalles, se mantiene para las consultas y el seguimiento. El dominio calcula el estado correspondiente y el repositorio lo guarda en la misma transacción que modifica los detalles. El procesador automático atiende los vencimientos; no añadir una tabla para el procesador ni un estado de detalle que duplique sus fechas.

## 6. Reservas

### BD-11. Garantizar que el bien asignado pertenezca al recurso solicitado

**Corrección de integridad.** `detalle_reserva` tiene dos claves foráneas independientes, una por `id_recurso` y otra por `id_bien`. Ambas pueden ser válidas aunque el bien pertenezca a otro recurso.

Consulta de comprobación:

```sql
SELECT dr.id_detalle_reserva, dr.id_reserva,
       dr.id_recurso AS recurso_solicitado,
       b.id_recurso AS recurso_del_bien, dr.id_bien
FROM detalle_reserva dr
JOIN bien_material b ON b.id_bien = dr.id_bien
WHERE dr.id_recurso <> b.id_recurso;
```

Propuesta: incorporar una clave candidata compuesta en `bien_material` y una clave foránea compuesta en `detalle_reserva`.

```sql
ALTER TABLE bien_material
ADD UNIQUE KEY uq_bien_recurso (id_bien, id_recurso);

ALTER TABLE detalle_reserva
ADD CONSTRAINT fk_detalle_reserva_bien_recurso
FOREIGN KEY (id_bien, id_recurso)
REFERENCES bien_material (id_bien, id_recurso);
```

La columna `id_bien` sigue admitiendo `NULL` cuando la reserva todavía no está preparada. Mantener la clave foránea individual de `id_recurso`, porque debe validarse incluso cuando el bien aún no está asignado. Revisar si la clave foránea individual de `id_bien` resulta redundante después del cambio; solo retirarla cuando la compuesta esté verificada. Consultar `SHOW CREATE TABLE detalle_reserva` para obtener su nombre real.

No modificar el significado de una reserva histórica cambiando automáticamente el recurso de sus detalles. Revisar también las restricciones de edición de bienes y el efecto de esta clave sobre cualquier operación que permita cambiar un bien de recurso.

### BD-12. Un préstamo generado por una sola reserva

**Corrección.** `reserva.id_prestamo_ref` admite `NULL`, pero no tiene una restricción de unicidad.

```sql
SELECT id_prestamo_ref, COUNT(*) AS reservas
FROM reserva
WHERE id_prestamo_ref IS NOT NULL
GROUP BY id_prestamo_ref
HAVING COUNT(*) > 1;
```

Si no hay conflictos, añadir:

```sql
ALTER TABLE reserva
ADD UNIQUE KEY uq_reserva_prestamo (id_prestamo_ref);
```

La relación sigue siendo opcional mientras la reserva no se atienda. No permite asociar el mismo préstamo a dos reservas. El servicio debe mantener la regla de entrega de todos los detalles en una sola transacción, con el registro del préstamo, sus participantes, cambios del inventario e historial.

### BD-13. Conservar el encabezado y los detalles de reserva

**Conservar.** `reserva` contiene los datos comunes, plazos, titular, integrantes y estado. `detalle_reserva` contiene cada recurso solicitado y el bien asignado cuando corresponde. No crear un registro de reserva separado por cada ejemplar.

Mantener los participantes en JSON por ahora, con la corrección BD-02. Esta representación requiere controles del servicio para la existencia y vigencia de las personas; no tiene las garantías referenciales de una tabla relacional de participantes. Se mantiene como decisión de simplicidad del proyecto, no como garantía equivalente a una clave foránea.

## 7. Solicitudes de ampliación

### BD-14. Eliminar la referencia redundante al préstamo

**Corrección y simplificación propuesta.** `solicitud_ampliacion` contiene `id_prestamo` e `id_detalle`. El detalle ya pertenece a un préstamo, y las claves foráneas independientes no garantizan que las dos referencias coincidan.

```mermaid
flowchart LR
    S[solicitud_ampliacion] -->|id_detalle| D[detalle_prestamo]
    D -->|id_prestamo| P[prestamo]
```

Comprobación inicial:

```sql
SELECT s.id_solicitud, s.id_prestamo AS prestamo_guardado,
       d.id_prestamo AS prestamo_del_detalle, s.id_detalle
FROM solicitud_ampliacion s
JOIN detalle_prestamo d ON d.id_detalle = s.id_detalle
WHERE s.id_prestamo <> d.id_prestamo;
```

Resolver cualquier inconsistencia antes de eliminar el campo. La propuesta es conservar `id_detalle` como referencia persistente y recuperar el préstamo mediante un `JOIN`:

```sql
SELECT s.*, d.id_prestamo
FROM solicitud_ampliacion s
JOIN detalle_prestamo d ON d.id_detalle = s.id_detalle
WHERE s.id_solicitud = %s;
```

Archivos y consumidores que deben adaptarse:

- `dominio/gestion_prestamos/solicitud_ampliacion.py`: revisar `id_prestamo` como dato derivado; no conservarlo como atributo persistente duplicado.
- `repositorio/prestamos/repositorio_ampliacion_prestamo_sql.py`: `registrar_solicitud_ampliacion()`, `consultar_solicitud_ampliacion()`, `consultar_solicitudes_ampliacion()`, `consultar_detalles_con_solicitudes_improcedentes()` y las demás lecturas que utilizan `s.id_prestamo` o `SELECT *`.
- Sustituir filtros `s.id_prestamo` por `d.id_prestamo` tras comprobar el `JOIN` correspondiente. Conservar el alias `id_prestamo` en las consultas de presentación que lo necesiten para los enlaces.
- Ajustar servicios, contratos, plantillas, datos de prueba, reportes y pruebas. No confundir eliminar la columna con eliminar el dato de las vistas.

Después de preparar los consumidores, retirar la clave foránea de `id_prestamo` (obtener su nombre con `SHOW CREATE TABLE solicitud_ampliacion`) y la columna en el esquema objetivo. No ejecutar un `DROP COLUMN` sin modificar antes las consultas dependientes.

Conservar `uq_solicitud_pendiente (id_detalle, pendiente)`. No recuperar una tabla de ampliación efectiva: el nuevo plazo, `detalle_prestamo.ampliado` y el historial representan esa operación.

## 8. Control

### BD-15. Configuración general en una única tabla

**Conservar y corregir el flujo de instalación.** `configuracion_general` contiene los datos de tres conceptos:

| Concepto | Columnas |
|---|---|
| Horario de atención | `hora_apertura`, `hora_cierre`, `dias_atencion` |
| Configuración de reservas | `plazo_espera`, `unidad_espera`, `plazo_retiro`, `unidad_retiro` |
| Configuración de sanciones | `dias_leve`, `dias_grave`, `dias_espera_perdida` |

No dividirla en tres tablas. Conservar la clave primaria `id_configuracion` y la restricción `id_configuracion=1`.

`schema.sql` crea la tabla vacía, mientras que `datos_prueba.sql` inserta una configuración de demostración. En una instalación nueva, debe quedar claro qué configuraciones faltan antes de registrar operaciones que las requieren. Si la escritura de sanciones requiere la fila inicial, indicar que primero se debe configurar el horario y los plazos de reserva. No utilizar silenciosamente los horarios de demostración como reglamento real de la escuela.

Mantener columnas explícitas en las escrituras de cada grupo de configuración, según el acuerdo de repositorios. Al modificar horarios y plazos de reserva, no sobrescribir las duraciones de sanciones. Conservar los bloqueos de lectura y escritura adecuados. No añadir una nueva clase de persistencia únicamente para separar la tabla.

### BD-16. Conservar las versiones de las políticas de préstamo

**Conservar.** `politica_prestamo.categoria_vigente` es una columna generada que, junto con `tipo_persona`, garantiza como máximo una política vigente por combinación de categoría y tipo institucional.

```sql
categoria_vigente INT GENERATED ALWAYS AS (
    CASE WHEN vigente THEN id_categoria ELSE NULL END
) STORED,
UNIQUE KEY uq_politica_persona_categoria_vigente
    (tipo_persona, categoria_vigente)
```

El servicio desactiva la versión anterior y registra la nueva en la misma transacción. Los préstamos mantienen la referencia `detalle_prestamo.id_politica` a la versión que les correspondía. No modificar ni eliminar una política histórica utilizada por un préstamo. Mantener la separación de `limite_articulos_prestamo` por tipo de persona; no convertir `NULL` en un cupo ilimitado.

### BD-17. Conservar la configuración histórica de las sanciones

**Conservar.** Los campos `dias_leve`, `dias_grave` y `dias_espera_perdida` también existen en `sancion`, porque representan los valores aplicados al crearla. No sustituirlos por un `JOIN` con la configuración vigente. Un cambio posterior de 180 a 90 días no debe modificar retroactivamente una sanción anterior.

Conservar además `uq_sancion_activa_detalle (id_detalle, activa_unica)`. Permite una sola sanción activa por detalle y varias sanciones históricas. La corrección de sanciones por retraso posterior a otras faltas debe aplicarse en la consulta de candidatos y las reglas de aplicación, no retirando ese índice.

### BD-18. Reforzar la coherencia de las sanciones

**Evaluar e implementar después de comprobar datos y reglas.** Revisar las siguientes condiciones:

| Situación | Condición de coherencia |
|---|---|
| ACTIVA | No debe tener fecha de cierre. |
| CUMPLIDA, LEVANTADA o ANULADA | Debe tener fecha de cierre. |
| LEVANTADA | Regularizada, con responsable y justificación. |
| CUMPLIDA | Regularizada, con fecha de fin alcanzada; no aplica a una MUY_GRAVE. |
| MUY_GRAVE | Sin fecha de finalización automática. |
| Regularización por REPOSICION | Debe conservar el identificador del bien recibido como reposición. |

Ejemplo de comprobación previa:

```sql
SELECT id_sancion, estado, gravedad, fecha_fin, fecha_cierre,
       fecha_regularizacion, dni_cierre, justificacion_cierre
FROM sancion
WHERE (estado = 'ACTIVA' AND fecha_cierre IS NOT NULL)
   OR (estado <> 'ACTIVA' AND fecha_cierre IS NULL)
   OR (estado = 'LEVANTADA' AND (
       fecha_regularizacion IS NULL OR dni_cierre IS NULL
       OR COALESCE(TRIM(justificacion_cierre), '') = ''))
   OR (estado = 'CUMPLIDA' AND (
       gravedad = 'MUY_GRAVE' OR fecha_regularizacion IS NULL
       OR fecha_fin IS NULL OR fecha_cierre < fecha_fin))
   OR (gravedad = 'MUY_GRAVE' AND fecha_fin IS NOT NULL)
   OR (tipo_regularizacion = 'REPOSICION' AND id_bien_reposicion IS NULL);
```

No modificar automáticamente los registros señalados. Distinguir datos antiguos, casos legítimos de migración y errores. Verificar también las reevaluaciones que cambian la causa o gravedad y los casos de recuperación posterior del original.

Una vez comprobada la coherencia, se pueden incorporar `CHECK` sencillos de una sola fila. Ejemplo de condición de cierre:

```sql
CHECK (
    (estado = 'ACTIVA' AND fecha_cierre IS NULL)
    OR (estado <> 'ACTIVA' AND fecha_cierre IS NOT NULL)
)
```

No utilizar `UTC_TIMESTAMP()` en un `CHECK` para decidir si hoy ha vencido el plazo. El cumplimiento se valida en el dominio y procesador; una comparación de fechas históricas guardadas puede comprobarse en SQL cuando corresponda.

**Importante: respetar el acuerdo de levantamiento.** El encargado puede levantar sanciones leves; el administrador puede levantar leves, graves y muy graves aunque no haya finalizado el plazo, siempre que estén activas y regularizadas, exista justificación y el operador no sea titular ni integrante del préstamo. La sanción muy grave no se cumple automáticamente. La anulación por error es una operación diferente y no debe exigir regularización.

No añadir una restricción que obligue a que `fecha_cierre >= fecha_fin` para las sanciones LEVANTADAS. Esa comparación corresponde únicamente al cumplimiento automático. Los permisos y la participación del operador se validan en los servicios, no en la base de datos.

## 9. Historial

### BD-19. Mantener una sola tabla de historial

**Conservar.** `historial_estado` contiene entidad, identificador, estado anterior y nuevo, fecha, observación, DNI responsable, DNI objetivo y datos JSON.

Mantener `dni_objetivo`, utilizado en cambios de tipo institucional y otras operaciones que necesitan identificar a la persona afectada. Corregir su correspondencia con el contrato transaccional, como ya se indicó en el MD de repositorios.

Conservar `INCIDENCIA_HISTORICA` mientras existan `herramientas/migrar_sanciones.py`, registros migrados o datos de demostración que utilicen esa categoría. Aunque no se crean nuevas incidencias como entidad, los registros anteriores tienen valor histórico. El archivo `datos_prueba.sql` contiene filas de ese tipo; no basta con eliminar el script de migración para poder retirar el valor del `ENUM`.

Para las nuevas discrepancias y devoluciones, guardar identificadores y códigos de evento en `datos` (por ejemplo, `id_detalle`, `id_prestamo`, `evento`) según los acuerdos previos. No identificar una operación por la redacción de `observacion`. Las rectificaciones deben conservar los hechos originales, el responsable y el motivo, sin borrar el historial.

## 10. Archivos SQL y datos de demostración

### BD-20. Evitar dos esquemas que diverjan

**Corrección de mantenimiento.** `schema.sql` y `datos_prueba.sql` contienen las definiciones de las mismas 20 tablas. El segundo es actualmente una carga autónoma de esquema y datos, con una base separada.

Propuesta de responsabilidades:

| Archivo | Responsabilidad |
|---|---|
| `schema.sql` | Fuente oficial de la estructura. |
| `datos_prueba.sql` | Datos ficticios, ejemplos históricos y casos de demostración. |
| `reportes_consultas_aplicacion.sql` | Consultas de referencia para revisar resultados. |

No romper la instalación sencilla por Workbench. Hay dos alternativas:

1. Mantener el SQL de demostración autónomo, pero generar o sincronizar sus definiciones a partir del esquema oficial y comprobar su igualdad. Esta alternativa conserva la carga actual desde un único archivo.
2. Separar estructura y datos. Documentar cómo crear la base de pruebas con la estructura oficial y después cargar los datos. No ejecutar `schema.sql` tal como está sobre la base equivocada: contiene `CREATE DATABASE` y `USE prestamos_escuela`, mientras que la demostración utiliza `prestamos_escuela_pruebas`. Adaptar la selección de base antes de separar los archivos.

Para el proyecto actual, resulta razonable conservar la carga autónoma y verificar que ambas definiciones sean iguales. No incorporar un gestor de migraciones complejo solo para resolver la duplicación.

`CREATE TABLE IF NOT EXISTS` no actualiza las columnas, índices o restricciones de una tabla existente. Si se desea conservar una base anterior, se necesita una migración específica o una reconstrucción controlada de la base de demostración. Los `ALTER TABLE` de MySQL pueden provocar confirmaciones implícitas; no asumir que todos los cambios DDL se revierten con `ROLLBACK`.

### BD-21. Retirar el hash de las consultas de referencia

**Corrección.** La consulta 10 de `reportes_consultas_aplicacion.sql`, «Cuenta de la sesión», selecciona `u.contrasena_hash`. No se necesita ese dato para revisar los campos de sesión.

```sql
SET @id_usuario = 1;
SELECT u.id_usuario, p.dni, u.nombre_usuario,
       u.rol, u.estado_cuenta, u.debe_cambiar_clave,
       p.estado AS estado_persona, p.nombres, p.apellidos
FROM usuario_sistema u
JOIN persona p ON p.dni = u.dni_persona
WHERE u.id_usuario = @id_usuario;
```

No retirar el hash de las consultas internas de autenticación que sí lo necesitan. No enviarlo a las plantillas, reportes, historial ni respuestas JSON. Las cuentas y claves de demostración son exclusivas de la base de pruebas.

## 11. Resumen y prioridad de implementación

| ID | Observación | Acción | Prioridad |
|---|---|---|---|
| BD-01 | Especialización institucional exclusiva | Validación y transacción; sin triggers | Alta |
| BD-02 | DNI en JSON no se actualiza | Actualizar reservas en la misma transacción | Alta |
| BD-03 | Cuenta y estado institucional independientes | Conservar | Mantener |
| BD-04 | Identificador del sistema nullable | Completar datos, adaptar carga y exigir NOT NULL | Media |
| BD-05 | Búsqueda de marca y modelo | Evaluar índice y concurrencia | Baja |
| BD-06 | Estado y mantenimiento del inventario | Conservar; corregir transición de perdido repuesto | Alta |
| BD-07 | Fecha de solicitud del préstamo | Decidir si se elimina | Pendiente de decisión |
| BD-08 | Condición de entrega siempre BUENO | Decidir si se elimina | Pendiente de decisión |
| BD-09 | Un bien en dos préstamos pendientes | Añadir unicidad condicional | Alta |
| BD-10 | Estado del préstamo | Conservar | Mantener |
| BD-11 | Bien asignado de otro recurso | Añadir referencia compuesta | Alta |
| BD-12 | Un préstamo asociado a varias reservas | Añadir unicidad | Alta |
| BD-13 | Encabezado, detalles y JSON de reservas | Conservar con BD-02 | Mantener |
| BD-14 | Referencia redundante al préstamo en ampliación | Eliminar tras adaptar consumidores y verificar datos | Alta |
| BD-15 | Configuración general sin fila inicial | Aclarar instalación y mantener tabla única | Media |
| BD-16 | Versiones de políticas | Conservar | Mantener |
| BD-17 | Configuración histórica de sanciones | Conservar | Mantener |
| BD-18 | Coherencia de cierres y regularización | Revisar datos y reforzar restricciones compatibles | Alta |
| BD-19 | Historial e incidencia histórica | Conservar y estructurar eventos | Media |
| BD-20 | Definiciones repetidas | Sincronizar o separar sin romper instalación | Media |
| BD-21 | Hash en consulta de referencia | Retirar | Media |

## 12. Orden recomendado

1. Respaldar la base existente y trabajar primero con `prestamos_escuela_pruebas`, nunca con una base real para experimentar con cambios destructivos.
2. Ejecutar las consultas de comprobación de datos de este documento. Revisar las inconsistencias y comprobar la versión de MySQL (los `CHECK` deben estar efectivamente soportados y aplicados).
3. Resolver los cambios de comportamiento en personas, préstamos, reservas y sanciones. Mantener las transacciones y bloqueos ya acordados.
4. Adaptar la persistencia y los consumidores de los atributos que se modificarán, incluyendo el SQL de reportes y los datos ficticios. Aplazar BD-07 y BD-08 hasta que se decida conservar o eliminar su información.
5. Incorporar las restricciones nuevas y sincronizar las definiciones de las tablas. En una base existente, preparar los cambios DDL específicos después de limpiar los datos y comprobar dependencias; recordar que el esquema de instalación no funciona como migración.
6. Cargar desde cero la base de demostración y ejecutar las pruebas unitarias y de integración, incluidas las operaciones concurrentes. Evaluar los índices con las consultas reales.
7. Actualizar el UML solo cuando el dominio y el código definitivos estén probados. No representar las columnas técnicas generadas como nuevas entidades del modelo de negocio.

## 13. Pruebas de aceptación

| N.º | Caso | Resultado esperado |
|---:|---|---|
| 1 | Registrar estudiante, docente y administrativo | Cada persona tiene exactamente una especialización. |
| 2 | Cambiar el tipo de persona | Se conserva una especialización, se guardan los datos correctos y el historial. |
| 3 | Fallo durante el cambio de especialización | Se revierte la operación completa. |
| 4 | Corregir DNI de un integrante de reserva | El JSON contiene el nuevo DNI y el cupo sigue siendo correcto. |
| 5 | Error al actualizar una reserva durante edición del DNI | No quedan cambios parciales. |
| 6 | Registrar o entregar reserva simultáneamente con corrección de DNI | No queda una referencia antigua sin actualizar. |
| 7 | Registrar bien sin identificador generado | El repositorio asigna un identificador válido y único. |
| 8 | Cargar los bienes de demostración con NOT NULL | Todos se insertan con identificador desde el inicio. |
| 9 | Colisión de identificador del sistema | Reintento controlado; no se duplica el identificador. |
| 10 | Dos bienes de igual marca, modelo y serie | Se rechaza el duplicado según la regla vigente, también con concurrencia. |
| 11 | Misma serie en un modelo distinto | Se aplica la regla por marca y modelo, no unicidad global. |
| 12 | Dos entregas simultáneas del mismo bien | Solo una puede completarse. |
| 13 | Devolver un bien y prestarlo nuevamente | Se conserva el préstamo histórico y se permite uno nuevo. |
| 14 | Bien perdido sin regularización | Su detalle pendiente sigue impidiendo otro préstamo del mismo bien. |
| 15 | Reposición de un bien perdido | Se cierra el detalle según las reglas, sin habilitar indebidamente el original. |
| 16 | Rectificar una devolución con otro préstamo pendiente del bien | Se rechaza la reapertura incompatible sin modificar el historial. |
| 17 | Registrar reserva sin asignar ejemplar | `id_bien=NULL` sigue siendo válido. |
| 18 | Asignar un bien perteneciente a otro recurso | La base rechaza la relación. |
| 19 | Preparar y entregar una reserva de varios bienes | Una sola operación atómica genera el préstamo correspondiente. |
| 20 | Asociar un préstamo a otra reserva | La restricción única rechaza el duplicado. |
| 21 | Consultar una solicitud de ampliación | El préstamo se obtiene del detalle y los enlaces siguen funcionando. |
| 22 | Crear dos solicitudes pendientes para el mismo detalle | Se rechaza la segunda. |
| 23 | Instalar el esquema sin datos de prueba | Se informa qué configuración inicial falta. |
| 24 | Cambiar una política vigente | Se crea otra versión y los préstamos anteriores conservan su política. |
| 25 | Fallo al crear una nueva versión de política | Se revierte la desactivación de la anterior. |
| 26 | Modificar plazos generales de sanciones | Las sanciones anteriores conservan sus valores históricos. |
| 27 | Levantar sanción grave regularizada antes del plazo por administrador | Se guarda LEVANTADA con fecha, responsable y justificación. |
| 28 | Intentar levantar grave antes del plazo por encargado | El servicio rechaza la operación. |
| 29 | Cumplir automáticamente una sanción leve o grave | Solo se cierra tras regularización y fin del periodo. |
| 30 | Intentar cumplimiento automático de muy grave | No corresponde; sigue activa salvo cierre autorizado. |
| 31 | Anular por error una sanción sin regularización | Se conserva el historial y se registra la anulación válida. |
| 32 | Recuperar el bien original después de reposición | Se aplica el recorrido acordado y no se pierde la información del bien repuesto. |
| 33 | Nueva falta por retraso tras antecedente de otra causa | Se evalúa el nuevo hecho sin duplicar una sanción por el mismo retraso. |
| 34 | Consultar historial migrado | Continúa disponible `INCIDENCIA_HISTORICA`. |
| 35 | Crear base de prueba desde cero | Las 20 tablas y los datos se cargan sin errores. |
| 36 | Comparar estructura de instalación y demostración | Las definiciones son equivalentes. |
| 37 | Ejecutar consultas de referencia y reportes | No exponen el hash de contraseña. |
| 38 | Aplicar BD-07 o BD-08, si se aprueban | Consultas, comprobantes, reportes y datos históricos siguen siendo coherentes. |

## 14. Resultado esperado y estado de verificación

El diseño mantiene las 20 tablas actuales, los cuatro contextos y el historial compartido. Las modificaciones corrigen integridad referencial, exclusividad de préstamos y reservas, configuración e inconsistencias de persistencia. No introducen nuevas entidades, repositorios, tablas ni triggers. Las propuestas de eliminar campos históricos del préstamo permanecen pendientes de decisión.

Se revisaron estáticamente los tres archivos SQL del ZIP y los consumidores relevantes. Las comprobaciones de datos y sentencias DDL incluidas son propuestas: no se han ejecutado contra MySQL. No se ha modificado el código Python, el esquema SQL original ni los diagramas UML. Antes de aplicar los cambios deben comprobarse los datos de la instalación, las restricciones de MySQL y las pruebas de integración y concurrencia.
