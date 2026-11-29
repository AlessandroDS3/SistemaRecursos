# SistemaRecursos — Ajustes de sanciones, regularización y levantamiento

## 1. Objetivo y alcance

Simplificar el proceso que siguen el encargado de préstamos y el administrador al gestionar una sanción. La interfaz debe mostrar las acciones que correspondan al estado real del caso. El cambio principal de negocio es permitir que el administrador levante una sanción GRAVE antes de que termine su plazo, siempre que el bien esté regularizado y exista una justificación.

**Referencia:** `rediseno-y-cierre-pendientes-fd3f50f.zip`, revisión del flujo de sanciones y acuerdo posterior sobre el levantamiento de sanciones graves. Las rutas de archivos se indican respecto de la carpeta `SistemaRecursos/` del proyecto. Si el código ya fue refactorizado, buscar los métodos por nombre y aplicar únicamente los cambios pendientes.

Este documento es una instrucción de implementación, no una afirmación de que los cambios ya estén aplicados. Conservar los cuatro contextos y las cuatro capas existentes. No introducir otra entidad `Incidencia`, tablas, enumeraciones, interfaces ni servicios para resolver estos ajustes. No modificar los MDJ ni reorganizar los diagramas en esta tarea.

## 2. Reglas de negocio que se conservan

### Aplicación de sanciones

| Causa | Momento de aplicación | Gravedad habitual |
|---|---|---|
| RETRASO | Al vencer el plazo o al recibir una devolución tardía. | LEVE, automática. |
| DANIO | Al comprobar un daño adicional atribuible al usuario, durante la recepción o en una evaluación posterior. | GRAVE, salvo reevaluación autorizada o conservación de una gravedad superior. |
| PERDIDA | Cuando se confirma la pérdida de un bien pendiente. | GRAVE; el administrador puede determinar MUY_GRAVE. |
| SALIDA_NO_AUTORIZADA | Evaluación de un incumplimiento de la política de salida. | GRAVE; MUY_GRAVE solo por el administrador. |
| CUSTODIA | Evaluación de un incumplimiento de custodia cuando la política aplicada no permite la salida. | GRAVE; MUY_GRAVE solo por el administrador. |

- Una sanción corresponde a un `DetallePrestamo`, no a todos los bienes de la cabecera. Un préstamo de tres bienes puede generar sanciones independientes para los detalles afectados.
- Mantener como máximo una sanción ACTIVA por detalle. El esquema ya contiene `uq_sancion_activa_detalle`; no sustituirla ni crear una restricción que impida conservar sanciones cerradas.
- Para un mismo detalle con sanción activa, una falta posterior puede dar lugar a su reevaluación según las reglas vigentes. No duplicar sanciones ni reiniciar el plazo solo por repetir el mismo hecho. No reducir gravedad mediante la reevaluación. El aumento de gravedad conserva las reglas de cálculo del nuevo periodo; si la causa cambia, revisar la regularización de acuerdo con el dominio actual.
- Si el préstamo es grupal, la sanción restringe al titular y a todos sus integrantes históricos. No crear una sanción por cada integrante.
- Basta una sanción activa para impedir nuevos préstamos y reservas y aplicar las restricciones de ampliación existentes. Las devoluciones y regularizaciones pendientes deben seguir siendo posibles.
- El desgaste normal, envejecimiento, fallas ajenas al usuario y daños preexistentes no generan sanción por daño. Una devolución dañada puede tener evaluación `ATRIBUIBLE`, `NO_ATRIBUIBLE` o `SIN_DETERMINAR`. No confundir el estado físico del bien con la responsabilidad del prestatario. Si el daño no es atribuible, registrar el estado y las observaciones correspondientes; conservar una sanción por retraso si procede.
- Conservar `ConfiguracionSanciones`: por defecto 14 días para LEVE, 180 días para GRAVE, MUY_GRAVE sin vencimiento automático y 7 días adicionales para la revisión de posible pérdida. Los plazos configurables y su copia histórica no se alteran por levantar una sanción.
- La alerta de posible pérdida no declara automáticamente la pérdida del bien.

### Regularización, cumplimiento, levantamiento y anulación

| Operación | Significado | Resultado |
|---|---|---|
| Regularizar | Aceptar la devolución, reparación, recuperación, reposición o verificación que corresponda. | Registra la solución del pendiente. No implica necesariamente finalizar la sanción. |
| Cumplir | Finalizar automáticamente una sanción LEVE o GRAVE cuando venció su periodo y está regularizada. | CUMPLIDA. |
| Levantar | Finalizar una sanción válida por decisión de un operador autorizado, con justificación y regularización previa. | LEVANTADA. |
| Anular | Invalidar una sanción aplicada incorrectamente, con motivo registrado por el administrador. | ANULADA. |

No borrar la sanción ni sus eventos al cerrarla. El bloqueo derivado de esa sanción termina cuando deja de estar ACTIVA; otras sanciones activas y las demás restricciones del sistema pueden seguir impidiendo nuevas solicitudes. Anular no equivale a devolver un equipo, repararlo ni cerrar un detalle pendiente.

## 3. Nueva regla acordada: levantamiento de sanciones

### Permisos

| Operación | Encargado de préstamos | Administrador |
|---|:---:|:---:|
| Aplicar/evaluar una falta GRAVE | Sí | Sí |
| Aplicar o reevaluar una sanción MUY_GRAVE | No | Sí |
| Aceptar una regularización válida | Sí | Sí |
| Levantar una sanción LEVE regularizada | Sí | Sí |
| Levantar una sanción GRAVE regularizada, incluso antes del plazo | No | Sí |
| Levantar una sanción MUY_GRAVE regularizada | No | Sí |
| Anular una sanción aplicada por error | No | Sí |
| Cambiar los plazos generales | No | Sí |

Los permisos anteriores requieren cuenta autorizada y las comprobaciones de participación del préstamo. Conservar la excepción existente de recepción propia autorizada por otro administrador para la recepción o reposición física; **no** extender esa excepción a evaluar, levantar o anular sanciones propias. La regularización física por el encargado también puede proceder en una sanción MUY_GRAVE según el flujo vigente; finalizarla sigue siendo una decisión del administrador.

### Condiciones del levantamiento

Para cualquier gravedad:

1. La sanción debe existir y seguir ACTIVA.
2. Debe estar regularizada (`fecha_regularizacion` registrada mediante una operación válida), no basta con afirmar que el bien se encuentra disponible.
3. La justificación debe ser obligatoria, no vacía ni compuesta solo por espacios; máximo 255 caracteres, según la validación existente.
4. El operador debe contar con `PRESTAMOS_GESTIONAR` y no ser titular ni integrante del préstamo.
5. Si la gravedad es GRAVE o MUY_GRAVE, el operador debe tener rol ADMINISTRADOR. Para LEVE se conserva el permiso del encargado.
6. Guardar estado LEVANTADA, fecha de cierre, DNI del operador y justificación; conservar el plazo original y la regularización histórica.

**Se retira la prohibición de levantar una sanción GRAVE antes de su fecha de fin.** El plazo determina el cumplimiento automático, no limita la decisión del administrador. No permitir levantar una sanción sin regularización ni utilizar la anulación como atajo. Las sanciones MUY_GRAVE no se cumplen automáticamente.

Ejemplo: sanción GRAVE de 180 días por daño de un proyector. La reparación se acepta el día 15. El encargado puede aceptar esa reparación, pero no levantar la sanción. El administrador puede levantarla ese mismo día con una justificación válida, sin esperar los 165 días restantes. Si nadie la levanta, seguirá ACTIVA hasta su cumplimiento automático.

```mermaid
flowchart TD
    A[Consultar sancion activa] --> B{Regularizada?}
    B -- No --> C[Regularizar segun causa]
    B -- Si --> D{Leve?}
    D -- Si --> E[Encargado o administrador autorizado]
    D -- No --> F{Administrador?}
    F -- No --> G[Esperar cumplimiento o decision del administrador]
    F -- Si --> E
    E --> H[Justificar levantamiento]
    H --> I[Validar permiso y no participacion]
    I --> J[Guardar LEVANTADA e historial]
    C --> A
```

## 4. Cambios concretos en Python

### 4.1. Dominio: `dominio/gestion_control/sancion.py`

**Método:** `Sancion.cerrar(estado, justificacion, responsable, ahora)` (líneas 202–217 del ZIP).

Eliminar exclusivamente esta restricción del bloque de levantamiento:

```python
if self.gravedad == GravedadSancion.GRAVE and not self.puede_cumplirse(ahora):
    raise Conflicto('La sanción grave debe cumplir su duración.')
```

El método debe conservar el resto de las validaciones y la devolución de la instancia mediante `replace`. Propuesta de implementación del método completo, con la firma existente:

```python
def cerrar(self, estado, justificacion, responsable, ahora) -> Sancion:
    if estado not in (EstadoSancion.CUMPLIDA,
                      EstadoSancion.LEVANTADA,
                      EstadoSancion.ANULADA):
        raise ValueError('Estado de cierre inválido.')
    if estado == EstadoSancion.CUMPLIDA and not self.puede_cumplirse(ahora):
        raise Conflicto('La sanción todavía no puede cumplirse.')
    if estado == EstadoSancion.LEVANTADA:
        if self.estado != EstadoSancion.ACTIVA:
            raise Conflicto('La sanción ya no está activa.')
        if not self.esta_regularizada():
            raise Conflicto('Primero debe regularizarse el bien.')
    if estado == EstadoSancion.ANULADA and self.estado == EstadoSancion.ANULADA:
        raise Conflicto('La sanción ya fue anulada.')
    return replace(self, estado=EstadoSancion(estado), fecha_cierre=ahora,
                   dni_cierre=responsable, justificacion_cierre=justificacion)
```

No trasladar la consulta de la cuenta, el rol o el acceso a MySQL a `Sancion`. Este método valida la transición de estado; el servicio autoriza al operador. Mantener `esta_regularizada()`, `puede_cumplirse(ahora)` y `regularizar(...)` sin cambiar su finalidad. En particular, `puede_cumplirse()` sigue exigiendo fecha fin vencida, regularización y gravedad distinta de MUY_GRAVE.

### 4.2. Aplicación: `servicios/control/servicio_sancion.py`

**Método:** `ServicioAplicacionSancion.levantar_sancion(identificador, justificacion, actor)` (líneas 106–117).

Actualmente la comprobación administrativa solo se hace para MUY_GRAVE. Ampliarla a GRAVE y MUY_GRAVE **en la misma entrega que el cambio de dominio**, para no abrir accidentalmente el levantamiento grave al encargado.

```python
if actual.gravedad in (GravedadSancion.GRAVE, GravedadSancion.MUY_GRAVE):
    exigir_administrador(cuenta)
```

El recorrido debe conservar:

- `with self.repositorio.transaccion() as op`.
- Recuperación de la cuenta mediante `consultar_cuenta_con_rol()` y verificación del permiso existente.
- `_bloquear_sancion_y_prestamo(...)` y comprobación de que el operador no participa en el préstamo. Conservar el orden de bloqueos.
- Hora obtenida de MySQL con `consultar_fecha_actual()`.
- `Sancion.desde_diccionario(...)`, validación de justificación con `validar_texto(...)` y llamada a `registrar_cierre_sancion(...)`.

Si ya se aplicó la guía de nomenclatura, usar `validar_administrador`, `validar_permiso` o el nombre vigente del método; no mantener dos funciones para la misma autorización. No confiar en un rol, gravedad o estado enviado desde el formulario.

### 4.3. Operaciones y persistencia

`servicios/control/operaciones_sancion.py`:

- `registrar_cierre_sancion(...)` (68–70) ya llama a `sancion.cerrar(...)`, guarda la nueva instancia y registra el historial. Conservar este recorrido para levantamiento, cumplimiento y anulación.
- `marcar_sancion_cumplida_si_corresponde(...)` y `registrar_regularizacion_sancion(...)` deben seguir cerrando automáticamente cuando se cumplan las condiciones. La regularización posterior a la fecha fin puede generar CUMPLIDA en esa misma transacción.

`repositorio/control/repositorio_sancion_sql.py`:

- `guardar_sancion(...)` (112) y `guardar_cambios_sancion(...)` persisten los cambios. Conservar `estado`, `fecha_cierre`, `dni_cierre` y `justificacion_cierre`.
- No modificar `fecha_fin` para simular un cumplimiento ni crear una nueva sanción. El levantamiento no elimina la fila.
- Mantener `consultar_sanciones_activas_para_revision()` y la consulta de sanciones activas que restringen a los afectados. No contar LEVANTADA, CUMPLIDA ni ANULADA como activas.
- Si el procesador y un administrador actúan sobre la misma sanción, los bloqueos y la revalidación del estado deben impedir dos cierres incompatibles o dos registros de cierre equivalentes.

No es necesaria una migración SQL para modificar la autorización de levantamiento.

## 5. Simplificación de la interfaz

### 5.1. Ficha de sanción

Archivo: `presentacion/vistas/control/vista_sancion.html`.

Mantener un resumen con identificador, gravedad, estado, causa y motivo, bien afectado, prestatario e integrantes, fecha de aplicación, fecha de fin o indicación de plazo indefinido y estado de regularización. Cambiar el encabezado «Incidencia» por «Datos de la sanción». Mostrar el historial como sección desplegable, sin perder información.

La acción principal depende del caso:

| Situación | Encargado | Administrador |
|---|---|---|
| ACTIVA sin regularizar | Acción de regularización que corresponda; en retraso, enlace a devolución. | Igual. |
| LEVE regularizada | Levantar sanción con justificación. | Igual. |
| GRAVE regularizada antes de fecha fin | Información: debe esperar el cumplimiento o una decisión del administrador. | Levantar sanción con justificación, aunque falte tiempo. |
| MUY_GRAVE regularizada | Información: pendiente de decisión del administrador. | Levantar sanción con justificación. |
| LEVE o GRAVE regularizada con plazo vencido | Informar que corresponde cierre automático; recargar el estado vigente. | Igual. Si todavía está ACTIVA, se mantiene la autorización de levantamiento, aunque no sea necesario realizarlo. |
| CUMPLIDA, LEVANTADA o ANULADA | Ver cierre e historial. | Ver cierre e historial; conservar anulación por error donde la regla actual lo admita. |
| Operador participante en el préstamo | Sin acciones de evaluación, levantamiento ni anulación. | Igual; únicamente recepción física propia autorizada cuando corresponda. |

El botón «Levantar sanción» se habilita solo para ACTIVA, regularizada y operador autorizado no participante, sin exigir fecha vencida al administrador. El bloque de levantamiento de las líneas 80–98 todavía muestra un formulario de GRAVE al encargado y un mensaje que exige esperar el plazo; sustituir ambas condiciones. Para calcular la acción visible, utilizar los datos que ya recibe la ficha. No duplicar las validaciones de negocio en JavaScript; las comprobaciones del servidor son obligatorias.

El formulario de levantamiento necesita solo el identificador (en la ruta), la justificación y CSRF. No pedir fecha, gravedad, causa, estado nuevo, datos de reparación ni una autorización de recepción. Conservar la justificación ingresada cuando haya un error recuperable.

Mostrar «Reevaluar sanción» como opción secundaria desplegable para las sanciones activas y los roles habilitados. Mostrar «Anular sanción por error» como acción administrativa secundaria, diferenciada de levantar. Conservar su motivo obligatorio y la posibilidad de anular una sanción previamente cerrada por error conforme a la regla vigente. No permitir anular dos veces.

### 5.2. Formularios de regularización según causa

| Causa | Opción disponible | Campos requeridos |
|---|---|---|
| RETRASO | Registrar devolución desde la ficha del préstamo. | Los datos del formulario de devolución; sin formulario adicional de regularización. |
| DANIO | Aceptar reparación. | Observación; verificar recepción física y estado permitido del bien. |
| DANIO | Aceptar reposición equivalente. | Nuevo código de inventario, serie según reglas actuales (opcional si no existe), ubicación según el modelo de bien, observación y confirmación de equivalencia/buen estado. |
| PERDIDA | Recuperar original en buen estado. | Código de inventario recibido y observación. |
| PERDIDA | Aceptar reposición equivalente. | Datos del nuevo bien, observación y confirmación de equivalencia/buen estado. |
| CUSTODIA o SALIDA_NO_AUTORIZADA | Confirmar verificación. | Observación; verificar devolución en buen estado. |

Reutilizar el formulario existente de `regularizar_sancion`. Mostrar los campos específicos cuando se seleccione el tipo; ocultar y deshabilitar los campos ajenos a la opción, y exigir los correspondientes. Conservar la autorización de recepción propia donde el servicio ya la exige. La validación de la equivalencia, los identificadores, el estado físico y la pertenencia al préstamo debe seguir en el servidor. No modificar la causa de la sanción durante la regularización.

Si se recupera el original con daño, registrar la devolución dañada mediante el flujo existente y evaluar la responsabilidad; no usar la opción «recuperación en buen estado». Si el original ya fue repuesto, conservar el proceso separado de recuperación administrativa y envío a MANTENIMIENTO con el dato `entregado_a`. No convertir ese bien automáticamente en DISPONIBLE ni eliminar la reposición.

Actualizar el mensaje «La regularización no reduce el periodo de sanción» a una explicación precisa: «La regularización no finaliza por sí sola la sanción antes del plazo. Si corresponde, un operador autorizado puede levantarla». Si el plazo ya venció, el cierre puede ser automático.

### 5.3. Navegación y recuperación de formularios

`presentacion/controladores/control/controlador_sancion.py` y `presentacion/vistas/control/vista_sancion.html`:

- El formulario de la ficha de sanción actualmente envía `origen=prestamo` (línea 91), por lo que un levantamiento exitoso puede llevar al usuario al préstamo aunque estuviera gestionando sanciones. Indicar el origen real. Desde sanciones, recargar la ficha de la sanción y mostrar el resultado; desde el préstamo, regresar a su ficha.
- El recuperador de `levantar_sancion()` debe devolver la pantalla de origen con el estado vigente y la justificación ingresada en errores de validación o conflicto. No dibujar una pantalla de listado genérica si el formulario estaba en la ficha. No recuperar una pantalla para eludir una denegación de permisos.
- Reutilizar `recuperar_formulario_tras_error()` y la preparación de la ficha del préstamo que ya existe. En `aplicar_sancion_a_bien_prestado()` falta ese mecanismo: conservar los campos de la evaluación y abrir el panel y el detalle correspondientes.
- Las direcciones de regreso deben provenir de rutas conocidas del servidor, no de una URL externa o de `request.path` de un POST. Conservar filtros o pestañas si corresponde, sin crear redirecciones inseguras ni rutas GET que muten datos.
- En `vista_sancion.html`, importar `campo_de_formulario` junto a `campo_oculto_csrf` y `tabla_de_historial`; el formulario de recuperación del original lo utiliza actualmente sin importarlo.

## 6. Eliminar acciones repetidas, no funcionalidades

En `presentacion/vistas/prestamos/vista_prestamo.html` aparecen «Reportar pérdida» y «Evaluar falta», y esta segunda opción utiliza `formulario_de_evaluacion_de_sancion()` de `control/parciales/formularios_sancion.html`, que incluye PERDIDA.

- Conservar «Reportar pérdida» como único recorrido visible para confirmar inicialmente la pérdida de un bien prestado. Mantener `registrar_perdida_bien_material()` en controlador, servicio, contrato y repositorio: el nombre identifica `BienMaterial` y facilita seguir el código.
- En «Evaluar falta» desde la ficha, no volver a ofrecer la pérdida inicial. Mostrar únicamente las causas aplicables al detalle: daño comprobable, custodia y salida no autorizada según corresponda. Para cambiar la causa o elevar la gravedad de una sanción existente, usar su ficha de reevaluación y las reglas vigentes (incluida la confirmación de pérdida cuando proceda).
- El macro de evaluación se reutiliza en dos pantallas. Adaptar las opciones permitidas a cada recorrido, sin duplicar el formulario completo. No retirar a ciegas la causa PERDIDA de la reevaluación ni romper los consumidores de la ruta actual.
- El daño se evalúa normalmente durante la devolución. Ofrecer evaluación posterior para `SIN_DETERMINAR` o cuando existe evidencia de un daño adicional; no exigir una segunda evaluación de un daño ya sancionado. Si una devolución quedó `NO_ATRIBUIBLE`, conservar la prohibición de sancionarlo sin una rectificación o evaluación posterior debidamente autorizada y documentada; no permitir que un participante decida su propia responsabilidad.
- `ServicioAplicacionPrestamo.registrar_perdida_bien_material()` y `ServicioAplicacionSancion._evaluar_falta_del_bien_prestado()` ya comparten `aplicar_o_reevaluar_sancion()`. Conservar ese núcleo y la transacción que coordina estado del bien, sanción e historial. No crear una tercera ruta que haga lo mismo. No eliminar el código de reevaluación por ocultar una opción de la pantalla.

## 7. Pendientes de integridad relacionados con las sanciones

Estos problemas ya fueron identificados durante la revisión del ZIP. Resolverlos como correcciones de comportamiento, no como cambios de nomenclatura ni nuevas entidades.

### 7.1. Retraso posterior a una sanción histórica

`registrar_sancion_por_retraso()` (`servicios/control/operaciones_sancion.py`, 35–42) actualmente abandona la operación si existe cualquier sanción por el detalle. `consultar_detalles_de_prestamo_vencidos()` (`repositorio/control/repositorio_sancion_sql.py`, 121) también descarta detalles con cualquier antecedente.

Corregir ambos puntos con una regla coherente: no generar otra sanción si existe una activa incompatible o si el mismo retraso ya se sancionó. No impedir una sanción por un retraso posterior solo porque hubo una sanción de otra causa, por ejemplo CUSTODIA anulada antes del vencimiento. Considerar el historial de aplicación y reevaluación para no duplicar un retraso cuya sanción pasó de RETRASO a DANIO. El historial actual registra `APLICACION_SANCION` y `REEVALUACION_SANCION` con las causas. No reactivar una sanción anulada ni inventar un nuevo retraso por el mismo hecho. Revalidar con el detalle bloqueado y mantener la restricción única de sanción ACTIVA.

No reemplazar la condición actual solo por `estado='ACTIVA'`: eso permitiría recrear indefinidamente una sanción por el mismo retraso ya cerrado o anulado. Verificar también datos históricos donde falten los eventos antes de cambiar la consulta. Mantener los casos de sanción posterior por una falta diferente ya admitidos por el dominio.

### 7.2. Recepción propia y evaluación de daño

`servicios/prestamos/servicio_prestamo.py`, `registrar_devolucion()` (178 y siguientes): una autorización de recepción propia no debe autorizar al participante a decidir si el daño de su propio préstamo es atribuible ni registrar su propia sanción. Si se recibe un bien dañado bajo esa autorización, registrar la recepción y el daño con evaluación `SIN_DETERMINAR`, y dejar la evaluación a otro operador autorizado no participante. Conservar el estado físico correcto, el uso de la autorización y el historial. No impedir la devolución ni borrar una sanción por retraso ya generada. Revalidar también en los formularios y rutas POST, no solo ocultar opciones.

### 7.3. Recuperación de un original que ya fue repuesto

Conservar `registrar_recuperacion_del_bien_original()` como recorrido administrativo específico. Revisar el cambio manual de estado de bienes para que no permita saltarse el registro del original recuperado, su fecha, el destino de mantenimiento y la conservación del reemplazo. No bloquear indiscriminadamente todos los cambios legítimos de inventario.

## 8. Seguimiento del código para la exposición

### Levantar una sanción

```mermaid
flowchart TD
    A[control/vista_sancion.html] --> B[ControladorSancion.levantar_sancion]
    B --> C[ServicioAplicacionSancion.levantar_sancion]
    C --> D[registrar_cierre_sancion]
    D --> E[Sancion.cerrar]
    D --> F[RepositorioSancionSQL.guardar_sancion]
    F --> G[guardar_cambios_sancion e historial]
```

| Capa | Archivo | Buscar en el código |
|---|---|---|
| Presentación | `presentacion/vistas/control/vista_sancion.html` | `sanciones.levantar_sancion` |
| Controlador | `presentacion/controladores/control/controlador_sancion.py` | `def levantar_sancion` |
| Aplicación | `servicios/control/servicio_sancion.py` | `def levantar_sancion` |
| Operación compartida | `servicios/control/operaciones_sancion.py` | `def registrar_cierre_sancion` |
| Dominio | `dominio/gestion_control/sancion.py` | `def cerrar` |
| Persistencia | `repositorio/control/repositorio_sancion_sql.py` | `def guardar_sancion`, `def guardar_cambios_sancion` |

Los métodos de controlador y servicio conservan el mismo nombre para el mismo caso de uso. El dominio utiliza `cerrar()` porque verifica una transición común; el repositorio utiliza `guardar_sancion()` porque persiste el resultado. No renombrarlos a `levantar_sancion()` en todas las capas ni duplicar operaciones solo para igualar los nombres.

### Otros recorridos

| Operación | Controlador y aplicación | Dominio, operación compartida o repositorio |
|---|---|---|
| Consultar sanción | `consultar_sancion` | `consultar_detalle_sancion`, `consultar_historial_estado` |
| Evaluar falta de un detalle | `aplicar_sancion_a_bien_prestado` | `_evaluar_falta_del_bien_prestado`, `aplicar_o_reevaluar_sancion`, `Sancion.crear` / `Sancion.evaluar` |
| Reevaluar una sanción existente | `evaluar_sancion` | `aplicar_o_reevaluar_sancion`, `Sancion.evaluar`, `guardar_sancion` |
| Reportar pérdida | `registrar_perdida_bien_material` en préstamos | `aplicar_o_reevaluar_sancion`, `registrar_perdida_bien_material` en SQL |
| Regularizar | `regularizar_sancion` | `validar_regularizacion_sancion`, `registrar_regularizacion_sancion`, `Sancion.regularizar`, `guardar_sancion` |
| Cumplimiento automático | `procesar_sanciones_por_vencimiento` en aplicación | `puede_cumplirse`, `marcar_sancion_cumplida_si_corresponde`, `registrar_cierre_sancion` |
| Anular | `anular_sancion` | `registrar_cierre_sancion`, `Sancion.cerrar`, `guardar_sancion` |
| Recuperar original repuesto | `registrar_recuperacion_del_bien_original` | Cambio de estado en repositorio de bienes, fecha de recuperación e historial de sanción |

Los nombres de la tabla son los verificados en el ZIP de referencia. Si se aplica la guía revisada de nomenclatura, los dos cambios de evaluación son `aplicar_sancion_a_bien_prestado` → `evaluar_falta_en_detalle_prestamo` y `evaluar_sancion` → `reevaluar_sancion` en controlador y servicio. Adaptar referencias y pruebas; mantener las rutas HTTP y actualizar `url_for` solo si se decide cambiar los nombres de endpoints. No realizar renombramientos innecesarios de `bien_material`, `registrar_recuperacion_del_bien_original` ni del proceso de levantamiento. Mantener `snake_case` para facilitar la búsqueda directa en Python.

## 9. Orden recomendado de implementación

1. Cambiar la condición de levantamiento en dominio y la autorización en servicio en la misma modificación; actualizar las pruebas asociadas.
2. Ajustar la ficha, las acciones visibles, los formularios de regularización y la navegación. Conservar CSRF y permisos en las rutas existentes.
3. Quitar las opciones repetidas de pérdida inicial y simplificar la evaluación posterior de daño.
4. Corregir los pendientes de retraso histórico, evaluación propia y recuperación del original repuesto. Mantener transacciones y auditoría.
5. Revisar los mensajes y el manual por rol (`docs/MANUAL_POR_ROL.md` en el proyecto raíz). Actualizar la documentación de reglas: el plazo grave ya no impide el levantamiento administrativo anticipado.
6. Ejecutar pruebas unitarias, pruebas de servicios/pantallas y pruebas con MySQL. Revisar los recorridos como encargado y como administrador.

Organizar los métodos por su recorrido, sin cambiar su comportamiento: inicialización; consultas; aplicación y reevaluación; regularización; levantamiento y anulación; procesamiento automático; auxiliares privados. Mantener la configuración agrupada junto a su consulta y guardado. Evitar una clase adicional de gestor de sanciones, una nueva capa de autorización o un método público por cada condición del formulario.

## 10. Pruebas y criterios de aceptación

### Pruebas existentes que deben revisarse

- `tests/unitarios/test_reglas_sancion.py`: `test_encargado_puede_perdonar_leve_regularizada_sin_limite_de_minutos` (69–77) comprueba hoy que `Sancion.cerrar(LEVANTADA, ...)` rechaza una GRAVE antes del plazo. Actualizar la prueba de dominio: una sanción GRAVE regularizada puede transitar a LEVANTADA, conservando plazo y regularización. El dominio no recibe el rol; comprobar la denegación al encargado en pruebas del servicio, no mediante DNI ficticio en la prueba de entidad.
- `tests/integracion/test_sanciones_mysql.py`: conservar `test_devolucion_puntual_danada_aplica_grave` (rechaza levantamiento sin regularización), `test_reparacion_no_acorta_sancion_grave` (regularizar no levanta automáticamente), `test_muy_grave_solo_admin_sin_cierre_automatico`, `test_encargado_integrante_no_puede_adjudicar_sancion_propia`, `test_historial_conserva_el_levantamiento_y_muestra_una_sola_anulacion` y las pruebas de permisos/CSRF.
- Añadir el caso que falta: después de aceptar una reparación y antes de `fecha_fin`, el encargado recibe denegación y el administrador puede levantar la sanción con justificación. Comprobar estado, fecha de cierre, DNI, historial y que no se alteró `fecha_fin`. Verificar el cambio desde la ficha de sanción y desde el préstamo si este ofrece dicha acción.

### Matriz mínima de casos a ejecutar

| Caso | Resultado esperado |
|---|---|
| Encargado levanta LEVE activa y regularizada antes de fecha fin. | LEVANTADA, historial con responsable. |
| Administrador levanta GRAVE activa y regularizada antes de fecha fin. | LEVANTADA, sin alterar el periodo original. |
| Encargado intenta levantar GRAVE por POST directo. | Acceso denegado; sanción e historial sin cambios. |
| Administrador intenta levantar GRAVE sin regularizar. | Conflicto; continúa ACTIVA. |
| Encargado intenta levantar MUY_GRAVE regularizada. | Acceso denegado. |
| Administrador levanta MUY_GRAVE regularizada. | LEVANTADA. |
| Justificación vacía, solo espacios o demasiado extensa. | Error de validación y conservación del formulario; sin escritura. |
| Titular o integrante intenta levantar su propia sanción, incluso siendo administrador. | Rechazo; sin modificación. |
| Se intenta levantar una sanción ya cerrada. | Conflicto; conservar historial. |
| Sanción LEVE o GRAVE llega al fin sin regularización. | Continúa ACTIVA. |
| Se acepta la regularización después de fecha fin. | CUMPLIDA automáticamente, si corresponde. |
| Procesador revisa una MUY_GRAVE regularizada. | Continúa ACTIVA hasta decisión administrativa. |
| Procesador y levantamiento concurren. | Un cierre válido, sin duplicaciones; revalidar el estado. |
| Administrador anula por error una sanción con un bien aún pendiente. | ANULADA; no cerrar préstamo ni liberar indebidamente inventario. |
| Préstamo grupal, dos bienes con sanciones activas; se levanta una. | La otra sigue restringiendo a todos los afectados. |
| Equipo devuelto con desgaste no atribuible. | Estado físico e historial actualizados; sin sanción por daño. |
| Recepción propia autorizada de bien dañado. | Daño SIN_DETERMINAR; otro operador evalúa. |
| Custodia anulada y retraso posterior del mismo detalle. | Se registra el retraso nuevo si corresponde; no duplicar el hecho. |
| Retraso reevaluado a daño; procesador vuelve a revisar. | No recrea el retraso anterior. |
| Regularización de reparación. | No pide código ni datos de reposición. |
| Regularización de pérdida por reposición. | Exige datos y confirmación del nuevo bien; conserva original e historial. |
| Recuperación del original ya repuesto. | MANTENIMIENTO mediante el recorrido administrativo; conserva reposición. |
| Ficha de sanción GRAVE regularizada, antes del plazo, vista por encargado. | No muestra botón de levantar; explica el estado. |
| Misma ficha vista por administrador no participante. | Muestra levantamiento con justificación. |
| Error al evaluar una falta o levantar. | Regresa al formulario de origen con datos recuperables y el detalle correcto. |
| Levantamiento correcto desde sanciones. | Permanece en la gestión de sanciones y muestra el nuevo estado. |

Verificar que todos los POST siguen protegidos por CSRF y permisos, que las transacciones revierten cambios parciales y que los reportes conservan la diferencia entre regularización, cumplimiento, levantamiento y anulación.

## 11. Resultado esperado y límites

El encargado debe poder recibir o regularizar un bien, evaluar una falta autorizada y levantar una sanción leve sin enfrentar opciones inaplicables. El administrador debe poder levantar cualquier gravedad regularizada con una justificación, sin esperar innecesariamente el plazo. El sistema sigue resolviendo automáticamente los cumplimientos y conserva la trazabilidad de cada detalle y de los afectados.

No modificar por esta tarea las entidades, estados persistidos, las relaciones del modelo conceptual ni la distribución de los dos UML. El cambio de levantamiento conserva la firma de los métodos; si el equipo aplica también los renombramientos acordados, sincronizar el extendido posteriormente sin crear vistas nuevas.

Este MD se preparó a partir de la revisión previa proporcionada y de la lectura del ZIP de referencia (dominio, servicios, operaciones, repositorio, controlador, vistas y pruebas). Las correcciones son propuestas para aplicar; no se modificaron Python, SQL ni UML ni se ejecutaron nuevas pruebas durante la preparación de este documento. Los nombres y líneas pueden variar si la rama local ya avanzó.
