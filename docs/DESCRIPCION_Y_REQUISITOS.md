# 1. Descripción del sistema

El Sistema de Recursos permite gestionar el catálogo, el inventario y el préstamo de libros, equipos y otros materiales de la Escuela Profesional de Ciencia de la Computación de la Universidad Nacional de San Agustín de Arequipa. Reúne la información necesaria para conocer qué materiales existen, cuáles están disponibles, quiénes los tienen y cuándo deben devolverlos.

El catálogo organiza los recursos por categorías. Cada recurso representa un material o modelo, mientras que cada bien físico se registra como un bien material. Por ejemplo, un modelo de laptop constituye un recurso y cada laptop de ese modelo es un bien con código de inventario, identificador del sistema y estado propios.

El préstamo se registra cuando el encargado confirma la entrega física. Puede ser individual o grupal y realizarse directamente o desde una reserva preparada. Una reserva permite solicitar una o varias unidades para una fecha futura; su registro no significa que los bienes ya estén asignados ni entregados.

Cada bien prestado tiene una fecha límite y puede devolverse por separado o junto con otros bienes del mismo préstamo. El sistema permite gestionar ampliaciones, devoluciones parciales, sanciones y regularizaciones. También incluye la gestión de personas y cuentas, la configuración de las condiciones del servicio, el seguimiento del mantenimiento y la consulta de historiales y reportes.

# 2. Problema identificado

El proyecto aborda las dificultades de un proceso manual de préstamo de materiales. Cuando el inventario, las entregas y las devoluciones se registran de forma dispersa, resulta difícil comprobar la disponibilidad de un bien, identificar a su responsable y controlar los plazos.

Esta situación también dificulta atender reservas en orden, conocer los bienes pendientes de un préstamo grupal y reconstruir lo ocurrido ante una devolución tardía, un daño o una pérdida. La falta de información centralizada puede ocasionar asignaciones incompatibles y diferencias entre el inventario y los bienes efectivamente entregados.

Se requiere un sistema que relacione cada operación con las personas y los bienes involucrados, aplique las condiciones de préstamo y conserve los registros necesarios para su seguimiento.

# 3. Objetivos

## 3.1. Objetivo general

Gestionar el préstamo de recursos de la Escuela Profesional de Ciencia de la Computación mediante un sistema que controle la disponibilidad de los bienes, aplique las condiciones del servicio y permita seguir cada operación hasta su devolución o regularización.

## 3.2. Objetivos específicos

- Organizar el catálogo y mantener un inventario identificable de los bienes y sus estados.
- Registrar personas y cuentas con acceso según las responsabilidades de cada rol.
- Gestionar reservas, entregas individuales y grupales, devoluciones y ampliaciones.
- Aplicar políticas, límites y restricciones según el tipo de persona y la categoría del recurso.
- Dar seguimiento a sanciones, regularizaciones y movimientos de mantenimiento.
- Proporcionar historiales y reportes de las operaciones y sus responsables.

# 4. Actores y tipos de persona

El sistema tiene tres roles de acceso: administrador, encargado de préstamos y usuario. Cada cuenta tiene un solo rol. El rol determina las operaciones permitidas; el tipo de persona —estudiante, docente o administrativo— determina las políticas y los límites de préstamo aplicables.

Una persona puede estar registrada sin tener cuenta. Su ficha institucional y su cuenta se gestionan por separado. Los administradores y encargados también pueden utilizar recursos como solicitantes, sujetos a las condiciones del servicio y a las restricciones para intervenir en operaciones propias.

## 4.1. Administrador

Es responsable de la administración y configuración del sistema. Puede:

- Gestionar personas y sus datos institucionales, incluido el cambio justificado de tipo de persona.
- Crear y modificar cuentas, asignar roles, gestionar su estado y restablecer el acceso de usuarios y encargados mediante códigos de activación.
- Administrar categorías, recursos, bienes y movimientos de mantenimiento.
- Configurar políticas, límites de bienes, días y horas de atención y plazos de reserva y sanción.
- Gestionar préstamos, reservas, devoluciones y ampliaciones.
- Aplicar sanciones muy graves, levantar sanciones graves o muy graves regularizadas y anular sanciones por error, con justificación.
- Autorizar entregas o recepciones propias de otro operador y rectificar devoluciones cuando se cumplan las condiciones del caso.
- Consultar historiales y exportar reportes en CSV y PDF.

Estas atribuciones no permiten resolver ampliaciones ni sanciones de préstamos en los que participe como solicitante o participante.

## 4.2. Encargado de préstamos

Es responsable de la atención de los solicitantes y del seguimiento de los bienes entregados. Puede:

- Registrar, consultar y modificar personas, y desactivarlas dentro de las restricciones de protección de administradores.
- Consultar el catálogo y la información de los bienes necesaria para gestionar préstamos.
- Preparar y entregar reservas, así como cancelarlas, rechazarlas o expirarlas según su estado.
- Registrar préstamos individuales y grupales y recibir uno o varios bienes, dejando pendientes los restantes.
- Resolver solicitudes de ampliación o ampliar directamente un plazo cuando corresponda y no participe en el préstamo.
- Registrar discrepancias y pérdidas, evaluar daños y otras faltas y tramitar sus regularizaciones dentro de sus permisos.
- Levantar sanciones leves regularizadas con justificación y consultar reportes e historiales.

## 4.3. Usuario

Es la persona que accede al sistema para utilizar los recursos de la escuela. Puede:

- Activar su cuenta, iniciar y cerrar sesión y cambiar su contraseña.
- Buscar recursos y consultar su disponibilidad y condiciones de préstamo.
- Registrar reservas individuales o grupales y consultar o cancelar las reservas de las que sea solicitante, según su estado.
- Solicitar presencialmente la entrega de bienes al encargado.
- Consultar los préstamos en los que participe como solicitante o participante.
- Solicitar una ampliación de los bienes de un préstamo del que sea solicitante.
- Consultar y descargar su propio historial en CSV y PDF.

## 4.4. Tipos de persona

| Tipo | Características y condiciones |
| --- | --- |
| Estudiante | Se identifica mediante DNI y CUI. Debe tener matrícula vigente para reservar o recibir bienes en préstamo. |
| Docente | Se identifica mediante DNI y código docente y registra sus datos de pertenencia académica. Se le aplican las políticas y límites definidos para docentes. |
| Administrativo | Se identifica mediante DNI y código de empleado y registra su área de trabajo. Se le aplican las políticas y límites definidos para administrativos. |

Para registrar reservas o recibir nuevas entregas, la persona debe estar activa y cumplir las condiciones del servicio. En las operaciones grupales también se comprueba la elegibilidad de los participantes.

# 5. Requisitos funcionales

Se conservan los códigos RF01 a RF30 para mantener sus referencias. RF31 a RF33 explicitan operaciones adicionales que ya forman parte del sistema.

## 5.1. Acceso, personas y cuentas

| Código | Requisito |
| --- | --- |
| **RF01** | Permitir iniciar y cerrar sesión y cambiar la contraseña. Exigir el cambio de contraseña cuando la cuenta lo requiera, controlar la expiración de la sesión e invalidar el acceso cuando cambien las credenciales, el rol o los estados que lo habilitan. |
| **RF02** | Permitir al administrador y al encargado registrar, consultar, modificar y desactivar personas. Reservar al administrador el cambio justificado de tipo de persona y la desactivación de personas con cuenta administradora. Impedir la desactivación propia y proteger la existencia de un administrador habilitado. |
| **RF03** | Registrar el DNI, los nombres, los apellidos, el correo y los datos institucionales del tipo de persona correspondiente. Validar formatos y unicidad de identificadores y conservar las referencias históricas al modificar el DNI. |
| **RF04** | Permitir al administrador crear y gestionar una cuenta por persona. Utilizar un código de activación de un solo uso para establecer la contraseña inicial y permitir el restablecimiento justificado del acceso de cuentas de usuario y encargado. |
| **RF05** | Permitir al administrador asignar a cada cuenta uno de los roles fijos: usuario, encargado de préstamos o administrador, respetando las restricciones de protección de administradores. |
| **RF06** | Aplicar los permisos predefinidos de cada rol y permitir al administrador consultar su matriz de permisos. |

## 5.2. Catálogo e inventario

| Código | Requisito |
| --- | --- |
| **RF07** | Permitir al administrador registrar, consultar y modificar categorías y eliminarlas cuando sus relaciones lo permitan. |
| **RF08** | Permitir al administrador registrar, consultar y modificar recursos, asociarlos a una categoría y registrar su marca, modelo y descripción cuando corresponda. |
| **RF09** | Registrar cada bien bajo un recurso con un código de inventario único y un identificador único generado por el sistema. Permitir registrar serie, ubicación, fecha de adquisición y descripción. Impedir la repetición de una serie para la misma marca y modelo. |
| **RF10** | Permitir consultar el catálogo y la disponibilidad de sus recursos. Mostrar al personal autorizado la información de inventario necesaria para sus operaciones. |
| **RF11** | Controlar las transiciones entre los estados disponible, prestado, reservado, dañado, en mantenimiento y perdido. Asignar los estados prestado y reservado mediante los flujos de entrega y preparación de reservas. |
| **RF12** | Conservar y permitir consultar los movimientos de cada bien, con fecha, estados, responsable y observación cuando correspondan. |

## 5.3. Préstamos, reservas y ampliaciones

| Código | Requisito |
| --- | --- |
| **RF13** | Registrar el préstamo al confirmar la entrega física dentro del horario de atención, identificando al solicitante, al encargado y a los bienes entregados. Permitir la entrega directa o desde una reserva preparada. |
| **RF14** | Comprobar la disponibilidad y prioridad de los bienes antes de entregarlos. Impedir dos préstamos pendientes del mismo bien y exigir que los bienes asignados a una reserva pertenezcan a los recursos solicitados. Permitir el uso externo solo si las políticas de todos los bienes lo autorizan. |
| **RF15** | Calcular una fecha límite por bien según la política aplicada y el calendario de atención. Limitar los préstamos por horas al cierre de atención y ajustar los plazos por días al siguiente día de atención cuando corresponda. |
| **RF16** | Registrar préstamos individuales y grupales. Identificar al solicitante y a los demás participantes sin duplicarlos y comprobar su elegibilidad y cupo. Cada bien pendiente ocupa una unidad de cupo para cada participante. |
| **RF17** | Registrar la devolución de uno o varios bienes, indicando fecha, receptor, condición y observaciones. Solicitar la evaluación del daño cuando corresponda y mantener pendientes los bienes no recibidos. |
| **RF18** | Actualizar el estado del préstamo y de sus bienes según las entregas, devoluciones, vencimientos y regularizaciones. Distinguir préstamos activos, vencidos, parcialmente devueltos, devueltos y regularizados por reposición. |
| **RF19** | Permitir reservas individuales o grupales de una o varias unidades para una fecha futura. Gestionar su preparación y entrega según el orden de atención, los plazos y su estado. Permitir al solicitante cancelar su reserva y al personal autorizado cancelarla, rechazarla o expirarla cuando corresponda, liberando los bienes preparados. Asociar cada préstamo generado a una sola reserva. |
| **RF20** | Permitir al solicitante solicitar una ampliación por bien y a un operador autorizado ajeno al préstamo aprobarla, rechazarla o conceder una ampliación directa. Admitir una sola ampliación por detalle, dentro de los límites de su política y horario. Impedirla si el bien está vencido, devuelto, regularizado o perdido. Si existe una solicitud pendiente, exigir su resolución antes de una ampliación directa. |

## 5.4. Sanciones, seguimiento y condiciones del servicio

| Código | Requisito |
| --- | --- |
| **RF21** | Registrar y evaluar hechos asociados a un bien prestado por retraso, daño, pérdida, salida no autorizada o falta de custodia. Distinguir un daño atribuible al usuario de uno no atribuible o pendiente de determinación. |
| **RF22** | Gestionar sanciones leves, graves y muy graves. Aplicar la leve por retraso y reservar la aplicación de muy graves al administrador. Marcar una leve o grave como cumplida cuando termine su plazo y esté regularizada. Permitir levantar una leve regularizada con justificación y reservar al administrador el levantamiento de graves y muy graves regularizadas, incluso antes del vencimiento de una grave. Permitir al administrador anular sanciones por error con motivo registrado. Impedir resolver sanciones de un préstamo en el que participe el operador. |
| **RF23** | Permitir al administrador configurar políticas por tipo de persona y categoría, con plazo en horas o días y permiso de salida. Configurar días y horas de atención, límites de bienes, plazos de espera y retiro de reservas y plazos de sanción. |
| **RF24** | Conservar historiales de préstamos, reservas, ampliaciones, bienes y sanciones y los cambios de configuración de sanciones. En el historial administrativo por persona, identificar su intervención como solicitante, participante, operadora o persona afectada. Distinguir los estados registrados en cada evento del estado actual consultado y las obligaciones personales de las gestiones administrativas. |
| **RF25** | Revisar periódicamente los vencimientos mientras el sistema esté en ejecución. Actualizar préstamos y reservas, aplicar las sanciones por retraso que correspondan, comprobar el cumplimiento de sanciones y rechazar solicitudes de ampliación improcedentes. Mostrar alertas de posible pérdida o falta de custodia para evaluación del personal. |
| **RF26** | Permitir buscar y filtrar préstamos por su estado y localizar aquellos con bienes pendientes o perdidos. Restringir la consulta del usuario a los préstamos en los que sea solicitante o participante. |
| **RF27** | Mostrar en Inicio los indicadores y accesos correspondientes al rol, incluidos préstamos pendientes, préstamos vencidos, bienes disponibles y solicitudes pendientes cuando proceda. |
| **RF28** | Permitir al administrador y al encargado consultar reportes filtrados e historiales por persona o bien y exportarlos en CSV y PDF. Presentar primero la cronología e incluir las solicitudes de ampliación y sus resoluciones. Permitir al usuario consultar y descargar «Mi historial de préstamos» mediante su identidad autenticada, limitado a los préstamos en los que sea solicitante o participante. Identificar la unidad de conteo de cada reporte y distinguir los préstamos de sus bienes o detalles. |
| **RF29** | Comprobar que los solicitantes estén activos y los estudiantes tengan matrícula vigente. Rechazar nuevas reservas y entregas ante sanciones activas, bienes vencidos pendientes o cupo insuficiente. Considerar las reservas activas en el cupo y comprobar las restricciones de todos los participantes de una operación grupal. Permitir la recepción de bienes aunque existan restricciones para nuevos préstamos. |
| **RF30** | Registrar la regularización mediante devolución, recuperación, reparación, reposición o verificación, según la causa de la sanción. Para una reposición, registrar un bien equivalente con identificación propia, cerrar el pendiente por reposición y conservar el historial del original. Si el original se recupera después, registrar su revisión sin eliminar el reemplazo. |

La configuración inicial establece 14 días para sanciones leves, 180 días para graves y 7 días adicionales para revisar una posible pérdida. Cada sanción conserva la configuración aplicada. Las sanciones muy graves no tienen vencimiento automático. En un préstamo grupal, una sanción activa restringe a todos sus participantes.

## 5.5. Mantenimiento y correcciones de operaciones

| Código | Requisito |
| --- | --- |
| **RF31** | Permitir al administrador registrar el envío de un bien a mantenimiento y su recepción, indicando responsable, destinatario, observaciones y resultado. Impedir su entrega en préstamo mientras permanezca en mantenimiento. |
| **RF32** | Permitir registrar discrepancias durante la recepción. Reservar al administrador ajeno al préstamo la rectificación justificada de una devolución cuando el historial identifique la recepción y no existan movimientos posteriores, otra entrega pendiente o sanciones que impidan la operación. Conservar el registro original y la corrección. |
| **RF33** | Exigir autorización de otro administrador para que un operador registre una entrega o recepción de un préstamo en el que participe. Limitar la autorización a la operación correspondiente, a un solo uso y a 24 horas de vigencia. Esta autorización no habilita resolver ampliaciones ni sanciones propias. |

# 6. Requisitos no funcionales

| Código | Tipo | Requisito |
| --- | --- | --- |
| **RNF01** | Seguridad | Almacenar las contraseñas mediante hashes, proteger las operaciones de modificación con tokens CSRF y evitar la recuperación de contraseñas o códigos sensibles en formularios fallidos. |
| **RNF02** | Control de acceso | Comprobar en el servidor los permisos y el alcance de cada operación, incluidos los datos propios y las restricciones por participación en un préstamo. Aplicar la protección aunque se acceda directamente a una ruta. |
| **RNF03** | Integridad | Ejecutar conjuntamente las escrituras de cada operación mediante transacciones. Utilizar restricciones y controles de concurrencia para evitar entregas duplicadas, asignaciones incompatibles y cambios basados en información desactualizada. |
| **RNF04** | Rendimiento | Establecer como objetivo que las consultas habituales respondan en un máximo de 3 segundos. Su cumplimiento queda pendiente de medición con volumen de datos, concurrencia y equipo de referencia definidos. |
| **RNF05** | Usabilidad | Presentar campos, filtros y mensajes comprensibles. Ante errores, conservar los datos no sensibles del formulario utilizado y facilitar su corrección sin modificar otros formularios de la pantalla. |
| **RNF06** | Persistencia | Almacenar los datos y sus relaciones en MySQL 8.0.16 o superior, con claves, índices y restricciones compatibles con el esquema de instalación. Conservar los hechos relevantes en los historiales correspondientes. |
| **RNF07** | Mantenibilidad | Organizar el código en presentación, servicios de aplicación, dominio y repositorios. Separar las reglas del negocio, la atención de peticiones y la persistencia y acompañar los cambios de reglas con pruebas pertinentes. |
| **RNF08** | Respaldo | Contemplar copias periódicas de la base de datos y comprobar su restauración mediante herramientas de MySQL. Su programación, ejecución y custodia son responsabilidades de operación; el sistema no incorpora un servicio automático de copias de seguridad. |
| **RNF09** | Validación | Validar en el servidor los datos obligatorios, formatos, fechas, estados y transiciones antes de guardar. Las comprobaciones de la interfaz complementan estas validaciones. |
| **RNF10** | Trazabilidad | Registrar las operaciones relevantes con fecha, referencia, estados y responsable cuando corresponda. Conservar los datos originales de operaciones rectificadas y evitar atribuir estados históricos o responsables que no estén registrados. |

# 7. Políticas y reglas del sistema

Las políticas configurables permiten adaptar las condiciones del servicio desde la aplicación. Las reglas de negocio establecen las condiciones que deben cumplir las operaciones y permanecen vigentes para todos los roles. Los parámetros técnicos corresponden al funcionamiento de la aplicación y no se editan en los formularios de políticas.

## 7.1. Políticas configurables por el administrador

| Política | Configuración y alcance |
| --- | --- |
| Plazo de préstamo | Se define por tipo de persona y categoría de recurso. Admite horas o días y se utiliza para calcular la fecha límite de cada bien entregado. Debe existir una política vigente para la combinación aplicable. |
| Permiso de salida | Cada política indica si permite retirar los bienes de la institución. Un préstamo para uso externo debe estar autorizado por las políticas de todos los bienes seleccionados. |
| Límite de bienes | Se establece un máximo por tipo de persona. El cupo ocupado considera los bienes pendientes y las unidades de reservas activas. La falta de un límite configurado impide autorizar nuevas operaciones; no significa cupo ilimitado. |
| Calendario de atención | Se seleccionan los días de atención y las horas de apertura y cierre. Debe existir al menos un día habilitado y la apertura debe ser anterior al cierre. El horario se utiliza para validar entregas y calcular plazos. |
| Plazo de espera de reserva | Determina el vencimiento de una reserva en espera, contado desde la fecha requerida. Admite horas o días. La configuración inicial de demostración utiliza 2 días. |
| Plazo de retiro de reserva | Determina cuánto tiempo se conserva una reserva preparada. Se cuenta desde la preparación o desde la fecha requerida, la que sea posterior. Admite horas o días. La configuración inicial de demostración utiliza 24 horas. |
| Duración de sanción leve | Define el periodo de una sanción leve. El valor inicial es 14 días. |
| Duración de sanción grave | Define el periodo de una sanción grave. El valor inicial es 180 días. |
| Espera adicional para revisar una posible pérdida | Se suma al periodo leve para determinar la fecha de revisión de una posible pérdida. El valor inicial es 7 días. El vencimiento de esta espera genera una alerta para evaluar el caso; no confirma automáticamente una pérdida. |

Los plazos de reserva admiten de 1 a 720 horas o de 1 a 30 días. Los periodos leve y grave admiten de 1 a 3650 días y la espera adicional por posible pérdida, de 1 a 365 días. Estos límites de validación no son opciones de configuración adicionales.

La instalación con `schema.sql` requiere completar la configuración antes de operar. Los valores de demostración de `datos_prueba.sql` son datos iniciales y pueden modificarse mediante las opciones habilitadas al administrador.

### Conservación de las condiciones aplicadas

Al editar una política de préstamo, el sistema conserva la versión anterior y registra una nueva versión vigente. Cada detalle de préstamo mantiene la referencia a la política con la que se entregó el bien. El cambio no recalcula automáticamente las fechas límite ya registradas.

Cada sanción conserva los plazos de configuración aplicados a su registro. Cambiar los valores generales no modifica las sanciones existentes. Una reevaluación utiliza la configuración conservada en la sanción y las reglas correspondientes al cambio de gravedad.

## 7.2. Reglas de personas, cuentas y acceso

- **Separación entre persona y cuenta:** la persona conserva sus datos institucionales y puede existir sin acceso a la aplicación. Solo se permite una cuenta por persona.
- **Roles fijos:** usuario, encargado de préstamos y administrador tienen permisos predefinidos. El administrador asigna roles, pero no crea roles ni modifica su matriz desde la interfaz.
- **Tipo institucional independiente del rol:** estudiante, docente y administrativo determinan las condiciones del préstamo. Tener un rol de administrador o encargado no elimina las restricciones como solicitante.
- **Elegibilidad:** la persona debe estar activa y, si es estudiante, tener matrícula vigente para nuevas reservas y entregas. Las restricciones para nuevos préstamos no impiden registrar una devolución.
- **Protección de administradores:** se impide deshabilitar la propia cuenta o persona y dejar el sistema sin un administrador habilitado. Solo el administrador puede cambiar el tipo de persona o desactivar una persona con cuenta administradora.
- **Cambio de identificación:** modificar un DNI debe conservar las asociaciones con cuentas, préstamos, participantes e historiales. Cambiar el tipo institucional requiere un motivo y no puede combinarse con un cambio de DNI en la misma operación.
- **Activación de cuentas:** el acceso inicial y el restablecimiento habilitado utilizan códigos de un solo uso con vigencia de 24 horas. El usuario establece su contraseña al activar el acceso. El restablecimiento administrativo se aplica a usuarios y encargados.

## 7.3. Reglas del catálogo y los bienes

- **Recurso y bien:** el recurso pertenece al catálogo; el bien material representa una unidad física. Las reservas solicitan unidades de recursos y la preparación asigna bienes concretos.
- **Identificación:** cada bien tiene un identificador interno de base de datos, un código institucional de inventario y un identificador único del sistema. La serie del fabricante se registra cuando existe y no puede repetirse dentro de la misma marca y modelo.
- **Disponibilidad:** un bien prestado, reservado, dañado, en mantenimiento o perdido no se trata como disponible para una entrega directa.
- **Estado e historial:** las entregas, reservas, devoluciones y movimientos de mantenimiento deben actualizar el inventario y conservar su movimiento de historial dentro de la misma operación.
- **Mantenimiento:** el envío parte de un bien disponible o dañado y registra a quién se entrega. La recepción indica si queda disponible o dañado. El mantenimiento no elimina la identidad ni el historial del bien.
- **Conservación de referencias:** las eliminaciones deben respetar las relaciones existentes. No se elimina información relacionada solo para liberar una categoría, un recurso o un bien.

## 7.4. Reglas de préstamos y reservas

- **Entrega efectiva:** la existencia de una reserva no constituye un préstamo. Este se registra al confirmar la entrega física dentro del horario de atención.
- **Un pendiente por bien:** un bien no puede tener dos detalles pendientes de devolución o regularización. Un bien perdido continúa pendiente hasta que se devuelva o se cierre por reposición.
- **Política por bien:** el plazo corresponde a la política aplicable al solicitante y a la categoría de cada bien. Los préstamos por horas no superan el cierre del día; los plazos por días se ajustan al siguiente día de atención cuando corresponda.
- **Responsabilidad grupal:** el solicitante y los demás participantes deben ser personas distintas y elegibles. Cada unidad pendiente o reservada ocupa cupo para cada participante del grupo. Las sanciones activas afectan a todos los participantes del préstamo asociado.
- **Control del cupo:** una entrega desde reserva considera su origen para no contar dos veces las mismas unidades. Se comprueban los pendientes y reservas de cada participante antes de confirmar la operación.
- **Anticipación de reservas:** la fecha requerida debe ser futura, estar dentro del horario de atención y tener como máximo 7 días de anticipación. Este máximo está fijado en las reglas y no se edita desde Políticas.
- **Orden de atención:** la preparación y las entregas directas respetan la prioridad de las reservas aplicables al recurso. Registrar una reserva no garantiza que ya exista un bien apartado.
- **Preparación y entrega completas:** una reserva de varios bienes se prepara y entrega como conjunto. Cada bien asignado debe pertenecer al recurso solicitado. Una reserva atendida se vincula al préstamo generado y ese préstamo no puede atender otra reserva.
- **Atención anticipada:** se permite preparar y entregar una reserva antes de la fecha requerida cuando cumple las validaciones de atención y prioridad. El plazo de préstamo se calcula desde la entrega efectiva.
- **Cierre sin entrega:** cancelar, rechazar o expirar una reserva libera los bienes que estuvieran preparados. La reserva permanece registrada para su consulta e historial.
- **Devoluciones parciales:** se puede recibir uno o varios bienes sin cerrar los pendientes restantes. La condición física recibida y el estado del préstamo son datos diferentes.

## 7.5. Reglas de ampliación y operaciones propias

- **Solicitud del solicitante:** solo el solicitante solicita una ampliación, incluso si su cuenta tiene rol de encargado o administrador. Un participante no solicitante no presenta la solicitud en su lugar.
- **Resolución por otro operador:** ningún participante del préstamo puede conceder la ampliación directa ni aprobar o rechazar su solicitud, cualquiera sea su rol.
- **Una ampliación por detalle:** cada bien admite una sola ampliación en el préstamo. El tiempo adicional no puede superar otro periodo de su política y debe respetar el calendario de atención.
- **Vigencia del plazo:** el bien debe seguir prestado, no vencido y pendiente. Presentar la solicitud no modifica la fecha límite ni suspende sus efectos.
- **Solicitud pendiente:** una ampliación directa no puede competir con una solicitud pendiente del mismo detalle. El operador debe aprobar o rechazar la solicitud.
- **Condiciones de aprobación:** se vuelven a comprobar las restricciones de los participantes y la existencia de reservas que necesiten el recurso sin otro bien disponible.
- **Solicitud improcedente:** si el bien vence, se devuelve, se regulariza, se declara perdido o ya fue ampliado, la solicitud pendiente se rechaza con el motivo correspondiente.
- **Entrega o recepción propia:** un operador que participa en el préstamo necesita autorización de otro administrador para registrar su entrega o recepción. La autorización vale para una operación, tiene un solo uso y vence a las 24 horas. En una recepción propia de un bien dañado, la atribución del daño queda pendiente de otro operador.
- **Alcance de la autorización:** una autorización para entregar o recibir no habilita resolver ampliaciones, sanciones ni rectificaciones del propio préstamo.

## 7.6. Reglas de sanciones y regularización

| Situación | Tratamiento establecido |
| --- | --- |
| Retraso | Se aplica una sanción leve cuando corresponde al detalle vencido, sin duplicar el mismo hecho ni reiniciar su periodo. |
| Daño | Se distingue entre atribuible, no atribuible y pendiente de determinación. El daño atribuible puede generar o reevaluar una sanción; el desgaste o daño no atribuible no se sanciona como responsabilidad del usuario. |
| Pérdida o falta de custodia | Requiere evaluación y confirmación del personal autorizado. Una alerta por vencimiento no equivale a pérdida confirmada. |
| Reevaluación | Se conserva el registro de la sanción. No se permite reducir su gravedad ni reiniciar el plazo por volver a registrar el mismo hecho. La recepción dañada de un caso ya grave o muy grave conserva su gravedad y periodo según las reglas de recepción. |
| Sanción leve o grave cumplida | Requiere regularización y vencimiento del periodo. El cumplimiento se comprueba mediante el procesamiento automático. |
| Sanción muy grave | Solo la aplica el administrador y no tiene fecha de vencimiento automático. Su levantamiento requiere regularización y justificación del administrador. |
| Levantamiento | Una leve regularizada puede levantarla el personal autorizado con justificación. Una grave o muy grave regularizada solo puede levantarla el administrador; una grave puede levantarse antes de completar su periodo. |
| Anulación por error | Solo la realiza el administrador, con motivo. No exige regularización ni cumplimiento del periodo, pues corrige la aplicación de la sanción. |
| Regularización | La forma aceptada depende de la causa: devolución, recuperación, reparación, reposición o verificación. Registrar la regularización no equivale por sí solo a levantar o cumplir la sanción. |
| Reposición | Se registra un bien equivalente con identidad propia y se cierra el pendiente por reposición. No se registra una devolución física del original. |
| Recuperación del original repuesto | Se conserva el reemplazo y se registra la recuperación del original para revisión mediante mantenimiento. |

El operador que participa en el préstamo no puede resolver su sanción. La posibilidad de registrar una entrega o devolución propia con autorización no elimina esta restricción.

## 7.7. Seguridad y parámetros técnicos

Estos valores forman parte de la implementación actual y no de la configuración de políticas del administrador:

| Parámetro o decisión | Implementación actual |
| --- | --- |
| Contraseñas | Se admiten de 12 a 256 caracteres al establecerlas. Se almacenan mediante hashes y no se muestran ni recuperan como texto. |
| Vigencia de sesión | Máximo de 30 minutos sin actividad y 8 horas de duración total. La sesión debe seguir habilitada en el servidor. |
| Intentos de acceso | Se limitan los intentos fallidos por nombre de usuario y por origen: 5 y 20, respectivamente, dentro de una ventana de 15 minutos, con bloqueo de 15 minutos. El contador reside en memoria del proceso y se reinicia al reiniciar la aplicación. |
| Protección de peticiones | Se comprueban sesión, permisos y tokens CSRF en el servidor. Las respuestas privadas llevan indicaciones para impedir su almacenamiento en caché. |
| Fechas | Las operaciones toman la hora de MySQL en UTC. Las fechas introducidas y mostradas al usuario se interpretan en la zona de Lima cuando corresponde. |
| Revisión automática | Se ejecuta cada 30 segundos mientras la aplicación está activa. Un bloqueo de MySQL evita que dos procesadores revisen simultáneamente la misma base. Si una operación falla, se registra el error y las demás pueden continuar. |
| Exportación CSV | Se neutralizan valores que podrían interpretarse como fórmulas en una hoja de cálculo. Se conservan nombres internos de columnas para su procesamiento y se utiliza el catálogo compartido para definirlas. |

La conexión MySQL, el puerto web, la clave de sesión y los dominios de correo utilizados para proponer nombres de usuario se configuran en el entorno de ejecución. Son parámetros de despliegue y se describen en la [guía de instalación](GUIA_INSTALACION.md).

# 8. Implementación: capas y módulos

## 8.1. Organización general

La aplicación está implementada en Python con Flask, plantillas HTML y JavaScript para la interacción del navegador, y MySQL para la persistencia. Se ejecuta como una aplicación modular en un mismo proceso, acompañada por un hilo de revisión de vencimientos. Los módulos no son servicios independientes desplegados por separado.

El código se organiza en cuatro capas y cuatro contextos de negocio: personas y usuarios, recursos, préstamos y control. Reportes e historial ofrecen consultas que reúnen información de esos contextos. La separación busca mantener las reglas del negocio comprensibles y evitar que los controladores o las consultas SQL decidan por sí solos las condiciones de una operación.

## 8.2. Capas de la aplicación

| Capa | Ubicación | Responsabilidad y ejemplos |
| --- | --- | --- |
| Presentación | `SistemaRecursos/presentacion/` | Recibe peticiones HTTP, verifica el acceso a rutas, interpreta los formularios y muestra resultados o errores. Incluye controladores Flask, plantillas, estilos, JavaScript y generación de CSV y PDF. Por ejemplo, `ControladorPrestamo` recibe el formulario de entrega y llama al servicio correspondiente. |
| Servicios de aplicación | `SistemaRecursos/servicios/` | Ejecuta los casos de uso: identifica al operador, comprueba sus permisos, obtiene información, solicita las validaciones del dominio y coordina las escrituras dentro de una transacción. Por ejemplo, `ServicioAplicacionPrestamo` organiza una entrega o devolución y `ServicioAplicacionReserva` coordina la preparación y atención de reservas. |
| Dominio | `SistemaRecursos/dominio/` | Representa los conceptos y reglas del negocio mediante entidades, objetos de datos, enumeraciones y funciones de validación. Incluye `Prestamo`, `DetallePrestamo`, `Reserva`, `SolicitudAmpliacion`, `Sancion`, `Persona`, `BienMaterial` y `PoliticaPrestamo`. Declara contratos de persistencia y no depende de Flask ni ejecuta SQL. |
| Repositorios | `SistemaRecursos/repositorio/` | Implementa los contratos de acceso a datos con MySQL. Consulta y guarda registros, obtiene identificadores, aplica bloqueos y comprueba el resultado de las escrituras. Incluye repositorios para personas, cuentas, bienes, préstamos, reservas, sanciones y reportes, además de la conexión y las operaciones SQL compartidas. |

El recorrido habitual parte del controlador, continúa en un servicio que utiliza las reglas del dominio y termina en las operaciones de los repositorios. Los servicios reciben repositorios mediante sus constructores. Los contratos expresan qué operaciones de persistencia necesitan sin incorporar las consultas SQL al caso de uso. En reportes, el contrato de consulta se encuentra en `servicios/reportes/contratos.py`.

```mermaid
flowchart LR
    U[Usuario en el navegador] --> P[Presentación: rutas y formularios]
    P --> S[Servicios: casos de uso]
    S --> D[Dominio: entidades y reglas]
    S --> R[Repositorios: consultas y escrituras]
    R --> B[(MySQL)]
```

Las entidades no sustituyen todos los resultados de consulta. Los listados y reportes utilizan también diccionarios y proyecciones con los campos necesarios para mostrarlos. La devolución trabaja con el préstamo y sus detalles; una tabla de reporte puede reunir nombres, códigos y estados de varias tablas sin crear una nueva entidad de negocio.

## 8.3. Contextos y módulos implementados

| Contexto o módulo | Componentes principales | Función dentro del sistema |
| --- | --- | --- |
| Personas y usuarios | `dominio/gestion_personas_usuarios/`, `servicios/personas_usuarios/`, repositorios y controladores correspondientes | Gestiona fichas institucionales, tipos de persona, cuentas, roles, activación, autenticación y sesiones. Separa la identidad institucional de la habilitación para acceder a la aplicación. |
| Recursos | `dominio/gestion_recursos/`, `servicios/recursos/`, repositorios y controladores correspondientes | Organiza categorías y catálogo, identifica cada bien, controla sus estados y registra mantenimiento. Las escrituras comunes de estado e historial de inventario se concentran en el repositorio de bienes. |
| Préstamos | `dominio/gestion_prestamos/`, `servicios/prestamos/`, repositorios y controladores correspondientes | Gestiona entregas directas y desde reserva, participantes, cupo, plazos por bien, devoluciones y ampliaciones. Mantiene servicios separados para préstamos, reservas y solicitudes de ampliación. |
| Control | `dominio/gestion_control/`, `servicios/control/`, repositorios y controladores correspondientes | Define políticas, horario, límites y configuración de plazos; gestiona sanciones y su regularización. Se coordina con préstamos y recursos para evaluar el hecho y actualizar los pendientes o bienes relacionados. |
| Reportes e historial | `servicios/reportes/`, `repositorio/reportes/`, `presentacion/reportes/` y vistas correspondientes | Prepara filtros, consulta información de los contextos y construye cronologías. El catálogo define las columnas y sus etiquetas; la presentación genera tablas, gráficos, CSV y PDF a partir de los resultados. |
| Componentes compartidos | `dominio/compartido/`, `repositorio/base_datos/`, `presentacion/seguridad.py` y `presentacion/formularios.py` | Reúne validaciones comunes, errores de aplicación, soporte de transacciones, protección HTTP y recuperación de formularios. Evita repetir estos mecanismos en cada módulo. |

## 8.4. Ejemplo de colaboración: entrega de un préstamo

1. El controlador recibe los bienes, el solicitante, los participantes y las condiciones de entrega. Los mecanismos de seguridad comprueban la sesión, el permiso de la ruta y el token CSRF.
2. El servicio construye una `SolicitudPrestamo` y abre una transacción. Consulta los datos necesarios y vuelve a comprobar al operador y las condiciones que deben mantenerse al guardar.
3. El dominio valida la elegibilidad, el cupo, las restricciones, la disponibilidad y las políticas. Calcula el plazo de cada bien y genera el plan de entrega. Si el operador participa en el préstamo, el servicio comprueba la autorización requerida.
4. El servicio construye la entidad `Prestamo`, con sus `DetallePrestamo` y `ParticipantePrestamo`, y la envía al repositorio para persistirla.
5. El repositorio inserta la cabecera, los detalles y los participantes. Actualiza los bienes desde el estado esperado y registra el historial. Si la entrega procede de una reserva, su cierre forma parte de la misma transacción.
6. La operación se confirma si todas las escrituras terminan correctamente. Ante un error, se revierten los cambios de la transacción y la presentación muestra el problema; cuando corresponde, recupera los datos no sensibles del formulario.

En las devoluciones se sigue una coordinación equivalente: se consulta el préstamo con bloqueo, se actualizan sus detalles, se guardan los movimientos del inventario, se aplican o regularizan las sanciones correspondientes y se calcula el nuevo estado del préstamo.

## 8.5. Persistencia, concurrencia y trazabilidad

Los repositorios relacionados con una operación comparten la conexión y el cursor de su transacción. Esto permite confirmar o revertir en conjunto el préstamo, sus detalles, los estados del inventario y el historial. Los cambios de estado comprueban el estado anterior esperado para detectar que otro proceso haya modificado el bien.

El esquema añade restricciones de integridad: identificadores únicos de bienes, un único detalle pendiente por bien, correspondencia entre recurso y bien reservado, una reserva por préstamo generado y coherencia básica de los estados de sanción. Las validaciones de permisos y participación permanecen en los servicios.

En formularios de edición que lo requieren se comprueba una versión del registro para evitar sobrescribir cambios recientes. Los bloqueos de las operaciones críticas y estas comprobaciones se complementan con las restricciones de MySQL.

El historial conserva los hechos de las operaciones. Las devoluciones incorporan datos estructurados para identificar el préstamo, el detalle y la fecha de recepción; las rectificaciones preservan el registro original. Los reportes distinguen ese hecho histórico del estado actual del préstamo o del bien.

## 8.6. Arranque, revisión automática y verificación

`run.ps1` prepara el entorno virtual cuando es necesario, instala dependencias y respeta la configuración de conexión del entorno. `app.py` construye los repositorios y servicios, registra los controladores, configura la seguridad e inicia el servidor y el procesador de vencimientos. Al cerrar el sistema, solicita la finalización del procesador.

La revisión automática coordina préstamos vencidos, sanciones, reservas y solicitudes de ampliación improcedentes. Utiliza un bloqueo por base de datos para evitar revisiones simultáneas y registra los errores. Este procesamiento depende de que la aplicación esté en ejecución.

`sql/schema.sql` define la instalación nueva sin datos de demostración y `sql/datos_prueba.sql` incluye el mismo esquema con datos de demostración. Ambos declaran `solicitud_ampliacion.id_prestamo` como obligatorio y relacionado con `prestamo`, además de conservar la referencia al detalle solicitado. El registro de solicitudes guarda ambas referencias.

`sql/crear_administrador.sql` permite preparar el alta inicial del administrador. Se retiraron los archivos `sql/migrar_prestamos.sql`, `sql/migrar_sanciones.sql` y `sql/migrar_mantenimiento.sql`; la distribución actual no incluye esos procedimientos de migración. Los esquemas de instalación no sustituyen un procedimiento de actualización de una base existente.

La carpeta `tests/` reúne pruebas unitarias de reglas y presentación y pruebas de integración con bases MySQL temporales. Incluye una comprobación de que ambos archivos SQL mantengan las mismas definiciones de tablas y pruebas de la distinción entre intervención administrativa y afectación personal en la cronología. La ejecución de estas pruebas específicas no sustituye la validación de consultas contra MySQL ni la revisión visual de las exportaciones.

Esta organización describe la implementación existente. No supone que se hayan medido todos los objetivos de rendimiento ni que la aplicación ejecute automáticamente respaldos de la base de datos.

## 8.7. Historiales por persona y por bien

Ambos historiales administrativos utilizan `presentacion/vistas/reportes/vista_historial.html`. La consulta reúne datos existentes mediante `RepositorioHistorialSQL`; el servicio de reportes construye la cronología y prepara las secciones. Estos resultados son proyecciones de consulta y no requieren entidades de dominio adicionales llamadas `HistorialPersona` o `HistorialObjeto`.

La organización de la consulta es: datos de la persona o del bien, resumen, cronología, préstamos, reservas, ampliaciones y sanciones e incidencias. La cronología reúne también cambios de estado, mantenimiento, recuperación, cambios de rol y otras operaciones cuando existe un registro que vincula al sujeto consultado. El PDF coloca la cronología antes de los préstamos y mantiene el orden de las secciones posteriores. El CSV descarga las filas de la cronología.

El historial administrativo por persona considera tanto su participación en los préstamos como sus operaciones registradas. Las fuentes de identificación son las siguientes:

| Intervención o vínculo | Campo o relación consultada |
| --- | --- |
| Solicitante del préstamo | `prestamo.dni_persona` |
| Integrante del préstamo | `participante_prestamo.dni_persona` |
| Entrega del préstamo | `prestamo.dni_encargado` |
| Recepción de la devolución | `detalle_prestamo.dni_encargado_devolucion` |
| Gestión de reservas y otras operaciones auditadas | `historial_estado.dni_responsable` |
| Aprobación o rechazo de ampliaciones | `solicitud_ampliacion.dni_resolucion` |
| Regularización de sanciones | `sancion.dni_regularizacion` |
| Cierre de sanciones | `sancion.dni_cierre` |
| Persona afectada por un cambio registrado | `historial_estado.dni_objetivo` |

La columna **Intervención** identifica cómo se relaciona la persona consultada con cada acontecimiento: solicitante, participante, gestión administrativa, recepción o persona afectada. Un mismo evento puede mostrar más de una intervención. «Gestión administrativa» describe la actuación registrada; no determina el rol actual de la cuenta ni concede permisos.

Las sanciones personales se consultan con el alcance del solicitante o participante del préstamo. Regularizar o cerrar una sanción ajena incorpora la gestión administrativa a la cronología del operador, sin convertirla en una sanción personal. De igual manera, el resumen de bienes pendientes de devolución de una persona considera su participación personal en los préstamos.

«Mi historial de préstamos» conserva una consulta con alcance propio: la identidad procede de la sesión y solo comprende préstamos de los que la persona es solicitante o participante y sus acontecimientos asociados. La ampliación del reporte administrativo no habilita en esta vista el acceso a las operaciones de terceros gestionadas por el usuario. Los permisos y las reglas de negocio siguen aplicándose en los servicios correspondientes.

## 8.8. Nombres de datos y etiquetas comunes

La base de datos es la referencia para los campos persistidos. El dominio, los
repositorios y los contratos entre servicios y presentación conservan esos nombres.
Las etiquetas los expresan en español sin cambiar su significado.

| Campo | Etiqueta |
| --- | --- |
| `fecha_entrega` | Fecha de entrega |
| `fecha_limite_devolucion` | Fecha límite de devolución |
| `fecha_devolucion` | Fecha de devolución |
| `fecha_solicitud` | Fecha de solicitud |
| `fecha_requerida` | Fecha requerida de retiro |
| `fecha_preparacion` | Fecha de preparación |
| `fecha_limite_vencimiento` | Vencimiento de la reserva |
| `fecha_limite_anterior` | Fecha límite anterior |
| `fecha_limite_nueva` | Nueva fecha límite |
| `fecha_resolucion` | Fecha de resolución |
| `fecha_fin` | Fecha de finalización |
| `fecha_regularizacion` | Fecha de regularización |
| `fecha_cierre` | Fecha de cierre |

Un plazo expresa una duración, como dos días; una fecha límite expresa un momento.
`proxima_fecha_limite_devolucion` es un resultado calculado: la primera fecha límite
entre los detalles pendientes de un préstamo. No es una fecha única almacenada en
la cabecera. `fecha_limite_estimada` es la nueva fecha calculada antes de resolver
una solicitud; `fecha_limite_nueva` conserva la fecha aprobada.

El recurso representa el registro del catálogo; el bien material, una unidad física.
El código de inventario y el identificador del sistema son campos distintos.
Los nombres internos `CupoArticulos`, `LimiteArticulosPrestamo` y `maximo_articulos`
se conservan por su correspondencia con `limite_articulos_prestamo`; la interfaz
expresa ese cupo como límite de bienes.

El solicitante corresponde a `dni_persona` del préstamo o reserva. La colección
`participantes` contiene las otras personas, sin repetir al solicitante. La proyección
textual de reportes se llama `participantes_adicionales`. El operador se identifica
por su actuación: registrado por, entregado por, recibido por, resuelto por,
regularizado por o cerrado por. Su identificador de cuenta no se confunde con su DNI.

Las reservas utilizan `tipo_reserva` en el formulario; no incorporan una columna
de tipo porque este se deduce de sus participantes. Los préstamos y los filtros de
reportes utilizan `tipo_prestamo`. Los estados, la condición física del bien y la
situación del bien dentro del préstamo se mantienen como conceptos diferentes.

Las etiquetas de códigos compartidas por HTML y PDF se encuentran en
`dominio/compartido/etiquetas.py`. Los CSV conservan cabeceras técnicas; las
proyecciones renombradas incluyen `registrado_por` y `participantes_adicionales`.
El reporte de bienes vencidos utiliza la clave `vencidos`.
