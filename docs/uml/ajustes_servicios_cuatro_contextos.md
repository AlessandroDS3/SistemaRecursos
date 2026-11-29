# SistemaRecursos — Correcciones y observaciones de los servicios de aplicación

## 1. Objetivo y alcance

Simplificar los servicios de aplicación de personas y usuarios, recursos, préstamos y control, sin perder las reglas de negocio, las transacciones ni la correspondencia entre el código y la arquitectura extendida. El servicio de reportes se revisa como componente transversal.

**Código de referencia:** `rediseno-y-cierre-pendientes-fd3f50f.zip`. Las rutas de este documento son relativas a `SistemaRecursos/`. Las líneas corresponden a ese ZIP; si la rama cambió, localizar los métodos por nombre.

Este documento consolida la revisión de los 11 servicios de los cuatro contextos y el servicio de reportes. Distingue tres tipos de intervención:

- **Corrección:** resolver un fallo de funcionamiento o integridad identificado.
- **Simplificación:** reducir duplicación, intermediación o código que no tiene consumidores de producción, después de adaptar las dependencias.
- **Decisión propuesta:** cambiar una regla de negocio o incorporar una mejora de concurrencia que todavía requiere aprobación. No confundirla con una regla ya implementada.

Aplicar conjuntamente los acuerdos vigentes de `ajustes_controladores_cuatro_contextos.md`, `ajustes_sanciones_y_levantamiento.md` y `guia_nombres_orden_y_seguimiento_revisada.md`. Si un cambio de controlador exige un cambio de servicio, realizar ambos en la misma etapa. Conservar los nombres completos de las entidades (`bien_material`, `detalle_prestamo`, `ampliacion_prestamo`); no abreviarlos arbitrariamente. Usar los nombres actuales para localizar el código y los nombres acordados cuando se aplique el renombramiento.

No crear servicios, entidades, interfaces, repositorios o tablas adicionales para resolver estas observaciones. Los métodos del dominio deciden sus reglas; los servicios autorizan, recuperan datos y coordinan el caso de uso; los repositorios persisten y consultan MySQL; los controladores reciben y presentan información. Conservar las garantías de seguridad, integridad, concurrencia e historial. No modificar los MDJ en esta entrega de implementación: documentar el resultado efectivo para sincronizarlos posteriormente.

## 2. Personas y usuarios

### SER-PER-01. ServicioAplicacionPersona: conservar el flujo compartido y revisar la autorización de fichas administradoras

**Archivo:** `servicios/personas_usuarios/servicio_persona.py`.

| Método actual | Línea | Decisión |
|---|---:|---|
| `registrar_persona()` | 64 | Conservar. |
| `editar_persona()` | 67 | Conservar. |
| `desactivar_persona()` | 70 | Conservar. |
| `_validar_y_guardar_persona()` | 75 | Conservar el núcleo compartido y revisar la autorización. |

Los tres casos de uso reutilizan `_validar_y_guardar_persona()`. No repetir la validación ni crear otra operación de reactivación: editar una persona permite cambiarla a ACTIVA. Mantener el cambio de tipo institucional reservado al administrador, su justificación e historial.

**Decisión propuesta (prioridad alta):** impedir que un encargado desactive la ficha de una persona asociada a una cuenta con rol ADMINISTRADOR, aunque exista otro administrador activo. Actualmente `proteger_administradores()` protege al último administrador y la desactivación propia, pero no prohíbe por sí sola esa operación a un encargado.

Aplicar la restricción en `_validar_y_guardar_persona()` para que cubra tanto editar como desactivar. Después de bloquear las cuentas y consultar la ficha anterior, identificar la cuenta asociada y el rol real del operador. Ejemplo de condición, dentro del bloque `if cuenta:` y antes de persistir cambios:

```python
if (
    cuenta['rol'] == 'ADMINISTRADOR'
    and actor_cuenta['rol'] != 'ADMINISTRADOR'
    and ficha_anterior.estado == EstadoPersona.ACTIVA
    and persona.estado == EstadoPersona.INACTIVA
):
    raise PermissionError(
        'Solo un administrador puede desactivar a una persona administradora.'
    )
```

Es un ejemplo de la regla propuesta, no un reemplazo del método completo. Mantener `proteger_administradores()`, el control de la desactivación propia, el cierre de sesiones y los bloqueos actuales. Revisar también la interfaz para que no ofrezca una desactivación que el operador no puede ejecutar. No ampliar esta restricción a todos los cambios de información personal sin una decisión expresa.

**Observación de simplificación:** la edición reconstruye `Persona` a partir de los datos recibidos, lee la ficha previa para decidir si necesita bloquear cuentas y vuelve a leerla bajo bloqueo. La segunda lectura comprueba la versión real y evita que una modificación concurrente pase inadvertida. No sustituirla por la primera lectura ni retirar los bloqueos por ahorrar líneas. Solo reducir conversiones o consultas si se conserva el orden de bloqueo cuentas → persona y se demuestra la equivalencia.

### SER-PER-02. ServicioAplicacionCuenta: conservar los casos de uso y reducir una autorización redundante

**Archivo:** `servicios/personas_usuarios/servicio_cuenta.py`.

Conservar `registrar_cuenta()`, `registrar_cuenta_administradora_inicial()`, `activar_cuenta()`, `editar_cuenta()`, `restablecer_clave()` y `cambiar_clave_propia()`. La creación de una cuenta, el establecimiento de credenciales iniciales y su restablecimiento no son la misma operación.

`_guardar_credenciales()` (línea 68) es un auxiliar necesario: las operaciones de activación, cambio de clave y restablecimiento comparten la escritura de credenciales y la revocación de sesiones. No copiar su contenido en cada caso de uso.

**Simplificación:** en `editar_cuenta()` (línea 206) se exige `USUARIOS_GESTIONAR`, y cuando se cambia el rol se exige también `ROLES_GESTIONAR`. Posteriormente se vuelve a buscar `cuenta_actor` dentro de las cuentas bloqueadas, se calcula `administrador` y se verifica si el operador puede editar otra cuenta administradora. Con los roles fijos de `rol.py`, el permiso de gestionar usuarios ya está reservado al administrador.

Antes de retirar el segundo bloque de autorización, confirmar mediante pruebas que `USUARIOS_GESTIONAR` sigue siendo exclusivo del administrador, que la cuenta operativa se obtiene con sus permisos reales y que no existe un camino alternativo sin autorización. Si se cumple, retirar únicamente el bloque redundante (`cuenta_actor`, `administrador` y su condición). Si los permisos pasan a ser configurables, reevaluar esta decisión. Conservar `consultar_cuentas_con_bloqueo()`, `proteger_administradores()`, la comprobación de versión, la unicidad del nombre de usuario, `ROLES_GESTIONAR`, las transiciones del dominio y la revocación de sesiones al cambiar rol o estado.

Conservar la creación inicial del administrador bajo las reglas especiales de inicialización. Aplicar la corrección del formulario de edición y restablecimiento de PER-02 del documento de controladores. No introducir contraseñas, hashes o códigos en las proyecciones enviadas a las vistas.

### SER-PER-03. ServicioAplicacionAcceso y CuentaAcceso

**Archivos:** `servicios/personas_usuarios/servicio_acceso.py`, `dominio/gestion_personas_usuarios/acceso.py`, `cuenta.py`, `contratos_personas_usuarios.py`, `repositorio/personas_usuarios/repositorio_acceso_sql.py` y los consumidores de autenticación.

Conservar `autenticar_cuenta()`, `consultar_cuenta_activa()`, `registrar_sesion()`, `validar_sesion()` y `cerrar_sesion()`. Cada uno representa una fase distinta del acceso al sistema. Mantener la limitación de intentos, comprobación de cuenta y persona activas, cambio obligatorio de credenciales, vigencia de sesión, cierre y revocación.

**Simplificación pendiente:** revisar la integración de `CuentaAcceso` en `UsuarioSistema` según la discusión anterior. La clase actual contiene un objeto `UsuarioSistema`, el estado de la persona, nombres, apellidos y permisos; varias propiedades delegan al objeto contenido. Ocultarla en UML no equivale a retirarla de Python.

Si se adopta esa integración, trasladar `puede_acceder()`, `tiene_permiso()`, `nombre_completo` y `version_credenciales` a la representación de cuenta autenticada acordada. Derivar los permisos de `Rol` en lugar de guardar una copia independiente. Obtener el estado y los datos de la persona del JOIN existente; no añadir columnas redundantes a `usuario_sistema`. Una cuenta sin estado de persona conocido no debe conceder acceso. Adaptar contratos, repositorio, servicio, seguridad, controladores, plantillas y pruebas antes de retirar la clase. Unificar `dni`/`dni_persona` sin romper consumidores. Mantener la función de autorización operativa `exigir_permiso()` (objetivo: `validar_permiso()`).

Esta integración es una propuesta separada: no es un requisito para corregir los servicios ni justifica cargar datos de autenticación sensibles en todos los listados. Si resulta más invasiva que la simplificación obtenida, conservar la clase interna y no mostrarla en el diagrama.

## 3. Recursos

### SER-REC-01. ServicioAplicacionRecurso: registro de recurso y primer bien material

**Archivo:** `servicios/recursos/servicio_recurso.py`, `_validar_y_guardar_recurso()` (línea 64, especialmente 84–91).

**Corrección:** cuando se introducen datos descriptivos del primer ejemplar sin código de inventario, el registro actual puede guardar solamente el recurso y descartar los datos del bien. Validar la presencia de datos del primer bien antes de guardar. Si están todos vacíos, admitir un recurso sin ejemplares. Si se introduce número de serie, ubicación, descripción u otro campo propio del ejemplar, exigir un código válido. Considerar vacíos los campos en blanco; no interpretar automáticamente un valor predeterminado del formulario como intención de registrar un bien.

Reutilizar los campos explícitos de `CAMPOS_DESCRIPTIVOS_BIEN` y las validaciones de `BienMaterial.desde_diccionario()`. Mantener el código obligatorio cuando corresponda, la comprobación de unicidad y la escritura del recurso y del primer bien dentro de la misma transacción. Si falla cualquiera de los dos guardados, no debe quedar un recurso parcialmente registrado. No abrir otra transacción desde el servicio de bienes materiales.

Conservar `_validar_y_guardar_recurso()` y `_validar_y_guardar_categoria()` para compartir validaciones de registro y edición. Conservar registro, edición, consulta y eliminación de categorías dentro del servicio actual. No crear `ServicioAplicacionCategoria` ni repetir las reglas de eliminación que ya existen en `CategoriaRecurso` y `Recurso`.

### SER-REC-02. ServicioAplicacionBienMaterial: consultas, mantenimiento y recuperación

**Archivo:** `servicios/recursos/servicio_bien_material.py`.

| Método actual | Línea | Decisión |
|---|---:|---|
| `consultar_bien_material()` | 22 | Conservar: datos y versión para editar. |
| `consultar_detalle_bien_material()` | 31 | Conservar: ficha e historial, con acciones. |
| `consultar_bien_disponible_para_prestamo()` | 49 | Conservar: selección de ejemplar para préstamo. |
| `_validar_y_guardar_bien_material()` | 63 | Conservar: registro y edición comparten validación. |
| `cambiar_estado_bien_material()` | 95 | Conservar: cambios de estado y mantenimiento. |
| `consultar_historial_bien_material()` | 119 | Conservar: trazabilidad. |
| `eliminar_bien_material()` | 129 | Conservar: eliminación bajo restricciones. |

Las consultas no son equivalentes aunque recuperen datos del mismo bien. No fusionarlas mediante parámetros booleanos innecesarios ni cargar la ficha completa cada vez que se selecciona un ejemplar.

**Corrección prioritaria:** impedir que el cambio manual de PERDIDO a DISPONIBLE permita recuperar un bien original que ya fue repuesto. La recuperación posterior a reposición debe pasar por `ServicioAplicacionSancion.registrar_recuperacion_del_bien_original()`, registrar fecha y responsable y dejar el original en MANTENIMIENTO según el acuerdo previo. El bien original perdido sin reposición sigue su flujo de regularización correspondiente. El préstamo regularizado por reposición no vuelve a abrirse. Conservar la transacción y el historial de ambos bienes; no crear `MantenimientoBien` ni otra tabla. Aplicar SER-REC-02 junto con REC-05 del documento de controladores y la sección 7.3 del documento de sanciones.

## 4. Préstamos

### SER-PRE-01. ServicioAplicacionPrestamo: una representación coherente durante la devolución

**Archivos:** `servicios/prestamos/servicio_prestamo.py`, `dominio/gestion_prestamos/prestamo.py`, `servicios/control/operaciones_sancion.py` y los contratos/repositorios que reciben los datos de las operaciones.

**Simplificación:** `registrar_devolucion()` (líneas 178–230) recupera el préstamo operativo bajo bloqueo, crea una entidad `Prestamo`, obtiene los detalles, construye los detalles recibidos y después modifica también los diccionarios originales (`fecha_devolucion`, `condicion_devolucion`). Finalmente vuelve a construir `Prestamo` para calcular el estado. Esto obliga a sincronizar dos representaciones del mismo hecho.

Trabajar con los detalles actualizados por `DetallePrestamo.registrar_devolucion()`. Las entidades actuales usan `dataclass(frozen=True)`: no mutar sus atributos directamente. Reemplazar los detalles devueltos por los objetos que retorna el dominio, manteniendo sin cambios los detalles no recibidos. Como solución orientativa para el cálculo del estado, sin modificar la semántica de las entidades:

```python
from dataclasses import replace

actualizados = {recibido.id_detalle: recibido for recibido, _ in recibidos}
prestamo_actualizado = replace(
    entidad,
    detalles=tuple(
        actualizados.get(detalle.id_detalle, detalle)
        for detalle in entidad.detalles
    ),
)
nuevo = prestamo_actualizado.calcular_estado(ahora)
```

`recibidos` ya existe en el flujo actual. Este fragmento muestra cómo evitar la reconstrucción a partir de diccionarios modificados; no es por sí solo la refactorización completa. Adaptar los auxiliares `registrar_sancion_por_retraso()`, `registrar_sancion_por_danio_en_devolucion()` y `regularizar_sancion_tras_devolucion()` para que reciban los datos necesarios sin depender de una copia mutable paralela. Si requieren contexto de la consulta operativa que no forma parte de la entidad, conservarlo como dato de lectura explícito, no añadir atributos artificiales ni perder datos de inventario o política.

Mantener la validación previa de todos los bienes seleccionados y la devolución de varios bienes en una transacción. Conservar el orden de evaluación de retraso, persistencia de devolución, evaluación de daño y regularización, verificando que los cálculos temporales empleen el detalle original o actualizado según el hecho que evalúan. Recalcular el estado del préstamo una sola vez después de las devoluciones. No utilizar un nuevo estado del detalle. Mantener el uso único de la autorización propia y los datos históricos.

```mermaid
flowchart TD
 A[registrar_devolucion] --> B[Validar permiso y autorización propia]
 B --> C[Consultar préstamo operativo con bloqueo]
 C --> D[Construir Prestamo y validar todos los detalles]
 D --> E[DetallePrestamo.registrar_devolucion]
 E --> F[Comprobar retraso y guardar devolución]
 F --> G[Evaluar responsabilidad y regularización]
 G --> H[Actualizar detalles y calcular estado del préstamo]
 H --> I[Guardar estado e historial en la misma transacción]
```

### SER-PRE-02. Autorizaciones propias y participación

Conservar las operaciones actuales de `ServicioAplicacionPrestamo`:

| Método actual | Línea | Observación |
|---|---:|---|
| `autorizar_operacion_propia()` | 31 | Caso de uso explícito. |
| `validar_autorizacion_propia()` | 56 | Valida autorización, acción, vigencia y préstamo. |
| `registrar_uso_autorizacion()` | 66 | Registra el uso de la autorización. |
| `es_titular_o_integrante_del_prestamo()` | 73 | Reutilizar `Prestamo.es_titular_o_integrante()` si la entidad incluye a todos los participantes. |
| `exigir_operador_que_no_participe_en_el_prestamo()` | 77 | Conservar la regla y aplicar el nombre de la guía revisada. |
| `validar_autorizacion_de_recepcion_propia()` | 82 | Conservar; diferencia una recepción ordinaria de una propia autorizada. |

No eliminar una comprobación compartida solo porque tenga pocos pasos. Algunos consumidores recuperan únicamente proyecciones y necesitan verificar la participación mediante el repositorio. No sustituir esa consulta por una colección incompleta de participantes. Las operaciones de reserva, préstamo y sanción deben seguir usando los hechos históricos del grupo.

**Correcciones asociadas:** aplicar la regla de recepción propia de `ajustes_sanciones_y_levantamiento.md`: si el operador es titular o integrante del préstamo, la autorización de recepción no autoriza decidir la responsabilidad de su propio daño. Una devolución dañada propia queda `SIN_DETERMINAR`; otro operador autorizado y no participante realiza la evaluación. No permitir que el operador descarte su responsabilidad o se aplique una sanción a sí mismo.

Corregir `registrar_discrepancia_devolucion()` (232) para vincular el evento al detalle concreto. Corregir `rectificar_devolucion()` (247) y los informes de historial para conservar y mostrar los valores originales rectificados junto con el motivo, fecha y responsable. Para `registrar_perdida_bien_material()` (276), conservar un único recorrido de pérdida inicial visible y reutilizar las reglas de sanción; no quitar la funcionalidad de reevaluar faltas posteriores.

### SER-PRE-03. Retirar la consulta de condiciones sin consumidores de producción

**Simplificación condicionada:** `consultar_condiciones_prestamo()` (línea 89) ya no se llama desde los controladores del ZIP. Sus consumidores restantes son pruebas de integración de cupo en `tests/integracion/test_cierre_mysql.py`.

1. Verificar todas las referencias Python, Jinja y JavaScript en la rama actual.
2. Adaptar las pruebas que comprueban `pendientes` y `reservas` para consultar los cupos reales mediante `RepositorioPrestamoSQL.consultar_cupo_persona(persona, reserva_origen=None)` dentro de la transacción apropiada; usar una `PersonaParaPrestamo` válida y sus datos actuales. Esta consulta devuelve `CupoArticulos` (atributos `limite`, `pendientes`, `reservas`), no el diccionario antiguo.
3. Comprobar que las pruebas continúan verificando los mismos conteos para titular, integrantes, préstamos pendientes, reservas activas, regularización, cancelación y exclusión de la reserva origen. No retirar la prueba por retirar el método. La consulta antigua también incluía políticas y horario; confirmar que no queda otro consumidor que dependa de esos datos.
4. Si no queda ningún consumidor, retirar el método de `ServicioAplicacionPrestamo`, `IRepositorioPrestamo` (`dominio/gestion_prestamos/contratos_prestamos.py`, línea 29) y `RepositorioPrestamoSQL` (`repositorio/prestamos/repositorio_prestamo_sql.py`, línea 51). Registrar la retirada para el UML.

No eliminar `_consultar_bienes_pendientes()`, `_contar_reservas_activas()`, `consultar_cupo_persona()` ni las consultas reales usadas para validar entregas y reservas. No cambiar los límites ni la política aplicada al préstamo.

### SER-RES-01. ServicioAplicacionReserva: conservar la coordinación común

**Archivo:** `servicios/prestamos/servicio_reserva.py`.

Conservar `preparar_reserva()` (129), `entregar_reserva()` (132), `cancelar_reserva()` (135), `rechazar_reserva()` (138) y `expirar_reserva()` (141). Los métodos delegan en `_procesar_accion_reserva()` (188), que comparte autorización, transacción, cambios de estado e historial. Son casos de uso distintos; no repetir toda esa lógica en cinco métodos ni sustituir sus nombres por una sola operación pública genérica.

Mantener `_registrar_prestamo_de_reserva()` (165), que reutiliza `registrar_entrega_prestamo_en_transaccion()` del servicio de préstamos. No abrir una transacción separada ni registrar un préstamo por cada línea de la reserva. Conservar asignación y liberación atómicas de los bienes, prioridad y cupo de todos los integrantes. Mantener la separación entre preparar físicamente los bienes y entregarlos.

### SER-RES-02. Construcción explícita de ConfiguracionReservas

**Simplificación:** `_leer_plazos_de_reserva()` (126; nombre objetivo `_obtener_configuracion_reservas()`) accede a `ConfiguracionReservas.__dataclass_fields__` para seleccionar los campos. El servicio de políticas también usa esa introspección para exigir y construir la configuración.

Son cuatro campos conocidos. Preferir su construcción explícita en los puntos de lectura, conservando las validaciones actuales:

```python
return ConfiguracionReservas(
    plazo_espera=fila['plazo_espera'],
    unidad_espera=fila['unidad_espera'],
    plazo_retiro=fila['plazo_retiro'],
    unidad_retiro=fila['unidad_retiro'],
)
```

Si se comparte la conversión, utilizar un método sencillo `desde_diccionario()` en la clase existente, no otra clase de conversión. Elegir una sola forma. Mantener el rechazo de una configuración incompleta donde se exigen los cuatro campos; no utilizar valores predeterminados que oculten una entrada incompleta. Conservar `calcular_vencimiento_de_reserva()` y el horario de atención. No confundir el plazo de reserva con el plazo de devolución del préstamo.

### SER-AMP-01. Consolidar consultas de solicitudes de ampliación

**Archivos:** `servicios/prestamos/servicio_ampliacion_prestamo.py`, `dominio/gestion_prestamos/contratos_prestamos.py`, `repositorio/prestamos/repositorio_ampliacion_prestamo_sql.py` y controladores de préstamos y ampliaciones.

**Simplificación:** unificar `consultar_solicitudes_ampliacion()` (155) y `consultar_solicitudes_de_ampliacion_del_prestamo()` (159). El contrato y el repositorio ya admiten `estado` y `prestamo`, por lo que no se necesita otro método SQL para el listado.

Firma objetivo del servicio (una vez aplicada también SER-AMP-02):

```python
def consultar_solicitudes_ampliacion(self, estado='PENDIENTE', prestamo=None):
    if prestamo is not None:
        prestamo = validar_entero(prestamo)
    return self.repositorio.consultar_solicitudes_ampliacion(
        estado=estado or None,
        prestamo=prestamo,
    )
```

Conservar las validaciones de estados del flujo actual. El listado de pendientes utiliza el valor por defecto; para la ficha de préstamo usar `consultar_solicitudes_ampliacion(estado=None, prestamo=identificador)`, pues debe incluir todo su historial y no solo las pendientes. Adaptar `ControladorPrestamo.consultar_prestamo()` y la recuperación de ficha de `ControladorAmpliacionPrestamo`, además de los mocks en `test_pantallas_cierre.py` y `test_cierre_mysql.py`. Retirar la consulta particular solo después de adaptar todos los consumidores. Si el listado general incluye paginación o límite SQL, no confundir su longitud con el total de solicitudes pendientes.

### SER-AMP-02. Separar la consulta de la revisión de vencimientos

**Simplificación:** actualmente ambas consultas llaman a `rechazar_solicitudes_improcedentes()` antes de devolver las filas. Una consulta termina modificando estados e historial. La revisión automática ya se ejecuta desde el procesador de `app.py`.

Dejar las consultas sin escrituras y mantener `rechazar_solicitudes_improcedentes()` (164) como operación explícita del procesador. En aprobación, ampliación directa y demás escrituras pertinentes, revalidar el estado y la vigencia bajo bloqueo. En el caso de una solicitud ya improcedente, no aprobarla ni ampliar el plazo: realizar la transición automática correspondiente en una transacción que se confirme y comunicar el resultado, o rechazar la operación y dejar la resolución al procesador. No registrar una resolución dentro de una transacción que después se revierte por lanzar una excepción. Las vistas pueden reflejar que una solicitud pendiente de revisión ya no admite aprobación según sus datos actuales. Conservar auditoría, fecha, motivo y ausencia de responsable humano en el rechazo automático. No inventar un usuario del sistema.

Adaptar las pruebas que antes dependían de que una consulta produjera el rechazo: invocar explícitamente la revisión y comprobar su resultado. La limpieza periódica, no el acto de abrir la ficha, debe mantener actualizados los estados. No perder las revalidaciones de escritura ni permitir una aprobación extemporánea aunque todavía no haya transcurrido el siguiente ciclo del procesador.

### SER-AMP-03. Solicitud pendiente cuando se pierde un bien material

**Corrección:** `consultar_detalles_con_solicitudes_improcedentes()` (repositorio de ampliaciones, línea 131) contempla vencimiento, ampliación aplicada, devolución y regularización, pero no comprueba expresamente el estado PERDIDO del bien. `SolicitudAmpliacion.causa_de_rechazo()` tampoco lo contempla. El cálculo de ampliación sí exige que el bien esté PRESTADO, por lo que una solicitud puede quedar pendiente aunque ya no sea procedente.

Adaptar los dos puntos, no solo la consulta inicial. Incorporar el estado real del bien en la selección de candidatos y, bajo bloqueo, en la reconstrucción del detalle que utiliza `rechazar_pendiente_del_detalle()`. Actualmente este último ejecuta `SELECT * FROM detalle_prestamo`, que no recupera `bien_material.estado`; no dar por disponible un atributo que la consulta no ha leído. Mantener el orden de bloqueos compatible con las operaciones de pérdida y ampliación. En `causa_de_rechazo()` devolver un motivo claro si el bien está PERDIDO. Aprovechar la operación de rechazo pendiente al confirmar la pérdida si ya se dispone del mismo contexto transaccional; conservar el procesador como respaldo. No rechazar solicitudes por una mera alerta de posible pérdida.

**Criterio:** tras confirmar una pérdida, la solicitud pendiente del detalle debe quedar RECHAZADA por una causa registrada, sin esperar necesariamente a la fecha límite de devolución, y nunca puede aprobarse. Las solicitudes de otros detalles no se afectan.

### SER-AMP-04. Reglas propuestas de ampliación propias y pendientes

Aplicar AMP-01 y AMP-02 del documento de controladores si se aprueban esas decisiones de negocio:

- Si existe una solicitud PENDIENTE para un detalle, no realizar ampliación directa como un caso de uso paralelo; resolver la solicitud existente. Evitar conceder una ampliación y dejar al solicitante un rechazo contradictorio. Comprobar la pendiente bajo el bloqueo que ya protege la ampliación única por detalle.
- Permitir que el titular de un préstamo solicite ampliación aunque tenga rol ENCARGADO_PRESTAMOS o ADMINISTRADOR. El permiso de gestión no lo excluye de sus derechos como prestatario.
- Exigir que quien amplía directamente o aprueba la solicitud no sea titular ni integrante. Reutilizar `Prestamo.es_titular_o_integrante()` cuando todos los participantes estén cargados. No depender de un botón oculto. Mantener la autorización y la revalidación al ejecutar la escritura; revisar también la resolución de solicitudes propias según el acuerdo de controladores.

Conservar `solicitar_ampliacion()`, `previsualizar_ampliacion_prestamo()`, `ampliar_prestamo()`, `aprobar_solicitud_ampliacion()`, `rechazar_solicitud_ampliacion()` y `_validar_y_calcular_nuevo_plazo()`. Mantener el máximo de una ampliación efectiva por detalle, el cálculo desde la fecha anterior, el horario, elegibilidad, sanciones, demanda de reservas y prioridad. No reintroducir la entidad `AmpliacionPrestamo`.

## 5. Control

### SER-POL-01. ServicioAplicacionPoliticaPrestamo: conservar el versionado de políticas

**Archivo:** `servicios/control/servicio_politica_prestamo.py`.

Conservar `registrar_politica_prestamo()` (37), `editar_politica_prestamo()` (40) y `_guardar_nueva_version_de_politica()` (43). Compartir la validación y el guardado es correcto; no mezclar dos versiones de una misma política ni alterar las condiciones históricas aplicadas a los préstamos. Conservar la eliminación conforme a las relaciones existentes.

### SER-POL-02. Control de cambios en configuraciones generales

**Mejora propuesta, no un requisito nuevo ya acordado:** las políticas y la configuración de sanciones tienen control de versión. `guardar_horario_y_plazos_de_reserva()` (64) y `guardar_limites_articulos()` (94) no comprueban la versión recibida. Dos administradores pueden abrir la misma configuración y sobrescribir cambios sin advertencia.

Si se adopta esta mejora, reutilizar `calcular_version_de_registro()` y `exigir_version_vigente()` (objetivo `validar_version_vigente()`) de `dominio/compartido/validacion.py`. Calcular la versión al consultar cada sección y enviarla como campo oculto de su formulario. Antes de guardar, obtener y bloquear los valores actuales en la misma transacción, reconstruir la misma representación canónica y comprobar la versión recibida. Para límites, comprobar el conjunto completo por tipo institucional, ordenado de forma estable; no depender del orden arbitrario de las filas. Si la versión cambió, comunicar el conflicto y pedir recargar. No almacenar una columna de versión adicional ni crear un servicio de configuración.

Mantener la actualización conjunta de horario y cuatro campos de reserva, y el conjunto de límites de todos los tipos. Conservar los límites por tipo de persona independientes de las políticas por categoría. No convertir valores ausentes en cero. Aplicar la simplificación de `ConfiguracionReservas` de SER-RES-02. Revisar permisos con el criterio de SER-PER-02 si existe una comprobación de rol redundante; no retirar la autorización real ni cambiar los roles fijos.

### SER-SAN-01. ServicioAplicacionSancion y operaciones compartidas

**Archivos:** `servicios/control/servicio_sancion.py` y `servicios/control/operaciones_sancion.py`.

Conservar ambos archivos. `servicio_sancion.py` coordina las operaciones que realizan los operadores y la revisión de vencimientos; `operaciones_sancion.py` contiene operaciones que utilizan también los servicios de préstamos y devoluciones. Fusionarlos puede introducir dependencias circulares o duplicación. No crear otro servicio ni una nueva entidad `Incidencia`.

Aplicar íntegramente `ajustes_sanciones_y_levantamiento.md`. En particular:

| Operación | Comportamiento acordado |
|---|---|
| `levantar_sancion()` (106) | Encargado: solo LEVE. Administrador: LEVE, GRAVE y MUY_GRAVE, incluso antes del plazo. Exigir sanción activa, regularización que corresponda, justificación y operador no participante. |
| `anular_sancion()` (119) | Solo administrador por error de aplicación, conservando historial. No usarla para sustituir un levantamiento. |
| `registrar_recuperacion_del_bien_original()` (129) | Recuperar el original después de reposición según el flujo acordado, sin reabrir el préstamo y con MANTENIMIENTO. |
| `evaluar_sancion()` (174) | Nombre objetivo `reevaluar_sancion()`, con sanción activa existente. Conservar las restricciones de evaluación. |
| `aplicar_sancion_a_bien_prestado()` (183) | Nombre objetivo `evaluar_falta_en_detalle_prestamo()`. Evitar duplicar el registro inicial de pérdida y la evaluación de daño. |
| `regularizar_sancion()` (195) | Reutilizar los auxiliares de reparación, recuperación y reposición. Conservar sus condiciones e historial. |
| `procesar_sanciones_por_vencimiento()` (60) | Generar o cerrar sanciones cuando corresponda, sin repetir hechos ni anular por error una sanción válida. |

Corregir `registrar_sancion_por_retraso()` y las consultas de antecedentes para que una sanción histórica por otra causa no impida aplicar una sanción por un retraso nuevo. Mantener como máximo una sanción ACTIVA por detalle y evitar sancionar dos veces el mismo retraso histórico. Conservar la reevaluación cuando aparece un hecho nuevo compatible. No crear sanciones por cada integrante: se deriva el conjunto de afectados a partir del titular y los integrantes históricos. Aplicar la corrección de recepción propia de SER-PRE-02 y de recuperación de original de SER-REC-02 sin duplicar las reglas.

### SER-PRO-01. Sustituir ServicioAplicacionProcesador por una función

**Simplificación:** `servicios/control/servicio_procesador.py` contiene una clase sin atributos y un único método (línea 9) cuyo comportamiento no depende de `self`. Convertirlo en función en el mismo módulo; no introducir otro coordinador ni trasladar reglas de negocio al procesador.

Implementación equivalente a la actual, conservando los mensajes que identifican qué operación falló:

```python
import logging

registro = logging.getLogger(__name__)


def procesar_revision_de_vencimientos(operaciones) -> str:
    resultado = 'ok'
    for operacion in operaciones:
        try:
            operacion()
        except Exception:
            registro.exception(
                'Falló %s; se reintentará en el siguiente ciclo.',
                getattr(operacion, '__name__', 'la revisión de vencimientos'),
            )
            resultado = 'error'
    return resultado
```

Cambios en consumidores actuales:

- `app.py:25`: importar la función en vez de `ServicioAplicacionProcesador`.
- `app.py:152–177`: adaptar `procesar_vencimientos()` y `ejecutar_procesador()` para invocar la función directamente o recibirla como callable de prueba; dejar de instanciar la clase. Si se mantiene inyección, llamar `procesador(operaciones)` en lugar de `procesador.procesar_revision_de_vencimientos(operaciones)`.
- Adaptar `tests/unitarios/test_procesador.py` y las pruebas del procesador en `tests/integracion/test_cierre_mysql.py`, incluidos los mocks de adquisición del bloqueo. Comprobar los mismos resultados `'ok'` y `'error'`.
- Una vez retiradas todas las referencias, retirar la clase del UML durante la sincronización de diagramas. No eliminar el módulo de la función.

Conservar las cuatro revisiones existentes y su orden:

1. `ServicioAplicacionPrestamo.sincronizar_vencimientos()` (objetivo `procesar_prestamos_vencidos()`).
2. `ServicioAplicacionSancion.procesar_sanciones_por_vencimiento()`.
3. `ServicioAplicacionReserva.expirar_reservas_vencidas()`.
4. `ServicioAplicacionAmpliacionPrestamo.rechazar_solicitudes_improcedentes()`.

Conservar `GET_LOCK(SHA2(CONCAT(DATABASE(), ':vencimientos'), 256), 0)` en la sesión MySQL, su liberación al cerrar esa conexión, el intervalo de 30 segundos, el evento de detención, el tratamiento de fallos de conexión y el reintento. Un fallo de una revisión no debe impedir ejecutar las restantes. No cambiar la política de bloqueo ni introducir un nuevo estado persistido del procesador: el ZIP actual ya no utiliza un repositorio propio de procesador.

```mermaid
flowchart TD
 A[app.py: procesar_vencimientos] --> B{Bloqueo MySQL obtenido}
 B -->|No| H[Esperar siguiente ciclo]
 B -->|Sí| C[procesar_revision_de_vencimientos]
 C --> D[Préstamos vencidos]
 D --> E[Sanciones]
 E --> F[Reservas expiradas]
 F --> G[Solicitudes improcedentes]
 G --> I[Cerrar sesión que mantiene el bloqueo]
 I --> H
 H --> A
```

## 6. Reportes

**Archivo:** `servicios/reportes/servicio_reporte.py`.

Conservar `ServicioAplicacionReporte`, `consultar_reporte_filtrado()`, `consultar_historial_propio()` y `_consultar_y_construir_historial()`. La clase es pequeña y sus funciones tienen una responsabilidad concreta. `FiltroReporte` concentra las validaciones de filtros; que sea una dataclass no implica que sea redundante. Puede permanecer oculta en el UML sin eliminarla del código. No crear otro servicio para cada tipo de reporte.

Adaptar la construcción de historial cuando se aplique SER-PRE-02, de forma que las discrepancias y devoluciones rectificadas se muestren en el detalle correspondiente, con la información histórica original y la corrección posterior. Conservar filtros, autorización e historial propio. No exponer registros ajenos por cambiar la representación interna.

## 7. Orden recomendado de métodos y seguimiento rápido

El orden en Python debe facilitar la exposición y la búsqueda. Dejar `__init__()` primero; agrupar consultas relacionadas, operaciones públicas en orden funcional y métodos auxiliares al final. No modificar el contenido de un método solo por moverlo. Conservar los decoradores y evitar alterar el orden de definiciones que dependan unas de otras en el cuerpo de la clase. Los colaboradores públicos compartidos permanecen identificables y no se vuelven privados si se utilizan desde otros servicios.

| Servicio | Orden funcional recomendado |
|---|---|
| Persona | Consultar/buscar personas, consultar persona e historial, registrar, editar, desactivar; auxiliar de validación. |
| Cuenta | Consultar cuenta, comprobar existencia y proponer nombre; registrar cuenta e inicializar administrador, activar, editar, cambiar clave propia, restablecer; auxiliares. |
| Acceso | Autenticar, consultar cuenta activa, registrar sesión, validar sesión, cerrar sesión. |
| Recurso | Consultas de recursos, registro, edición, eliminación; consultas y gestión de categorías; auxiliares. |
| Bien material | Consultas de listado, detalle, disponibilidad e historial; registrar, editar, cambiar estado, eliminar; auxiliar. |
| Préstamo | Consultas de listado/resumen/ficha; registrar entrega, devolución, discrepancia, pérdida y rectificación; autorización propia, vencimientos; colaboradores compartidos. |
| Reserva | Consultar recursos, contar/listar/consultar reservas; registrar, preparar, entregar, cancelar, rechazar, expirar; revisión automática; auxiliares. |
| Ampliación | Consultar solicitudes, solicitar, previsualizar, ampliar, aprobar, rechazar, revisar improcedentes; auxiliares. |
| Política | Consultar políticas; registrar, editar, eliminar; consultar y guardar horario/plazos y límites; auxiliar de versionado. |
| Sanción | Consultar sanciones, evaluar falta, reevaluar, regularizar, recuperar original, levantar, anular, consultar/guardar configuración, procesar vencimientos; auxiliares. |
| Reporte | Consultar reporte e historial propio; auxiliar de construcción de historial. |

Usar la nomenclatura final de `guia_nombres_orden_y_seguimiento_revisada.md`, no reabrir todos los renombramientos anteriores. Conservar `registrar_perdida_bien_material`, `previsualizar_ampliacion_prestamo`, `registrar_recuperacion_del_bien_original`, `registrar_entrega_prestamo_en_transaccion` y `calcular_nuevo_plazo_de_devolucion`. Los nombres del dominio se mantienen completos. Los métodos retirados en esta propuesta no requieren un alias o una nueva fachada si todos los consumidores fueron adaptados.

| Caso de uso | Recorrido principal de búsqueda |
|---|---|
| Registrar persona | `registrar_persona` (controlador y servicio) → `_validar_y_guardar_persona` → `Persona.desde_diccionario` → `guardar_persona`. |
| Registrar recurso | `registrar_recurso` → `_validar_y_guardar_recurso` → `guardar_recurso` y, si procede, `guardar_bien_material`. |
| Registrar préstamo | `registrar_prestamo` → `registrar_entrega_prestamo_en_transaccion` → validación de entrega y plazos → `guardar_entrega_prestamo`. |
| Registrar devolución | `registrar_devolucion` → `DetallePrestamo.registrar_devolucion` → `guardar_devolucion` → operaciones de sanción → `Prestamo.calcular_estado` → `guardar_estado_prestamo`. |
| Entregar reserva | `entregar_reserva` → `_procesar_accion_reserva` → `_registrar_prestamo_de_reserva` → `registrar_entrega_prestamo_en_transaccion`. |
| Aprobar ampliación | `aprobar_solicitud_ampliacion` → `_validar_y_calcular_nuevo_plazo` → `DetallePrestamo.aplicar_ampliacion` → `guardar_ampliacion_detalle` y resolución. |
| Levantar sanción | `levantar_sancion` → `registrar_cierre_sancion` → `Sancion.cerrar` → `guardar_sancion`. |

Los recorridos identifican las operaciones centrales; no sustituyen las comprobaciones ni indican que todas las ramas sean idénticas. Para localizar cada llamada, usar Ctrl+Shift+F, Ctrl+Shift+O o F12 en VS Code. La coincidencia de nombres entre controlador y servicio facilita la búsqueda; el repositorio conserva el verbo `guardar` cuando su función es persistir.

## 8. Orden de implementación

| Etapa | Cambios | Prioridad |
|---|---|---|
| 1 | Aplicar las correcciones acordadas de sanciones, recepción propia, antecedentes históricos y recuperación posterior a reposición. Mantener las restricciones de levantamiento por rol. | Alta |
| 2 | Resolver el registro parcial de primer bien, discrepancias y rectificación histórica; corregir solicitud pendiente de bien perdido. | Alta |
| 3 | Si se aprueban, aplicar las nuevas reglas de desactivación de administradores y ampliaciones propias/pendientes, con controladores, servicios y pruebas juntos. | Alta |
| 4 | Consolidar consultas de ampliación, mover escrituras de limpieza al procesador y conservar revalidación. Corregir el contador de Inicio mediante la consulta de conteo del documento de controladores. | Media |
| 5 | Simplificar la devolución sin diccionarios mutados, construcción explícita de configuración y comprobaciones redundantes. | Media |
| 6 | Adaptar pruebas de cupo y retirar consulta de condiciones si queda sin consumidores; sustituir la clase del procesador por función. | Media |
| 7 | Si se acuerda, integrar CuentaAcceso y añadir control de versiones a configuraciones generales. | Según decisión |
| 8 | Aplicar renombramientos acordados, ordenar métodos, revisar referencias y documentar los cambios efectivos para el extendido. | Final |

No ejecutar todos los cambios en un solo commit. Separar las correcciones de comportamiento, la retirada de métodos y el orden/renombramiento. Antes de retirar una declaración, revisar imports, llamadas, contratos, endpoints, `url_for`, JavaScript y pruebas. No renombrar rutas Flask o códigos persistidos automáticamente.

## 9. Pruebas de aceptación

Ejecutar las pruebas existentes antes y después, y añadir o adaptar casos de prueba según los cambios efectivamente aplicados. Verificar los resultados mediante pruebas unitarias y de integración con MySQL; probar los formularios afectados en Flask.

| ID | Caso | Resultado esperado |
|---|---|---|
| S01 | Registrar y editar persona. | Las dos operaciones conservan las mismas validaciones. |
| S02 | Desactivar persona administradora como encargado, si se aprueba SER-PER-01. | Operación rechazada aun cuando exista otro administrador activo. |
| S03 | Desactivar al último administrador o la propia persona. | Rechazo y conservación de los datos y sesiones según las reglas existentes. |
| S04 | Edición concurrente de ficha institucional. | La versión obsoleta no sobrescribe la ficha. |
| S05 | Editar rol/estado o restablecer credenciales. | Se protegen administradores y se revocan las sesiones correspondientes. |
| S06 | Acceder con cuenta/persona inactiva, código pendiente o sesión vencida. | No se concede acceso indebido, con o sin CuentaAcceso. |
| S07 | Registrar recurso sin primer bien. | Registro válido si todos los campos del ejemplar están vacíos. |
| S08 | Registrar primer bien con datos pero sin código de inventario. | Error recuperable; no se descartan datos ni se registra parcialmente. |
| S09 | Falla el guardado del primer ejemplar. | Rollback del recurso y bien. |
| S10 | Recuperación manual de original perdido después de reposición. | Rechazo; solo flujo de recuperación acordado, con historial y MANTENIMIENTO. |
| S11 | Devolver varios bienes en un préstamo. | Se actualizan los detalles correctos; estado final calculado una vez con todos los detalles. |
| S12 | Seleccionar un detalle inválido o ya devuelto. | Operación rechazada sin guardados parciales. |
| S13 | Devolución tardía, daño atribuible y desgaste no atribuible. | Sanciones y regularizaciones corresponden al hecho real; no hay duplicaciones. |
| S14 | Recepción propia autorizada con daño. | No se decide responsabilidad propia; otro operador la evalúa. |
| S15 | Discrepancia en uno de varios detalles. | El evento solo corresponde al detalle afectado. |
| S16 | Rectificación de devolución. | Se conserva el registro original y se muestra la rectificación. |
| S17 | Cupo del titular e integrantes antes y después de una devolución o cancelación de reserva. | Mismos conteos y restricciones aunque se retire `consultar_condiciones_prestamo()`. |
| S18 | Preparación y entrega de reserva de varios bienes. | Un solo préstamo, estados coherentes, misma transacción, sin contabilizar dos veces la reserva origen. |
| S19 | Cancelar/rechazar/expirar una reserva. | Se liberan correctamente sus bienes y se conserva el historial. |
| S20 | Configuración de plazos incompleta o con unidad inválida. | Error de validación; no se sustituyen campos ausentes por defaults. |
| S21 | Consultar solicitudes pendientes y consultar historial por préstamo. | La consulta unificada devuelve el conjunto correcto sin ejecutar escrituras. |
| S22 | Solicitud que vence sin abrir la interfaz. | El procesador la rechaza con motivo y fecha correctos. |
| S23 | Aprobar una solicitud ya vencida mientras espera revisión. | Rechazo de la aprobación y ninguna ampliación. |
| S24 | Confirmar pérdida de bien con solicitud pendiente. | Rechazo automático del detalle afectado; no se modifica el resto. |
| S25 | Ampliación directa con solicitud pendiente, si se aprueba SER-AMP-04. | Se exige resolver la solicitud; no se concede un plazo directo contradictorio. |
| S26 | Titular con rol de gestión solicita ampliación y pretende aprobarla. | Puede solicitar; no puede aprobar su propia solicitud si se adopta SER-AMP-04. |
| S27 | Ampliación aprobada y segundo intento. | Solo una ampliación efectiva por detalle. |
| S28 | Editar una política aplicada a préstamos previos. | Los préstamos históricos mantienen la política aplicada. |
| S29 | Dos administradores guardan horario o límites simultáneamente, si se adopta SER-POL-02. | La versión obsoleta se rechaza. |
| S30 | Administrador levanta GRAVE regularizada antes del plazo. | LEVANTADA, con justificación, fecha, responsable e historial. |
| S31 | Encargado intenta levantar GRAVE o MUY_GRAVE. | Rechazo. |
| S32 | Cualquier operador intenta levantar sanción no regularizada o propia. | Rechazo. |
| S33 | Sanción histórica por otro hecho y retraso posterior. | Se considera el retraso nuevo sin duplicar sanciones por el mismo hecho. |
| S34 | Falla una de las cuatro revisiones del procesador. | Las restantes se ejecutan; resultado `error` y registro del fallo. |
| S35 | Dos instancias intentan procesar vencimientos a la vez. | Solo una obtiene el bloqueo; no se duplican transiciones. |
| S36 | Reporte de historial tras rectificar una devolución. | Muestra el hecho histórico, su corrección y el estado actual. |

Las pruebas S02, S25, S26 y S29 dependen de decisiones propuestas; no modificar las expectativas anteriores sin aprobar la regla correspondiente. Para sanciones, ejecutar también la matriz de aceptación específica del documento `ajustes_sanciones_y_levantamiento.md`.

## 10. Resultado esperado y límites

Mantener los servicios que representan responsabilidades reales, reducir código sin consumidores y eliminar intermediación innecesaria cuando se pueda demostrar su equivalencia. Conservar las cuatro capas, los cuatro contextos de negocio, los permisos y las garantías de persistencia. El código de devolución debe manejar un estado coherente del préstamo; las consultas de ampliación deben ser consultas; el procesador puede ser una función; los nombres deben seguir identificando las entidades del dominio.

**Estado:** documento de aplicación basado en la revisión anterior y la comprobación de las declaraciones y consumidores del ZIP de referencia. La revisión anterior reportó 24 pruebas unitarias correctas; ese resultado corresponde al código anterior a estos cambios. No se han aplicado modificaciones a Python, SQL ni UML ni se han ejecutado nuevas pruebas de regresión en esta consolidación. Las pruebas de MySQL y Flask quedan pendientes en un entorno con sus dependencias. No presentar las propuestas como cambios ya implementados.
