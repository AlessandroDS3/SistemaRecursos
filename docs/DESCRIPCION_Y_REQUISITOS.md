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

Los requisitos RF01 a RF26 describen las operaciones del sistema. Las condiciones que se aplican a varias operaciones se detallan en la sección 7.

## 5.1. Acceso, personas y cuentas

| Código | Requisito |
| --- | --- |
| **RF01** | El sistema debe permitir a una persona con cuenta habilitada iniciar sesión con sus credenciales y cerrar su sesión cuando lo decida. |
| **RF01.1** | El sistema debe permitir al usuario cambiar su contraseña y exigirle el cambio cuando la cuenta esté marcada para ello. |
| **RF01.2** | El sistema debe invalidar la sesión si cambian las credenciales, el rol o el estado que habilita el acceso de la cuenta o de su titular. La sesión también debe finalizar al superar el tiempo de inactividad o la duración máxima definidos en la sección 7.7. |
| **RF02** | El sistema debe permitir al administrador y al encargado registrar, consultar y modificar el DNI, los nombres, los apellidos, el correo y los datos institucionales de cada persona. Antes de guardar, debe validar los formatos y la unicidad de los identificadores. |
| **RF02.1** | Solo el administrador puede cambiar el tipo institucional de una persona. El sistema debe registrar el motivo del cambio. |
| **RF02.2** | El sistema debe permitir al administrador y al encargado desactivar a otra persona. Si esta tiene una cuenta administradora, solo otro administrador puede desactivarla y debe quedar al menos un administrador habilitado. |
| **RF03** | El sistema debe permitir al administrador crear y gestionar la cuenta de una persona, con un máximo de una cuenta por persona. |
| **RF03.1** | El titular debe poder establecer su contraseña mediante un código de activación de un solo uso. Para restablecer el acceso de una cuenta de usuario o encargado, el administrador debe poder emitir un nuevo código y registrar el motivo. |
| **RF04** | El sistema debe permitir al administrador asignar a cada cuenta uno de los tres roles predefinidos (usuario, encargado de préstamos o administrador), con las restricciones de la sección 7.2. |
| **RF04.1** | El sistema debe comprobar los permisos del rol en cada operación y permitir al administrador consultar la matriz de permisos. |

## 5.2. Catálogo e inventario

| Código | Requisito |
| --- | --- |
| **RF05** | El sistema debe permitir al administrador registrar, consultar y modificar las categorías del catálogo. |
| **RF05.1** | El sistema debe permitir al administrador eliminar una categoría solo si no existen registros que dependan de ella. Si los hay, debe rechazar la eliminación y conservar los registros vinculados. |
| **RF06** | El sistema debe permitir al administrador registrar, consultar y modificar los recursos de cada categoría. La ficha del recurso admite marca, modelo y descripción. |
| **RF07** | El sistema debe registrar cada bien bajo un recurso, con un código de inventario único y un identificador único generado por el sistema. La ficha admite ubicación, fecha de adquisición, descripción y serie del fabricante. Cuando se registra una serie, debe ser única entre los bienes de la misma marca y modelo. |
| **RF08** | El sistema debe permitir buscar recursos en el catálogo y consultar su disponibilidad y sus condiciones de préstamo. |
| **RF08.1** | El sistema debe permitir al personal autorizado consultar la ficha de inventario de cada bien. |
| **RF09** | El sistema debe controlar las transiciones entre los estados disponible, prestado, reservado, dañado, en mantenimiento y perdido. Al preparar una reserva, los bienes asignados pasan a reservados. Al confirmar su entrega en préstamo, los bienes entregados pasan a prestados. |
| **RF10** | El sistema debe registrar y permitir consultar los movimientos de cada bien con su fecha, estado anterior, estado nuevo, responsable y observación cuando corresponda. |

## 5.3. Préstamos y devoluciones

| Código | Requisito |
| --- | --- |
| **RF11** | El sistema debe registrar el préstamo cuando el encargado confirme la entrega física dentro del horario de atención, con el solicitante, el encargado y los bienes entregados. La entrega puede ser directa o proceder de una reserva preparada. |
| **RF11.1** | El sistema debe comprobar, antes de confirmar una entrega, la disponibilidad de los bienes y la prioridad de las reservas, e impedir que un bien tenga dos préstamos pendientes. |
| **RF11.2** | El sistema debe autorizar el uso externo solo si la política de cada bien permite retirarlo de la institución. |
| **RF11.3** | El sistema debe permitir registrar préstamos individuales y grupales. En los grupales debe identificar al solicitante y a los participantes adicionales, sin repetir personas. |
| **RF11.4** | Antes de confirmar un préstamo grupal, el sistema debe comprobar la elegibilidad y el cupo de cada integrante, incluido el solicitante, según la sección 7.4. |
| **RF12** | El sistema debe calcular la fecha límite de cada bien según la política vigente al entregarlo y el calendario de atención. Para plazos en horas, el vencimiento no puede superar el cierre de atención de ese día. Para plazos en días, solo se traslada al siguiente día de atención si la fecha calculada cae en un día sin atención. |
| **RF13** | El sistema debe permitir al encargado recibir uno o varios bienes de un préstamo en una sola devolución. Debe registrar la fecha, quién los recibe, la condición de cada bien y las observaciones. Los bienes que aún no se reciben deben seguir pendientes. |
| **RF14** | El sistema debe actualizar el estado del préstamo y de sus bienes al registrar una entrega, devolución o regularización, o al detectar un vencimiento. |
| **RF14.1** | Según los bienes pendientes y el resultado de la operación, el préstamo debe quedar activo, vencido, parcialmente devuelto, devuelto o regularizado por reposición. |

## 5.4. Reservas y ampliaciones

| Código | Requisito |
| --- | --- |
| **RF15** | El sistema debe permitir al solicitante registrar reservas individuales o grupales de una o varias unidades para una fecha futura, según la anticipación y el horario establecidos en la sección 7.4. |
| **RF15.1** | El sistema debe permitir al personal autorizado preparar la reserva completa según su estado, el plazo y el orden de atención. Debe comprobar que los bienes asignados pertenecen a los recursos solicitados y cubren las cantidades requeridas de cada uno. |
| **RF15.2** | Al confirmar la entrega completa de una reserva preparada, el sistema debe vincularla con el préstamo generado. Ese préstamo solo puede atender una reserva. La entrega directa prevista en RF11 puede registrarse sin reserva. |
| **RF15.3** | El sistema debe permitir al solicitante consultar sus propias reservas y cancelarlas en los estados habilitados. Si cancela una reserva preparada, el sistema debe liberar los bienes asignados. |
| **RF15.4** | El sistema debe permitir al personal autorizado cerrar una reserva por cancelación, rechazo o expiración según su estado. Al cerrarla sin entrega, debe liberar los bienes preparados. |
| **RF16** | El sistema debe permitir solo al solicitante del préstamo pedir la ampliación de un bien que siga prestado y pendiente dentro de su plazo. |
| **RF16.1** | El sistema debe admitir una sola ampliación por bien en cada préstamo, e impedirla si el bien está vencido, devuelto, regularizado o perdido. |
| **RF16.2** | El sistema debe permitir a un operador autorizado que no participe en el préstamo aprobar o rechazar una solicitud de ampliación, respetando los límites de la política y el calendario de atención. |
| **RF16.3** | El sistema debe permitir a un operador autorizado que no participe en el préstamo conceder una ampliación directa cuando el bien cumpla las condiciones y no exista una solicitud pendiente para ese bien. |

## 5.5. Incidencias y sanciones

| Código | Requisito |
| --- | --- |
| **RF17** | El sistema debe permitir al personal autorizado registrar un hecho asociado a un bien prestado por retraso, daño, pérdida, salida no autorizada o falta de custodia. |
| **RF17.1** | Si se recibe un bien dañado, el sistema debe permitir que el personal autorizado evalúe la atribución del daño. Esta puede quedar registrada como atribuible al usuario, no atribuible o pendiente de determinación. |
| **RF18** | El sistema debe registrar sanciones leves, graves y muy graves según la falta evaluada. Solo el administrador puede aplicar sanciones muy graves. |
| **RF18.1** | El sistema debe aplicar una sanción leve por retraso cuando corresponda según la sección 7.6. Si el retraso del mismo bien ya generó una sanción en ese préstamo, debe conservar la sanción y su periodo. |
| **RF18.2** | El sistema debe marcar como cumplida una sanción leve o grave cuando haya vencido su periodo y conste su regularización. |
| **RF18.3** | El sistema debe permitir al personal autorizado levantar, con justificación, una sanción leve regularizada. |
| **RF18.4** | Solo el administrador puede levantar, con justificación, una sanción grave o muy grave regularizada. En el caso de una sanción grave, puede hacerlo antes de que venza su periodo. |
| **RF18.5** | El sistema debe permitir solo al administrador anular una sanción aplicada por error, y registrar el motivo. |
| **RF18.6** | El sistema debe impedir que un operador resuelva una sanción de un préstamo en el que figure como solicitante o participante. |

## 5.6. Configuración del servicio

| Código | Requisito |
| --- | --- |
| **RF19** | El sistema debe permitir al administrador configurar, por tipo de persona y categoría, el plazo de préstamo en horas o días y el permiso de salida de los bienes. |
| **RF19.1** | El sistema debe permitir al administrador configurar el límite de bienes por tipo de persona. |
| **RF19.2** | El sistema debe permitir al administrador configurar los días y las horas de atención y los plazos de espera y retiro de las reservas. |
| **RF19.3** | El sistema debe permitir al administrador configurar la duración de las sanciones leves y graves y el plazo adicional para revisar una posible pérdida, según la sección 7.1. |

## 5.7. Historiales, seguimiento y reportes

| Código | Requisito |
| --- | --- |
| **RF20** | El sistema debe conservar el historial de los préstamos, las reservas, las ampliaciones, los bienes, las sanciones y los cambios de configuración de sanciones. |
| **RF20.1** | En el historial administrativo por persona, el sistema debe identificar su intervención como solicitante, participante, responsable de una operación o persona afectada. Debe distinguir las obligaciones personales de las operaciones que gestionó y el estado registrado en cada evento del estado actual. |
| **RF21** | Mientras la aplicación esté en ejecución, el sistema debe revisar periódicamente los vencimientos de préstamos y reservas, actualizar sus estados, aplicar las sanciones por retraso que correspondan y comprobar si se cumplen las condiciones de RF18.2. Si una solicitud de ampliación pendiente deja de proceder, debe rechazarla y registrar el motivo según la sección 7.5. |
| **RF21.1** | El sistema debe mostrar al personal autorizado alertas de posible pérdida o falta de custodia para que evalúe cada caso. |
| **RF22** | El sistema debe permitir buscar y filtrar préstamos por estado e identificar los que tengan bienes pendientes o perdidos. En la consulta del usuario solo deben aparecer los préstamos en los que figure como solicitante o participante. |
| **RF23** | El sistema debe mostrar en Inicio los accesos e indicadores correspondientes al rol de la cuenta. Los indicadores incluyen los préstamos pendientes o vencidos, los bienes disponibles y las solicitudes pendientes, según corresponda. |
| **RF24** | El sistema debe permitir al administrador y al encargado filtrar reportes y consultar historiales por persona o por bien. Los historiales deben incluir las solicitudes de ampliación y sus resoluciones. Cada reporte debe indicar si cuenta préstamos o bienes cuando presente esas cantidades. |
| **RF24.1** | El sistema debe permitir al administrador y al encargado exportar los reportes e historiales en CSV y PDF. |
| **RF24.2** | El sistema debe permitir al usuario autenticado consultar su historial de préstamos y descargarlo en CSV y PDF. El historial debe incluir únicamente los préstamos en los que figure como solicitante o participante. |

## 5.8. Condiciones para reservar y recibir bienes

| Código | Requisito |
| --- | --- |
| **RF25** | El sistema debe comprobar, al registrar una reserva o confirmar una entrega, que el solicitante y los participantes estén activos y que cada estudiante tenga matrícula vigente. |
| **RF25.1** | El sistema debe rechazar la reserva o la entrega si algún integrante tiene una sanción activa, bienes vencidos pendientes o cupo insuficiente. Para cada integrante, el cupo ocupado incluye los bienes pendientes y las unidades de las reservas activas, según la sección 7.4. |
| **RF25.2** | El sistema debe permitir la recepción de bienes aunque el solicitante o un participante tenga restricciones para reservar o recibir nuevos préstamos. |

## 5.9. Regularización y reposición

| Código | Requisito |
| --- | --- |
| **RF26** | El sistema debe registrar la regularización por devolución, recuperación, reparación, reposición o verificación, según la causa de la sanción. |
| **RF26.1** | El sistema debe registrar, al regularizar por reposición, un bien equivalente con identificación propia, cerrar el pendiente por reposición y conservar el historial del bien original. |
| **RF26.2** | Si se recupera el bien original después de una reposición, el sistema debe registrar su revisión mediante mantenimiento y conservar el bien de reemplazo. |

## 5.10. Funcionalidades adicionales implementadas

| Función | Comportamiento |
| --- | --- |
| **Mantenimiento de bienes** | El administrador registra el envío y la recepción del bien, con el responsable, el destinatario del envío, las observaciones y el resultado de la revisión. Mientras permanece en mantenimiento, el bien queda fuera de los préstamos. |
| **Discrepancias y rectificación de devoluciones** | El personal autorizado registra discrepancias durante la recepción. Un administrador ajeno al préstamo puede rectificar una devolución con justificación si el historial identifica la recepción y no existen movimientos posteriores, otra entrega pendiente ni sanciones que impidan la corrección. El historial conserva la recepción original y su rectificación. |
| **Autorización de entregas o recepciones propias** | Si el operador participa en el préstamo, necesita autorización de otro administrador para registrar la entrega o recepción. La autorización se usa una sola vez, vence a las 24 horas y se limita a esa operación. Las restricciones para resolver ampliaciones, sanciones y rectificaciones propias se detallan en la sección 7.5. |

# 6. Requisitos no funcionales y condiciones de operación

## 6.1. Atributos de calidad del sistema

| Código | Atributo | Requisito |
| --- | --- | --- |
| **RNF01** | Seguridad | Proteger las contraseñas almacenadas y las operaciones que modifican datos. Al recuperar un formulario con errores, excluir las contraseñas y los códigos de activación. La sección 7.7 describe los mecanismos utilizados. |
| **RNF02** | Control de acceso | Comprobar en el servidor los permisos del rol, el acceso a datos propios y las restricciones por participación en un préstamo, incluso cuando se acceda directamente a una ruta. |
| **RNF03** | Integridad | Confirmar todos los cambios de una operación en conjunto o revertirlos si falla. Ante operaciones simultáneas, impedir que un bien se entregue dos veces, que reciba asignaciones incompatibles o que se sobrescriban cambios a partir de datos desactualizados. |
| **RNF05** | Usabilidad | Identificar el dato que debe corregirse cuando falla un formulario y conservar los demás datos no sensibles que se hayan introducido. Los demás formularios de la pantalla deben conservar su contenido. |
| **RNF06** | Persistencia | Conservar las operaciones confirmadas y sus vínculos con las personas y los bienes para que puedan consultarse después de cerrar y volver a iniciar la aplicación. |
| **RNF07** | Mantenibilidad | Mantener las reglas de negocio separadas de la presentación y de la persistencia para poder verificarlas mediante pruebas al modificarlas. La sección 8.2 describe la distribución del código por capas. |
| **RNF09** | Validación | Comprobar en el servidor los campos obligatorios, formatos, fechas, estados y transiciones antes de guardar la operación. |
| **RNF10** | Trazabilidad | Conservar la fecha, la referencia, los estados y el responsable de cada operación cuando corresponda. Al rectificarla, mantener el hecho original y la corrección para poder reconstruir lo ocurrido. |

## 6.2. Meta de rendimiento

**RNF04.** El proyecto plantea un máximo de tres segundos para las consultas habituales. La verificación está pendiente de definir las consultas de referencia, el volumen de datos, la cantidad de usuarios simultáneos y el equipo de prueba, y de medir los tiempos en esas condiciones.

## 6.3. Respaldo operativo

**RNF08.** El personal responsable de la base de datos se encarga de programar, ejecutar y custodiar las copias de seguridad y de comprobar que pueden restaurarse con las herramientas de MySQL. El respaldo se realiza fuera de la aplicación.

# 7. Políticas de préstamo y reglas del sistema

El administrador configura el calendario, el cupo, los plazos y los permisos de salida. Al entregar un bien, el sistema aplica la política vigente para el tipo de solicitante y la categoría del recurso.

## 7.1. Condiciones configurables

| Condición | Política |
| --- | --- |
| Plazo de préstamo | Se fija en horas o días para cada combinación de tipo de persona y categoría de recurso. La entrega requiere una política vigente para cada bien. |
| Permiso de salida | Un bien puede retirarse de la institución si lo permite la política de su categoría y del tipo de solicitante. En un préstamo externo, el permiso debe aplicarse a todos los bienes entregados. |
| Cupo | El administrador fija el máximo de bienes para estudiantes, docentes y administrativos. Cada bien pendiente y cada unidad de una reserva activa ocupan una unidad de cupo. Para reservar o recibir bienes, cada integrante debe tener un límite configurado para su tipo de persona. |
| Horario de atención | El administrador habilita al menos un día de atención y fija una hora de apertura anterior a la de cierre. Las entregas siguen el horario configurado. Los datos de demostración usan de lunes a viernes, de 08:00 a 16:00, hora de Lima. |
| Espera de reserva | Se cuenta desde la fecha y hora requeridas para el retiro. Los datos de demostración usan 2 días. |
| Retiro de reserva | Se cuenta desde la fecha y hora de preparación o desde la fecha y hora requeridas para el retiro, la que sea posterior. Los datos de demostración usan 24 horas. |
| Sanción leve | Su periodo se fija al registrarla. El valor inicial es de 14 días. |
| Sanción grave | Su periodo se fija al registrarla. El valor inicial es de 180 días. |
| Revisión de posible pérdida | La fecha de revisión se calcula sumando el periodo leve y la espera adicional a la fecha de inicio de la sanción. Si llega esa fecha y el bien sigue pendiente con una sanción leve activa, se muestra una alerta. La espera adicional inicial es de 7 días. |

- Los plazos de espera y retiro de reservas transcurren de forma continua, incluso fuera del horario de atención. Cada uno admite de 1 a 720 horas o de 1 a 30 días. Las sanciones leves y graves admiten periodos de 1 a 3650 días. La espera adicional para revisar una posible pérdida admite de 1 a 365 días.
- Para iniciar la atención en una instalación nueva con `schema.sql`, se debe configurar el calendario, el cupo por tipo de persona y las políticas de las combinaciones que se atenderán. Los valores que carga `datos_prueba.sql` se pueden modificar desde la aplicación.
- Cada bien prestado conserva la versión de la política aplicada y la fecha límite registrada. Cada sanción conserva los plazos aplicados, incluso para una reevaluación. En las reservas se aplica el plazo de espera vigente al registrarlas y el de retiro vigente al prepararlas.

## 7.2. Personas, cuentas y acceso

- Una persona puede tener ficha sin cuenta y, como máximo, una cuenta. La consulta de la ficha completa requiere el permiso para consultar personas.
- Los roles de usuario, encargado de préstamos y administrador tienen permisos predefinidos. El administrador asigna esos roles. El tipo institucional determina las condiciones de préstamo que se aplican a cada persona, incluidos los administradores y encargados cuando actúan como solicitantes.
- El sistema impide que un operador deshabilite su propia cuenta o desactive su ficha, y exige que quede al menos un administrador habilitado. Solo otro administrador puede desactivar a una persona que tenga cuenta administradora.
- Cambiar el DNI conserva los vínculos con cuentas, préstamos, participaciones e historiales. Solo el administrador puede cambiar el tipo institucional, con un motivo registrado y en una operación distinta del cambio de DNI.
- Los códigos de activación y restablecimiento son de un solo uso y vencen a las 24 horas. El titular establece su contraseña con ese código. El restablecimiento administrativo se aplica a cuentas de usuario y encargado.

## 7.3. Catálogo y bienes

- El recurso es el registro del catálogo y el bien representa una unidad física. Al reservar se solicitan unidades de un recurso. Al preparar la reserva se asignan los bienes concretos.
- Cada bien tiene un identificador interno de base de datos, un código de inventario y un identificador único del sistema. Si el recurso tiene marca y modelo y se registra la serie del fabricante, esa serie debe ser única entre los bienes de la misma marca y modelo.
- La entrega directa requiere un bien disponible. La preparación de una reserva, la entrega, la devolución y el mantenimiento registran los cambios del inventario y su historial en la misma operación.
- El envío a mantenimiento parte de un bien disponible o dañado y registra a quién se entrega. Al recibirlo de mantenimiento se indica si queda disponible o dañado. El bien conserva su identidad y su historial.
- La eliminación de una categoría, un recurso o un bien está sujeta a las referencias de los demás registros.

## 7.4. Préstamos, reservas y devoluciones

- El préstamo se registra cuando se confirma la entrega física dentro del horario de atención. Cada bien puede tener un solo préstamo pendiente de devolución o regularización. Si se declara perdido, sigue pendiente hasta su devolución o el cierre por reposición.
- Cada bien tiene su propia fecha límite. Un plazo por horas vence a la hora calculada o al cierre de atención del día de entrega, lo que ocurra primero. Si el vencimiento de un plazo en días cae en un día sin atención, se traslada al siguiente día habilitado.
- Para reservar o recibir bienes, el solicitante y los demás participantes deben estar activos. Los estudiantes deben tener matrícula vigente. Una sanción activa, un bien vencido pendiente o un cupo insuficiente bloquean esas operaciones para la persona afectada.
- En una operación grupal, las personas deben ser distintas y elegibles. Cada unidad pendiente o reservada ocupa una unidad del cupo de cada integrante. Por ejemplo, si tres personas reciben dos bienes, cada una ocupa dos unidades de su cupo. Una sanción activa de ese préstamo restringe a todos sus integrantes. Al entregar una reserva, sus unidades se cuentan una sola vez en el cupo.
- La fecha requerida de una reserva debe ser futura, estar dentro del horario de atención y tener como máximo 7 días de anticipación. Este máximo es fijo para todas las reservas.
- La preparación y las entregas directas respetan la prioridad de las reservas en espera para el recurso. Una reserva se prepara y se entrega como conjunto. Los bienes quedan apartados al asignarlos durante la preparación. Se puede preparar y entregar la reserva antes de la fecha requerida si se respetan las condiciones de atención y prioridad.
- Al confirmar la entrega completa, se vincula la reserva con el préstamo y se calcula el plazo desde la entrega efectiva. Si la reserva se cancela, rechaza o expira, se liberan los bienes preparados y se conserva el registro de la reserva.
- La devolución puede ser total o parcial. Los bienes que todavía no se reciben siguen pendientes. La recepción está permitida aunque algún integrante tenga restricciones para reservar o recibir nuevos préstamos.

## 7.5. Ampliaciones y operaciones propias

- Solo el solicitante puede pedir la ampliación de un bien. El bien debe seguir prestado, pendiente y dentro de su plazo. La fecha límite original sigue vigente mientras se resuelve la solicitud.
- Cada bien admite una ampliación por préstamo. El tiempo adicional se limita a otro periodo de la política aplicada y debe respetar el calendario de atención.
- Un operador autorizado ajeno al préstamo puede aprobar o rechazar la solicitud, o conceder una ampliación directa si el bien carece de una solicitud pendiente. Para ampliar, se comprueba que los integrantes sigan siendo elegibles y estén libres de sanciones activas, y que queden suficientes bienes disponibles para cubrir las unidades de las reservas en espera del recurso.
- La solicitud pendiente se rechaza con un motivo registrado si el bien vence, se devuelve, se regulariza, se declara perdido o ya fue ampliado.
- Si el operador participa en el préstamo, necesita autorización de otro administrador para registrar la entrega o la recepción. Se concede para una sola operación, se usa una sola vez y vence a las 24 horas. Si el operador recibe un bien dañado en una operación propia, la atribución queda pendiente de evaluación por otro operador autorizado.
- La resolución de ampliaciones o sanciones corresponde al personal autorizado que sea ajeno al préstamo. Solo un administrador ajeno al préstamo puede rectificar una devolución.

## 7.6. Sanciones y regularización

| Situación | Regla |
| --- | --- |
| Retraso | Cuando corresponde sancionar un bien vencido que sigue pendiente, se aplica una sanción leve. Si el mismo retraso ya está sancionado, se conserva la sanción y su periodo. |
| Daño | El personal autorizado registra si el daño es atribuible al usuario, ajeno a su responsabilidad o todavía está pendiente de determinación. Un daño atribuible puede dar lugar a una sanción o a su reevaluación. El desgaste normal se considera ajeno a la responsabilidad del usuario. |
| Pérdida o falta de custodia | El personal autorizado evalúa el caso, incluso si empezó por una alerta. Si confirma la pérdida, registra el motivo y el bien queda perdido y pendiente. |
| Reevaluación | Se conserva el registro y se puede mantener o aumentar la gravedad. Si se repite el registro de un hecho ya sancionado, el plazo original sigue vigente. Al recibir un bien dañado con una sanción grave o muy grave, se conservan su gravedad y su periodo. |
| Cumplimiento | Una sanción leve o grave pasa a cumplida cuando vence su periodo y consta la regularización. La aplicación revisa estas condiciones automáticamente. |
| Sanción muy grave | Solo la aplica el administrador. Sigue activa hasta que un administrador la levante o la anule. |
| Levantamiento | Requiere que la sanción esté activa y regularizada, y que se registre una justificación. El personal autorizado puede levantar una leve. Las graves y muy graves corresponden al administrador. Una grave puede levantarse antes de que termine su periodo. |
| Anulación por error | Solo un administrador puede anular una sanción aplicada por error y debe registrar el motivo. Puede hacerlo aunque el periodo siga vigente o el incidente esté pendiente de regularización. |
| Regularización | Por retraso, corresponde la devolución. Por pérdida, la recuperación o la reposición. Por daño, la reparación o la reposición. Por salida no autorizada o falta de custodia, la verificación. La regularización se registra por separado del cierre de la sanción. |
| Reposición y recuperación del original | Se registra un bien equivalente con identidad propia y se cierra el pendiente por reposición. Si luego se recupera el original, se registra su recuperación para revisión mediante mantenimiento y se conserva el reemplazo. |

El personal que resuelve una sanción debe ser ajeno al préstamo, conforme a la sección 7.5.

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

La aplicación utiliza Python con Flask, plantillas HTML y JavaScript para la interacción en el navegador, y MySQL 8.0.16 o superior para la persistencia. Se ejecuta como una aplicación modular en un mismo proceso, con un hilo de revisión de vencimientos.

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

# 9. Actividades del equipo por unidad

La siguiente propuesta organiza las actividades de los cuatro integrantes a partir de los módulos asignados y del trabajo compartido en la tercera unidad.

## 9.1. Primera unidad. Análisis y diseño

| Integrante | Módulo principal | Actividades |
| --- | --- | --- |
| Claudia | Catálogo e inventario | Definir las categorías y distinguir los recursos del catálogo de los bienes físicos. Identificar los datos de cada bien, sus estados y los movimientos que debían quedar en el historial. |
| Diego | Personas y usuarios | Definir los datos de estudiantes, docentes y administrativos. Distinguir la ficha institucional de la cuenta de acceso y especificar los permisos del administrador, el encargado y el usuario. |
| Álvaro | Préstamos y devoluciones | Describir el flujo desde la entrega física hasta la devolución. Definir cómo registrar a los participantes, la fecha límite de cada bien y las devoluciones parciales. |
| Fernando | Reservas | Diseñar el registro de reservas por recurso y cantidad, la preparación con bienes concretos y la entrega. Definir el orden de atención y las condiciones de cancelación y vencimiento. |

## 9.2. Segunda unidad. Implementación de los módulos principales

| Integrante | Módulo principal | Actividades |
| --- | --- | --- |
| Claudia | Catálogo e inventario | Organizar los recursos del catálogo por categoría y registrar cada bien físico con un código de inventario único. Mostrar la disponibilidad de cada recurso y registrar los cambios de estado de cada bien. |
| Diego | Personas y usuarios | Registrar y actualizar los datos de las personas. Gestionar las cuentas de usuario y su activación, habilitar el inicio de sesión y verificar los permisos del rol en cada operación. |
| Álvaro | Préstamos y devoluciones | Registrar préstamos individuales y grupales al confirmar la entrega. Calcular la fecha límite de devolución de cada bien. Admitir devoluciones totales y parciales y actualizar el estado del préstamo según los bienes pendientes. |
| Fernando | Reservas | Registrar y consultar reservas por recurso y cantidad. Asignar los bienes al preparar la reserva y vincularla con el préstamo al confirmar la entrega. Liberar los bienes asignados si la reserva se cierra sin entrega. |

## 9.3. Tercera unidad. Reportes, sanciones, ampliaciones y ajustes a los módulos existentes

Tras el retiro de Álvaro y Fernando, Claudia y Diego compartieron por igual el desarrollo de los módulos de reportes y sanciones en la tercera unidad. También implementaron las ampliaciones del plazo de devolución e integraron estas funciones con los módulos de la segunda unidad. El módulo de reportes reunió ocho reportes generales y dos historiales, con filtros de consulta, gráficos en los reportes y descargas en CSV y PDF.

El módulo de sanciones permitió registrar faltas por retraso, daño, pérdida, salida no autorizada y falta de custodia. Incluyó la evaluación de la gravedad, el registro de la regularización y el seguimiento de cada sanción hasta su cumplimiento, levantamiento o anulación, según el caso y los permisos del operador.

Los aportes individuales siguen el reparto propuesto para los seis reportes desarrollados en conjunto.

### Claudia

Desarrollé el reporte de **Inventario** para consultar qué bienes tenía la escuela, dónde estaban y en qué estado se encontraban. La consulta permitía localizar una unidad por su código de inventario o número de serie, así como filtrar el listado por categoría, ubicación y estado. Así se podía revisar, por ejemplo, cuántos bienes de una categoría estaban disponibles o en mantenimiento. También incorporé el **Historial por bien** para seguir lo que había ocurrido con una unidad concreta desde su ficha. Allí se podían consultar sus préstamos, devoluciones, reservas, cambios de estado y movimientos de mantenimiento.

En el reporte de **Reservas** incluí los recursos solicitados, la fecha de solicitud, la fecha prevista de retiro y el estado de la reserva. Los filtros por periodo y estado permitían revisar, por ejemplo, qué unidades se habían solicitado en una semana y cuáles seguían pendientes. En **Devoluciones y cumplimiento** comparé la fecha límite de cada bien con la fecha en que se recibió. Esto permitía saber qué devoluciones se hicieron a tiempo, cuánto se retrasaron las demás y en qué condición se recibió cada bien.

En **Daños y pérdidas** incluí la fecha de la incidencia, el bien afectado, la observación registrada y la persona que anotó el hecho. La consulta conservaba la incidencia aunque el bien se hubiera recuperado después. Los reportes se podían descargar en CSV o PDF con los filtros aplicados. En el historial por bien, el CSV contenía la cronología de los movimientos y el PDF reunía el historial completo de la unidad.

En sanciones, implementé la evaluación de los bienes devueltos con daños y el registro de las pérdidas confirmadas. En caso de daño, el encargado podía indicar si era atribuible al usuario o si todavía faltaba determinarlo. También incorporé el registro de la reparación, la recuperación o la reposición, según el caso, y vinculé esas operaciones con el inventario. Si se entregaba un reemplazo, se registraba como una unidad con su propio código y se conservaban los préstamos y las incidencias del bien original.

Para las ampliaciones, implementé el cálculo de la nueva fecha límite a partir del plazo de cada bien, la política de préstamo y el calendario de atención. También incorporé la comprobación de disponibilidad. Por ejemplo, si las unidades disponibles eran insuficientes para cubrir las reservas en espera del mismo recurso, el sistema impedía ampliar el préstamo. Ajusté además el cálculo del cupo en las entregas de reservas. Si un grupo retiraba dos bienes reservados, esas dos unidades seguían ocupando dos lugares en el cupo de cada integrante al convertirse la reserva en préstamo.

### Diego

Desarrollé el reporte de **Personas** para buscar a las personas registradas por DNI, nombre o correo y filtrar por tipo y estado. Desde cada ficha incorporé el acceso al **Historial por persona**. En la cronología se podía identificar si la persona había solicitado un préstamo, participado en uno grupal o intervenido como parte del personal, por ejemplo, al recibir una devolución o resolver una ampliación. También configuré el acceso a **Mi historial** para que cada usuario pudiera consultar y descargar los préstamos en los que figuraba como solicitante o participante.

En el reporte de **Préstamos** incluí el solicitante, los participantes, los bienes entregados y la fecha límite de cada unidad. La consulta permitía filtrar por periodo, estado y tipo de préstamo. Esto servía para revisar un préstamo grupal con devolución parcial y ver qué bienes se habían recibido y cuáles seguían pendientes. En **Bienes vencidos** mostré los bienes que seguían pendientes después de su fecha límite y el tiempo de retraso al momento de la consulta. El gráfico permitía ver cuántos bienes correspondían a cada intervalo de atraso.

Desarrollé también el reporte de **Sanciones** para consultar la causa, la gravedad, el estado y las fechas de aplicación, regularización y cierre, cuando correspondían. El personal podía filtrar las sanciones por periodo y estado, revisar los resultados y descargarlos en CSV o PDF con los filtros aplicados.

En el módulo de sanciones, implementé la revisión de los bienes que seguían pendientes después del vencimiento. Cuando correspondía, el sistema aplicaba una sanción leve por retraso y conservaba el registro y el periodo de la sanción si el caso ya se había procesado. También incorporé la revisión del cumplimiento una vez vencido el periodo de sanción y registrada la regularización. En los préstamos y reservas grupales, la comprobación incluía al solicitante y a los demás participantes. Si alguno tenía una sanción activa, se bloqueaba la nueva reserva o entrega. La devolución del bien seguía disponible para regularizar el pendiente.

Para las ampliaciones, incorporé la opción de solicitar tiempo adicional desde el detalle de cada bien. El personal autorizado podía revisar la solicitud, aprobarla o rechazarla indicando el motivo. También podía conceder una ampliación directa cuando el bien cumplía las condiciones y carecía de una solicitud pendiente. Mientras se resolvía una solicitud, seguía vigente la fecha original. Al concederla, el sistema guardaba la nueva fecha límite para ese bien. Ajusté los flujos de préstamos y devoluciones para que el sistema rechazara la solicitud con un motivo registrado si el bien vencía, se devolvía, se regularizaba, se declaraba perdido o ya se había ampliado.
