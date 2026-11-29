# SistemaRecursos — Correcciones de controladores e interfaz de los cuatro contextos

## 1. Objetivo y alcance

Aplicar las correcciones acordadas en la revisión de personas y usuarios, recursos, préstamos y control. El propósito es que el encargado y el administrador encuentren rápidamente la acción que corresponde al estado del registro, que los formularios se recuperen correctamente cuando ocurre un error y que sea sencillo seguir cada caso de uso desde el controlador hasta el servicio y el repositorio.

**Código de referencia:** `rediseno-y-cierre-pendientes-fd3f50f.zip`. Las rutas de este documento son relativas a `SistemaRecursos/`. Buscar las declaraciones por nombre si la rama actual ya cambió respecto al ZIP.

Se incluyen los cuatro controladores de la última revisión pendientes de consolidar (`ControladorPrestamo`, `ControladorReserva`, `ControladorAmpliacionPrestamo` y `ControladorPoliticaPrestamo`), además de las correcciones anteriores de personas, cuentas y recursos. Para `ControladorSancion`, aplicar conjuntamente `ajustes_sanciones_y_levantamiento.md`; este documento solo resume sus puntos de integración.

No crear nuevos controladores, servicios, entidades, tablas ni capas para resolver problemas de presentación. Conservar las transacciones, permisos, bloqueos, CSRF, versiones y auditoría. Las comprobaciones del servicio siguen siendo obligatorias aunque la interfaz oculte una acción. No modificar los MDJ en esta tarea. Los cambios de nombres se rigen por `guia_nombres_orden_y_seguimiento_revisada.md`; no acortar `bien_material` ni otros nombres que identifican conceptos del dominio.

**Estado de las propuestas:** las secciones identificadas como *corrección* reparan los problemas detectados. Las reglas marcadas como *decisión propuesta* cambian el comportamiento actual y deben adoptarse como decisiones de negocio, no presentarse como reglas que ya existen. No aplicar automáticamente cambios de permisos ajenos a esos acuerdos.

## 2. Personas y usuarios

### PER-01. Desactivación y reactivación de personas (corrección de interfaz)

Archivos:
- `presentacion/controladores/personas_usuarios/controlador_persona.py`: `consultar_persona()`, `editar_persona()`, `desactivar_persona()`.
- `presentacion/vistas/personas_usuarios/vista_persona.html`.
- `servicios/personas_usuarios/servicio_persona.py`: `editar_persona()`, `desactivar_persona()`, `_validar_y_guardar_persona()`.

Mostrar «Desactivar persona» solo cuando la persona está ACTIVA y el operador cuenta con el permiso correspondiente. No mostrarlo si está INACTIVA. Para reactivar, utilizar el formulario de edición existente. Si se ofrece un enlace «Reactivar persona», dirigir al formulario con ese propósito; no introducir una ruta de escritura adicional. Conservar el flujo compartido de validación y guardado; la edición y la desactivación rápida no deben implementar reglas distintas.

Si falla la desactivación, volver a la ficha con un mensaje comprensible y con el estado real de la persona, sin enviar al usuario a una página de error genérica cuando se trate de una validación recuperable. Mantener las reglas de autorización, desactivación propia, protección del último administrador y cierre de sesiones que correspondan. El cambio de tipo institucional continúa en edición, reservado al administrador y con motivo e historial.

### PER-02. Formulario de edición de cuenta y restablecimiento de acceso (corrección prioritaria)

Archivos:
- `presentacion/controladores/personas_usuarios/controlador_cuenta.py`: `registrar_cuenta()`, `editar_cuenta()`, `restablecer_clave()`, `_mostrar_formulario_de_cuenta()`.
- `presentacion/vistas/personas_usuarios/vista_cuenta.html`.
- `presentacion/formularios.py` y `presentacion/vistas/parciales/formularios.html`.

Problema: cuando el restablecimiento falla, el controlador muestra nuevamente la pantalla de edición desde una URL POST de restablecimiento. El formulario principal carece de `action`; un nuevo envío puede ejecutar otra vez el restablecimiento en vez de editar la cuenta.

Especificar el destino del formulario principal:

```jinja
<form method="post" class="formulario panel estrecho"
      action="{{ url_for('cuentas.registrar_cuenta' if nueva else 'cuentas.editar_cuenta', documento=documento) }}">
  {{ campo_oculto_csrf() }}
  <input type="hidden" name="_formulario" value="{{ 'registrar-cuenta' if nueva else 'editar-cuenta' }}">
  {# Conservar los campos existentes #}
</form>
```

El formulario de restablecimiento conserva su `action` hacia `cuentas.restablecer_clave` y recibe `_formulario=restablecer-clave`. Pasar el identificador correspondiente a `campo_de_formulario()`, `selector_de_opciones()` y `valor_formulario()` para que las ayudas de recuperación no mezclen los valores de ambos formularios. Recuperar solamente el motivo y los campos pertinentes; no volver a mostrar contraseñas, códigos de activación ni datos sensibles. Conservar el mecanismo de versión; una edición con versión obsoleta debe exigir recargar y no sobrescribir cambios ajenos.

Conservar la activación, el código temporal, el cierre de sesiones al restablecer y la protección de las cuentas administradoras. No convertir el restablecimiento en un cambio directo de contraseña efectuado por el operador.

### PER-03. Mostrar la situación real de acceso (corrección)

`vista_persona.html` muestra `CON_ACCESO` si `estado_cuenta == 'ACTIVA'` y la persona está activa. La existencia de una cuenta activa no garantiza que ya se hayan establecido las credenciales.

Revisar las proyecciones del listado y ficha de `RepositorioPersonaSQL`, el servicio y el controlador. Incluir un indicador derivado de la situación de activación según los datos reales de credenciales, sin exponer hashes, códigos ni tokens a la plantilla. No añadir estados persistidos ni columnas solo para la etiqueta.

| Situación real | Etiqueta |
|---|---|
| Persona sin cuenta | Sin cuenta |
| Cuenta o persona inactiva | Sin acceso |
| Cuenta bloqueada | Bloqueada |
| Cuenta activa, persona activa y activación pendiente | Pendiente de activación |
| Cuenta activa, persona activa y credenciales establecidas | Con acceso |

Si existe una obligación de cambiar la contraseña, indicarla cuando resulte pertinente; no confundir un cambio obligatorio con la activación inicial. Las condiciones de inicio de sesión y permisos deben seguir siendo las reales del servicio de acceso.

### PER-04. Acceso y orden de los controladores

Conservar `ControladorAcceso`, `ControladorCuenta` y `ControladorPersona`. No fusionarlos ni eliminar la activación o las sesiones. Mostrar solo acciones compatibles con los permisos actuales: el encargado gestiona personas; el administrador gestiona cuentas y roles. Conservar las restricciones de cambios de tipo, credenciales y último administrador.

## 3. Recursos y bienes materiales

### REC-01. Registro conjunto de recurso y primer bien (corrección)

Archivos:
- `presentacion/controladores/recursos/controlador_recurso.py`: `registrar_recurso()`, `_mostrar_formulario_recurso()`, `_redirigir_recurso_guardado()`.
- `servicios/recursos/servicio_recurso.py`: `_validar_y_guardar_recurso()`.
- `dominio/gestion_recursos/bien_material.py`: `CAMPOS_DESCRIPTIVOS_BIEN`, `BienMaterial.desde_diccionario()`.
- `presentacion/vistas/recursos/vista_recurso.html` y `vista_administracion_recursos.html`.

Problema: en el alta, el servicio solo construye el primer bien si recibe `codigo_inventario`. Si se ingresan otros datos del bien, pero falta el código, se descartan sin advertencia y se guarda únicamente el recurso.

Regla:
1. Si todos los datos opcionales del primer bien están vacíos, registrar solo el recurso.
2. Si se ingresa código, número de serie, fecha de adquisición, ubicación o descripción del primer bien, validar el código de inventario como obligatorio y los demás campos conforme a las reglas actuales.
3. Cuando el recurso y su primer bien se registren juntos, guardarlos en la misma transacción. Ante cualquier error, no guardar ninguno de los dos.

Ejemplo orientativo para la rama de alta, dentro de la transacción existente:

```python
if identificador is None:
    descriptivos = {
        campo: datos[campo]
        for campo in CAMPOS_DESCRIPTIVOS_BIEN
        if campo in datos
    }
    if any(str(valor).strip() for valor in descriptivos.values() if valor is not None):
        validar_texto(descriptivos.get('codigo_inventario'),
                      'Código de inventario', 40, True)
        bien = BienMaterial.desde_diccionario(
            descriptivos, id_recurso=id_recurso_guardado
        )
        operacion.guardar_bien_material(bien)
```

El ejemplo presupone que `id_recurso_guardado` ya se obtuvo en la misma transacción, por lo que una excepción revierte el alta del recurso. Comprobar que el formulario no envíe un valor predeterminado que parezca un dato de bien ingresado cuando el usuario no desea registrarlo. No crear un segundo commit.

Si el registro se inició desde el diálogo de administración, preservar ese contexto cuando falla y mantener los datos introducidos; no duplicar el flujo de alta.

### REC-02. Eliminaciones compatibles con las relaciones (corrección de interfaz)

Archivos: `controlador_recurso.py`, `controlador_bien_material.py`, `servicio_recurso.py`, `servicio_bien_material.py`, `vista_recurso.html`, `vista_administracion_recursos.html`, `vista_bien_material.html`.

Conservar las restricciones existentes. Mostrar «Eliminar» solo cuando la información de la ficha indica que la operación está permitida. Cuando no sea posible, mostrar brevemente la razón. Reutilizar las consultas de relaciones y las comprobaciones que ya existen; evitar una consulta por cada fila del listado si basta resolverlo en la ficha.

| Elemento | Comprobación que debe conservarse |
|---|---|
| Categoría | No tiene recursos ni políticas que impidan eliminarla. |
| Recurso | No tiene bienes materiales ni solicitudes/reservas asociadas. |
| Bien material | Cumple las condiciones actuales de estado y ausencia de relaciones/historial que impiden eliminarlo. |

El servicio vuelve a comprobar las relaciones bajo las condiciones de transacción y bloqueo correspondientes. La información visual puede quedar desactualizada por otra operación concurrente. Ante un conflicto, recuperar la ficha o listado de origen con el mensaje; no eliminar registros de historial para liberar relaciones.

Mantener `registrar_o_editar_categoria()` en el controlador: su bifurcación por identificador a `registrar_categoria()` o `editar_categoria()` en el servicio es pequeña y no justifica crear un controlador de categorías.

### REC-03. Aislar los formularios de estado y mantenimiento (corrección prioritaria)

Archivos:
- `presentacion/controladores/recursos/controlador_bien_material.py`: `cambiar_estado_bien_material()` y `consultar_bien_material()`.
- `presentacion/vistas/recursos/vista_bien_material.html`.
- `presentacion/formularios.py`, `presentacion/static/aplicacion.js`, parciales de formularios.

Los tres formularios utilizan el mismo caso de uso. No crear otro servicio ni entidad de mantenimiento. El formulario manual no contiene `_formulario`, mientras que los otros dos ya tienen identificador. La recuperación puede seleccionar más de un formulario y alterar sus campos ocultos.

Añadir identificadores únicos:

| Formulario | `_formulario` |
|---|---|
| Cambio manual | `cambiar-estado` |
| Envío a mantenimiento | `enviar-mantenimiento` |
| Recepción de mantenimiento | `recibir-mantenimiento` |

Pasar ese identificador a los macros y limitar la recuperación de valores al formulario exacto. Abrir el panel que contiene el error, incluidos sus paneles contenedores si están anidados. No sobrescribir el estado oculto ni otros campos que determinan la operación de otro formulario. Conservar CSRF y el control de versiones del bien.

### REC-04. Acciones del bien según su estado (corrección de interfaz)

| Estado | Acciones principales |
|---|---|
| DISPONIBLE | Registrar préstamo cuando corresponda, registrar daño o enviar a mantenimiento. |
| PRESTADO | Consultar el préstamo y registrar su devolución. No ofrecer liberación manual. |
| RESERVADO | Consultar la reserva. Liberación mediante su flujo de atención o cierre. |
| DANADO | Enviar a mantenimiento o consultar/regularizar la sanción vinculada cuando corresponda. |
| MANTENIMIENTO | Recibir de mantenimiento. |
| PERDIDO | Consultar la situación de pérdida y utilizar el flujo de recuperación o reposición correspondiente. |

La tabla describe opciones de presentación, no nuevas transiciones autorizadas. Cada acción depende de los permisos y de los préstamos, reservas y sanciones reales. No añadir botones de registro de préstamo que el rol actual no pueda ejecutar. No permitir una transición manual que evite la regularización de un detalle pendiente.

Simplificar los formularios de mantenimiento: envío con motivo y `entregado_a`; recepción con resultado y observación. Registrar fecha, operador y transición en historial mediante el método existente. No introducir `MantenimientoBien` como nueva entidad o tabla.

### REC-05. Recuperación del bien original después de reposición (corrección prioritaria)

Aplicar conjuntamente el acuerdo de sanciones: impedir que un bien PERDIDO que ya fue repuesto vuelva a DISPONIBLE mediante el cambio manual. Usar `registrar_recuperacion_del_bien_original()` en el controlador/servicio de sanciones y el proceso acordado PERDIDO → MANTENIMIENTO, con auditoría. No reabrir automáticamente el préstamo cerrado ni deshacer la reposición. Validar también en el servicio de bienes y no solo ocultar la opción. Si la pérdida todavía tiene una regularización pendiente, utilizar la recuperación de ese caso, no el flujo reservado al original ya repuesto.

## 4. Préstamos — ControladorPrestamo

Archivos base: `presentacion/controladores/prestamos/controlador_prestamo.py`, `presentacion/vistas/prestamos/vista_prestamo.html`, `presentacion/static/aplicacion.js`, `servicios/prestamos/servicio_prestamo.py`, `dominio/gestion_prestamos/prestamo.py`, `repositorio/prestamos/repositorio_prestamo_sql.py` y su contrato.

### PRE-01. Autorización propia solo cuando corresponda (corrección de interfaz)

En `registrar_prestamo()`, mostrar el campo de autorización propia únicamente cuando el operador forma parte del préstamo, como titular o integrante. Actualizarlo al modificar solicitante o participantes; si deja de corresponder, ocultarlo y no enviar el dato residual. Mantener el control del servicio, incluida la autorización de un solo uso y los controles de vigencia, identidad y consumo transaccional. No confiar en la visibilidad del campo para autorizar.

### PRE-02. Acciones agrupadas por DetallePrestamo (corrección de presentación)

Mantener una sola ficha de préstamo. Mostrar la información de los bienes y las acciones pertinentes cerca de cada detalle, en vez de obligar a localizar el mismo bien en varias listas independientes. Conservar el formulario de devolución múltiple.

| Situación | Acción principal | Acciones secundarias según permiso |
|---|---|---|
| Pendiente, plazo vigente | Registrar devolución | Ampliación elegible, pérdida, discrepancia. |
| Pendiente, plazo vencido | Registrar devolución | Pérdida y gestión de sanción si existe. |
| Devuelto | Consultar devolución | Rectificar si es administrador y se cumplen las restricciones. |
| Devuelto con daño | Consultar condición y evaluación | Evaluar responsabilidad cuando esté sin determinar o exista información nueva; consultar sanción. |
| Perdido | Gestionar sanción y regularización | Recuperación o reposición válida. |
| Regularizado por reposición | Consultar historial | Recuperar el bien original si procede. |

No convertir estas situaciones derivadas en un nuevo enum de detalle. Conservar las fechas, condición, estado de inventario y sanciones reales. Mantener los métodos `registrar_devolucion()`, `registrar_discrepancia_devolucion()`, `rectificar_devolucion()` y `registrar_perdida_bien_material()`; no combinar operaciones con efectos distintos en un único método genérico. La evaluación de una falta se integra con el MD de sanciones.

### PRE-03. Discrepancias y rectificación en el historial (corrección)

`registrar_discrepancia_devolucion()` registra una diferencia al recibir el bien, por ejemplo un ejemplar cuya serie no coincide. No equivale automáticamente a pérdida ni devolución. Asociar el evento al detalle afectado mediante `datos` del historial (`id_detalle` y tipo de evento, además de los datos pertinentes); conservar la cabecera y el responsable. Adaptar la consulta de historial para que un evento específico de un detalle no aparezca como propio de otros bienes del préstamo. Los eventos generales de cabecera siguen visibles cuando corresponda. Conservar los datos de la devolución rectificada como antecedentes históricos, distinguirlos de la devolución vigente y mostrar el motivo y operador de la corrección. No inventar vínculos retroactivos si el historial antiguo no identifica el detalle de forma fiable.

### PRE-04. Vencimientos automáticos (simplificación de interfaz)

El procesador ya ejecuta `sincronizar_vencimientos()` (nombre actual en el ZIP; usar el acordado si la rama ya fue renombrada). Retirar del flujo habitual el botón «Registrar vencimientos». Conservar `registrar_vencimientos_de_prestamos()` y su ruta POST como respaldo administrativo si se mantiene esa necesidad; no crear un segundo proceso de vencimiento. Si se restringe ese respaldo al administrador, validar el nuevo permiso en el servidor. No eliminar el procesador, modificar los plazos ni duplicar la creación automática de sanciones.

### PRE-05. Recuperación de fichas (corrección)

`consultar_prestamo()` del controlador de préstamo y `_mostrar_ficha_del_prestamo()` del de ampliaciones preparan información equivalente. Reutilizar una función de presentación pequeña si facilita que ambas construyan la misma ficha (datos, solicitudes, fecha actual y URL de regreso). No añadir una clase por esta preparación. Conservar el alcance `gestionar` derivado del permiso y la consulta del préstamo propio. Para un error recuperable, mantener el detalle y el formulario originales, con sus valores no sensibles, un mensaje y el estado real recargado.

## 5. Préstamos — ControladorReserva

Archivos: `presentacion/controladores/prestamos/controlador_reserva.py`, `presentacion/vistas/prestamos/vista_reserva.html`, `servicios/prestamos/servicio_reserva.py`, `dominio/gestion_prestamos/reserva.py`.

### RES-01. Acciones según el ciclo de la reserva

Conservar la distinción entre preparar, entregar, cancelar, rechazar y expirar. `preparar_reserva()` asigna los bienes, `entregar_reserva()` registra el préstamo cuando se retiran. No pedir nuevamente participantes, recursos ni datos que ya contiene la reserva; mantener la posibilidad de introducir los datos de entrega que realmente sean necesarios. Conservar `registrar_entrega_prestamo_en_transaccion()` para el préstamo generado desde reserva, con la misma transacción y sin un segundo registro manual.

```mermaid
flowchart TD
    A[EN_ESPERA] -->|Preparar todos los bienes| B[LISTA_PARA_RETIRO]
    B -->|Entregar y registrar préstamo| C[ATENDIDA]
    A -->|Cancelar o rechazar según permiso y regla vigente| D[Cierre sin entrega]
    B -->|Cancelar, rechazar o expirar según reglas vigentes| D
    A -->|Expirar automáticamente al vencer| E[EXPIRADA]
    B -->|Expirar automáticamente al vencer| E
```

La figura resume el recorrido, no autoriza transiciones adicionales: cada salida se rige por las reglas existentes. Mantener la atomicidad de la preparación y entrega de todos los detalles de la reserva.

### RES-02. Cancelación, rechazo y expiración

Cancelar significa que ya no se requiere la reserva; rechazar significa que el encargado no puede atenderla; expirar significa que venció el plazo de espera o retiro. Conservar las dos primeras acciones cuando el rol y el estado lo permitan. Priorizar el procesamiento automático de la expiración; no exigir un motivo humano cuando el sistema conoce que el plazo venció. Mantener la ruta manual de respaldo si sigue siendo necesaria, con su autorización, validación temporal y auditoría. No alterar `EXPIRADA` ni renombrar `expirar_reserva()` solo por acortar o uniformar palabras.

### RES-03. Reutilizar el controlador existente

Conservar `_ejecutar_accion_reserva_y_redirigir()` y sus llamadas desde preparar, entregar, cancelar, rechazar y expirar. La función compartida evita duplicar mensajes, recuperación y navegación. Verificar que cada error conserva la ficha de la reserva y el panel correspondiente; usar identificadores de formulario donde existan varias operaciones sobre una misma pantalla. No crear otro controlador para atención de reservas.

## 6. Préstamos — ControladorAmpliacionPrestamo

Archivos: `presentacion/controladores/prestamos/controlador_ampliacion_prestamo.py`, `presentacion/vistas/prestamos/vista_prestamo.html`, `presentacion/vistas/prestamos/vista_solicitudes_ampliacion.html`, `servicios/prestamos/servicio_ampliacion_prestamo.py`, `dominio/gestion_prestamos/contratos_prestamos.py`, `repositorio/prestamos/repositorio_ampliacion_prestamo_sql.py`, `presentacion/static/aplicacion.js`.

### AMP-01. Solicitud pendiente y ampliación directa (decisión propuesta)

Actualmente `ampliar_prestamo()` guarda la ampliación directa y llama a `rechazar_pendiente_del_detalle()`. El usuario puede recibir una solicitud RECHAZADA a pesar de que se amplió su plazo.

Propuesta: si existe una solicitud PENDIENTE para el detalle, no realizar una ampliación directa sobre él. Mostrar «Aprobar solicitud» y «Rechazar solicitud» en su lugar. Sin solicitud pendiente, mantener la ampliación directa cuando sea elegible. Si el detalle ya fue ampliado, venció, fue devuelto o regularizado, mostrar el motivo por el que no se puede ampliar; no mostrar un formulario inútil.

Aplicar la misma restricción a la previsualización de ampliación directa y a `ampliar_prestamo()` en el servicio. Verificar el detalle y la solicitud bajo el bloqueo/transacción existente, antes de guardar. Reutilizar la consulta de solicitudes o un predicado/consulta mínima que compruebe una pendiente del detalle, sin crear DTO o repositorio adicional. Conservar la limpieza automática de solicitudes improcedentes cuando el detalle vence, se devuelve o se regulariza; no eliminar `rechazar_pendiente_del_detalle()` de todos los recorridos. Una aprobación debe registrar APROBADA, actualizar el mismo detalle y conservar el historial de ambas fechas en la misma transacción. Mantener una única ampliación efectiva por detalle y la unicidad de solicitud pendiente.

### AMP-02. Ampliaciones propias (decisión propuesta prioritaria)

Cualquier titular, incluido un encargado o administrador, puede solicitar una ampliación de su préstamo si cumple los requisitos. La autorización para modificar el plazo debe proceder de un operador que no participe en ese préstamo. No confundir permiso de gestión general con autorización para resolver la propia solicitud.

- En `solicitar_ampliacion()`, conservar la validación del titular; en la plantilla, no impedir solicitar por el solo hecho de tener `PRESTAMOS_GESTIONAR`.
- En `previsualizar_ampliacion_prestamo()` y `ampliar_prestamo()`, recuperar la cuenta autorizada y el préstamo completo del contexto; comprobar que el DNI del operador no sea titular ni integrante. Reutilizar `Prestamo.es_titular_o_integrante()` o el colaborador de préstamos que comprueba la participación, sin duplicar la regla ni crear un objeto nuevo. Verificar que la consulta cargue los participantes históricos necesarios.
- En `aprobar_solicitud_ampliacion()`, comprobar la participación antes de cualquier mutación, incluso antes de la limpieza que podría resolver la solicitud. Para que otro operador decida la solicitud propia, aplicar la misma restricción a `rechazar_solicitud_ampliacion()` si se adopta el criterio de resolución independiente; recuperar el préstamo y conservar el orden de bloqueo para evitar carreras. No ampliar permisos de administración ni reutilizar la autorización de recepción propia para ampliar plazos.
- Mostrar en la ficha las acciones de solicitud para el titular y las de gestión solo para operadores no participantes. La comprobación del servidor es definitiva.

Ejemplo de regla a integrar tras comprobar que el préstamo existe y recuperar sus participantes (no es un método nuevo obligatorio):

```python
if prestamo.es_titular_o_integrante(cuenta['dni_persona']):
    raise Conflicto('Otro encargado o administrador debe gestionar esta ampliación.')
```

### AMP-03. Recuperar la pantalla de origen de la resolución (corrección)

En `aprobar_solicitud_ampliacion()` y `rechazar_solicitud_ampliacion()`, `recuperar_formulario_tras_error()` llama siempre a `consultar_solicitudes_ampliacion()`. Si la resolución se inició desde un préstamo, se pierde el contexto. Usar un recuperador compartido que determine el origen permitido (listado o ficha). Obtener el préstamo asociado a la solicitud desde el servidor y comprobar el permiso de consulta. No confiar en un identificador de préstamo arbitrario enviado por el cliente.

En la ficha, sustituir los dos campos `volver` basados en `request.path` por una URL GET explícita:

```jinja
<input type="hidden" name="volver"
       value="{{ url_for('prestamos.consultar_prestamo', identificador=prestamo.id_prestamo) }}">
```

Al recuperar desde una URL POST, `request.path` puede apuntar a la ruta de aprobar/rechazar y provocar 405 al redirigir. Mantener destinos internos y, preferiblemente, limitar la redirección a las pantallas válidas de resolución. En el listado conservar su filtro de estado. Identificar el formulario por acción e identificador de solicitud; recuperar únicamente sus valores, abrir el panel y mostrar el estado real (si ya fue resuelta, no volver a ofrecer la resolución). Conservar el motivo del rechazo y la observación de aprobación conforme a las reglas existentes. No crear un segundo controlador.

### AMP-04. Respuesta JSON de previsualización (corrección)

Importar `NoEncontrado` desde `dominio.compartido.validacion` junto con `Conflicto` en `controlador_ampliacion_prestamo.py`. El método captura `ValueError` pero `NoEncontrado` deriva de `LookupError`. Para que el cliente pueda mostrar el error previsto, devolver JSON en el caso de recurso inexistente:

```python
except NoEncontrado as error:
    return jsonify(error=str(error)), 404
except ValueError as error:
    return jsonify(error=str(error)), 409 if isinstance(error, Conflicto) else 400
```

Conservar la respuesta de éxito `fecha` y la conversión UTC que ya utiliza el método. En JavaScript comprobar el estado HTTP y el tipo de respuesta; si llega una respuesta HTML por expiración de sesión u otro problema, informar sin lanzar un error de parseo que oculte el motivo. Previsualizar no guarda cambios ni concede una ampliación.

### AMP-05. Contador de Inicio (corrección transversal)

`presentacion/controladores/controlador_inicio.py` calcula `len(servicios['ampliaciones'].consultar_solicitudes_ampliacion('PENDIENTE'))`. El listado SQL de `RepositorioAmpliacionPrestamoSQL.consultar_solicitudes_ampliacion()` tiene `LIMIT 200`. Por tanto, el número mostrado puede quedarse en 200 aunque existan más pendientes.

Implementar el conteo específico siguiendo el patrón de `contar_reservas_pendientes()`: `contar_solicitudes_ampliacion_pendientes()` en servicio, contrato y repositorio existentes, con un `COUNT(*)` sobre solicitudes pendientes sin límite y sin multiplicarlas por joins. El servicio debe conservar el tratamiento de solicitudes improcedentes o garantizar que el conteo refleje las que siguen siendo válidas; tener en cuenta que la limpieza actual también consulta lotes limitados. No cargar todos los registros para contarlos. Conservar el permiso `PRESTAMOS_GESTIONAR` de Inicio. Mantener el límite del listado si es necesario para la presentación; no confundir listado y contador.

## 7. Control — ControladorPoliticaPrestamo

Archivos: `presentacion/controladores/control/controlador_politica_prestamo.py`, `presentacion/vistas/control/vista_politica_prestamo.html`, `servicios/control/servicio_politica_prestamo.py`.

### POL-01. Destino explícito de formulario (corrección prioritaria)

Si `eliminar_politica_prestamo()` falla, se reconstruye el formulario de edición. El formulario principal de la vista no tiene `action`; Guardar puede enviar otro POST a la ruta de eliminación. Corregirlo usando el contexto de política que ya proporciona `_mostrar_formulario_politica()`:

```jinja
<form method="post" class="formulario panel"
      action="{{ url_for('politicas.editar_politica_prestamo', identificador=politica.id_politica)
                 if politica and politica.id_politica else
                 url_for('politicas.registrar_politica_prestamo') }}">
  {{ campo_oculto_csrf() }}
  {# Conservar campos, versión y demás validaciones #}
</form>
```

Identificar también el formulario de eliminación y el de edición para recuperar solo los datos correspondientes. Ante una eliminación rechazada, conservar la política y explicar la restricción. No retirar la comprobación de referencias de préstamos históricos ni eliminar versiones usadas.

### POL-02. Recuperación de la matriz y de configuraciones (corrección de presentación)

Conservar la matriz de categorías y tipos de persona. Cuando una celda de registro/edición falla, volver a la matriz y a la misma celda con los datos enviados, en vez de cambiar a otro formulario. Si se inició desde el formulario independiente, volver a este. Usar un indicador de origen interno y un `_formulario` que identifique la combinación categoría/tipo; validar los identificadores y permisos en el servidor. No usar una URL arbitraria del cliente para decidir la navegación.

Mantener separados los formularios de límites y de horario/plazos de reserva, con identificadores distintos. Si falla uno, recuperar solo sus valores (incluidos los días seleccionados), no los de toda la pantalla. Conservar los valores persistidos y las versiones que correspondan para las demás configuraciones.

### POL-03. Conservar el diseño de políticas

| Configuración | Alcance |
|---|---|
| `PoliticaPrestamo` | Categoría y tipo de persona, plazo y permiso de salida; conserva versiones históricas. |
| `LimiteArticulosPrestamo` | Máximo global por tipo de persona, no por categoría. |
| `HorarioAtencion` y `ConfiguracionReservas` | Horario y plazos generales. |

Mantener `registrar_politica_prestamo()`, `editar_politica_prestamo()`, `eliminar_politica_prestamo()`, `guardar_limites_articulos()` y `guardar_horario_y_plazos_de_reserva()`. No sustituirlos por un método genérico `gestionar_politica()`. No alterar las políticas históricas aplicadas a préstamos anteriores ni los permisos del administrador.

## 8. Control — Integración con ControladorSancion

Aplicar `ajustes_sanciones_y_levantamiento.md` como referencia específica. Conservar los acuerdos posteriores: el administrador puede levantar una sanción LEVE, GRAVE o MUY_GRAVE regularizada, con justificación, aunque no haya terminado su plazo; el encargado solo puede levantar una LEVE. Quien levanta no debe ser participante. El cumplimiento automático, la regularización y la anulación son operaciones distintas. No utilizar la anulación para evitar una restricción de levantamiento.

En el controlador, aplicar la recuperación de errores a `aplicar_sancion_a_bien_prestado()` (nombre objetivo `evaluar_falta_en_detalle_prestamo()` si ya se aplicó la guía de nomenclatura). Volver a la ficha del préstamo y al detalle que originó el error, no a una pantalla genérica. Conservar el control de permisos y las comprobaciones del servicio. No duplicar la confirmación inicial de pérdida desde dos paneles. La recepción propia autorizada no permite evaluar favorablemente el daño propio: registrar SIN_DETERMINAR y dejar que otro operador autorizado lo evalúe. Corregir la generación de sanciones por hechos distintos cuando existe una sanción histórica, según el MD específico. No volver a introducir `Incidencia` como entidad ni crear una capa de gestión adicional.

## 9. Orden de métodos y seguimiento del código

En Python conservar `__init__()` primero; ordenar los métodos públicos por el recorrido funcional y los auxiliares privados al final. Los métodos especiales y de apoyo no necesitan aparecer en el UML de exposición. No introducir métodos solo para completar una lista ni cambiar endpoints, rutas, decoradores o firmas por el orden de las declaraciones. Conservar el nombre del concepto del dominio y la correspondencia controlador–servicio cuando son el mismo caso de uso. Mantener `guardar` para persistencia cuando corresponda.

Orden de las declaraciones existentes (usar los renombramientos aprobados si ya se aplicaron):

| Controlador | Orden de métodos públicos después de `__init__()` |
|---|---|
| `ControladorPersona` | `consultar_personas`, `buscar_personas`, `consultar_persona`, `registrar_persona`, `editar_persona`, `desactivar_persona`. |
| `ControladorCuenta` | `registrar_cuenta`, `activar_cuenta`, `editar_cuenta`, `cambiar_clave_propia`, `restablecer_clave`. |
| `ControladorAcceso` | `iniciar_sesion`, `cerrar_sesion`. |
| `ControladorRecurso` | `consultar_recursos`, `consultar_recurso`, `consultar_administracion_recursos`, `registrar_recurso`, `editar_recurso`, `eliminar_recurso`, `consultar_categorias`, `registrar_o_editar_categoria`, `eliminar_categoria`. |
| `ControladorBienMaterial` | `consultar_bienes_materiales`, `consultar_bien_material`, `registrar_bien_material`, `editar_bien_material`, `cambiar_estado_bien_material`, `eliminar_bien_material`. |
| `ControladorPrestamo` | `consultar_prestamos`, `consultar_prestamo`, `consultar_bienes_disponibles`, `registrar_prestamo`, `registrar_devolucion`, `registrar_discrepancia_devolucion`, `registrar_perdida_bien_material`, `rectificar_devolucion`, `autorizar_operacion_propia`, `registrar_vencimientos_de_prestamos`. |
| `ControladorReserva` | `consultar_reservas`, `consultar_reserva`, `registrar_reserva`, `preparar_reserva`, `entregar_reserva`, `cancelar_reserva`, `rechazar_reserva`, `expirar_reserva`. |
| `ControladorAmpliacionPrestamo` | `consultar_solicitudes_ampliacion`, `solicitar_ampliacion`, `previsualizar_ampliacion_prestamo`, `ampliar_prestamo`, `aprobar_solicitud_ampliacion`, `rechazar_solicitud_ampliacion`. |
| `ControladorPoliticaPrestamo` | `consultar_politicas_prestamo`, `registrar_politica_prestamo`, `editar_politica_prestamo`, `eliminar_politica_prestamo`, `guardar_limites_articulos`, `guardar_horario_y_plazos_de_reserva`. |
| `ControladorSancion` | `consultar_sanciones`, `consultar_sancion`, `aplicar_sancion_a_bien_prestado`, `evaluar_sancion`, `regularizar_sancion`, `registrar_recuperacion_del_bien_original`, `levantar_sancion`, `anular_sancion`, `guardar_configuracion_sanciones`. |

```mermaid
flowchart LR
    V[Formulario HTML] --> C[Controlador: registrar / editar / gestionar operación]
    C --> S[Servicio: autorizar y coordinar]
    S --> D[Dominio: validar y aplicar regla]
    S --> R[Repositorio: consultar y guardar]
    R --> SQL[(MySQL)]
    S --> C
    C --> U[Redirigir o recuperar formulario]
```

## 10. Orden de implementación

| Prioridad | Identificadores | Trabajo |
|---|---|---|
| 1 | PER-02, REC-03, POL-01, AMP-03, AMP-04 | Corregir destinos y recuperación de formularios; JSON de previsualización. |
| 2 | REC-05 y sección 8 | Integrar las reglas de sanciones, recepción propia y recuperación original. |
| 3 | AMP-01 y AMP-02 | Adoptar las decisiones propuestas de ampliación y aplicar conjuntamente servicio e interfaz. |
| 4 | REC-01, PRE-03, AMP-05 | Alta conjunta, historial por detalle y contador real. |
| 5 | PER-01, PER-03, REC-02, REC-04, PRE-01, PRE-02, PRE-04, PRE-05, RES-01 a RES-03, POL-02 | Simplificar acciones y conservar el contexto de pantalla. |
| 6 | Sección 9 | Ordenar declaraciones y aplicar los nombres ya acordados; comprobar referencias y rutas. |

Aplicar los cambios en etapas pequeñas, sin refactorizaciones generales no solicitadas. Las protecciones del servicio y los cambios de interfaz relacionados deben estar integrados antes de dar por finalizado cada ajuste.

## 11. Pruebas de aceptación

| Caso | Resultado esperado |
|---|---|
| Persona ya inactiva | No se muestra la acción de desactivación; se puede editar para reactivar con permiso. |
| Desactivación no autorizada | Se rechaza sin alterar cuenta, persona o sesiones indebidamente; se conserva el contexto. |
| Cambio de tipo | Solo operador autorizado, motivo e historial conservados. |
| Restablecimiento fallido | Permanece en edición; el siguiente Guardar llama a editar, no a restablecer. |
| Formularios de cuenta | Motivo y datos de edición no se mezclan; credenciales no se exponen al recuperar errores. |
| Cuenta sin activar, bloqueada o inactiva | Etiqueta correcta; inicio de sesión sigue las reglas reales. |
| Recurso sin datos de bien | Se registra solo el recurso. |
| Recurso con datos de bien sin código | Error comprensible, sin alta parcial. |
| Recurso y primer bien válidos | Ambos se registran en la misma transacción. |
| Falla el guardado del bien | Rollback del recurso nuevo y del bien. |
| Eliminación con relaciones | No se ofrece cuando se conocen las restricciones; POST directo se rechaza sin perder datos. |
| Error en cambio manual de estado | Recupera únicamente ese formulario, sin cambiar los estados ocultos de mantenimiento. |
| Bien prestado o reservado | No se libera manualmente. |
| Original perdido y repuesto | No pasa a DISPONIBLE por edición manual; recuperación y mantenimiento siguen el flujo acordado. |
| Préstamo a un tercero / propio | El campo de autorización aparece solo cuando corresponde y el servicio valida ambos casos. |
| Devolución de varios bienes | Sigue siendo posible y conserva el resultado y las observaciones de cada detalle. |
| Discrepancia de un bien | El historial de otro detalle no la presenta como un evento propio. |
| Rectificación de devolución | Conserva los datos originales como rectificados; no presenta la devolución eliminada como vigente. |
| Reserva de varios detalles | Preparación y entrega atómicas; no se registra el préstamo dos veces. |
| Reserva vencida | Expira automáticamente; los bienes se liberan según las reglas existentes. |
| Ampliación directa con solicitud pendiente | Si se adopta AMP-01, se rechaza la directa y se ofrece resolver la solicitud existente. |
| Aprobación válida | Solicitud APROBADA, plazo actualizado una sola vez y fechas históricas conservadas. |
| Titular con rol de gestión | Puede solicitar ampliación propia; no puede concedérsela ni aprobarla si se adopta AMP-02. |
| Integrante de préstamo grupal | Tampoco puede gestionar su propia ampliación; otro operador sí puede hacerlo si es elegible. |
| Detalle vencido, devuelto, regularizado o ampliado | No concede otra ampliación; se conserva la limpieza de solicitudes improcedentes. |
| Aprobar/rechazar con error desde ficha | Recupera la ficha y el formulario correctos, sin redirección 405 en el siguiente envío. |
| Aprobar/rechazar con error desde listado | Mantiene listado, filtro y formulario correspondiente. |
| Previsualización de detalle inexistente | JSON con mensaje y HTTP 404; no cambia el plazo. |
| Más de 200 solicitudes pendientes válidas | Inicio muestra el conteo total y respeta los permisos. |
| Eliminación fallida de política | El siguiente Guardar llama a edición, no a eliminación. |
| Error en una celda de políticas | Recupera únicamente esa celda y conserva el resto de la matriz. |
| Error en horario o límites | Recupera el formulario correspondiente y los días seleccionados, sin mezclar datos. |
| Sanción grave regularizada antes del plazo | Administrador no participante puede levantarla; encargado no puede. |
| Sanción propia o sin regularizar | No se puede levantar aunque se envíe la solicitud POST directamente. |
| Otras sanciones activas | Levantar una sola no libera las restricciones de las demás. |
| Error al evaluar falta desde préstamo | Se conserva la ficha, el detalle y los datos del formulario correspondiente. |
| Control de rutas y referencias | No aparecen 405 por destinos incorrectos, endpoints inexistentes ni enlaces rotos tras ordenar/renombrar. |

Ejecutar pruebas unitarias, de controladores con Flask y de integración con MySQL donde existan escrituras, concurrencia o auditoría. Probar manualmente la interfaz con una cuenta de encargado y una de administrador. Documentar los resultados y cualquier limitación del entorno. Este MD consolida la revisión; todavía no aplica las modificaciones ni acredita que las pruebas de aceptación hayan pasado.
