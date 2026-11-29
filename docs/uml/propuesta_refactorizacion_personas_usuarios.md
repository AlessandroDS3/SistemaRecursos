# Propuesta de refactorización: gestión de personas y usuarios

## 1. Objetivo y alcance

Lograr que el modelo de dominio, la arquitectura extendida y el código Python mantengan una correspondencia clara. Al explicar el UML, se deben poder localizar las mismas entidades, atributos, operaciones y responsabilidades en el código.

La propuesta se limita al contexto `gestion_personas_usuarios`. Se toma como referencia la nueva implementación de `persona.py`, que ya utiliza una clase abstracta y tres especializaciones, y las operaciones de cuentas, acceso y sesiones descritas en las dos revisiones anteriores.

No se propone cambiar toda la arquitectura ni eliminar funcionalidades existentes. Se mantienen las cuatro capas, los archivos actuales, los contratos de repositorio y las operaciones del sistema. Las nuevas entidades y los cambios de firmas descritos a continuación son un diseño objetivo, todavía no implementado ni probado.

## 2. Responsabilidades de las capas

| Capa | Responsabilidad |
|---|---|
| Presentación | Recibir los datos del usuario, llamar a los servicios y mostrar los resultados. |
| Servicios de aplicación | Coordinar los casos de uso, comprobar permisos y organizar las transacciones. |
| Dominio | Representar las entidades y definir las reglas del negocio. |
| Repositorio | Consultar y almacenar los datos en MySQL. |

```mermaid
flowchart TD
    P["Presentación"] --> S["Servicios de aplicación"]
    S --> D["Dominio: entidades, reglas y contratos"]
    R["Repositorio SQL"] -. implementa contratos .-> D
    R --> M[("MySQL")]
    S -. utiliza repositorios mediante contratos .-> R
```

El servicio utiliza las entidades y los contratos definidos en el dominio. Las implementaciones SQL satisfacen dichos contratos. El dominio no debe importar Flask ni MySQL, ni ejecutar consultas por sí mismo.

## 3. Modelo de dominio conceptual

Las clases principales son `Persona`, `Estudiante`, `Docente`, `Administrativo`, `UsuarioSistema` y `SesionUsuario`. Las tres especializaciones de `Persona` ya existen en el nuevo código.

```mermaid
classDiagram
direction TB
class Persona {
    <<abstract>>
    +dni: str
    +nombres: str
    +apellidos: str
    +correo: str
    +telefono: str
    +estado: EstadoPersona
}
class Estudiante {
    +cui: str
    +ciclo: int
    +estado_matricula: EstadoMatricula
}
class Docente {
    +codigo_docente: str
    +departamento_academico: str
    +facultad: str
    +escuela_profesional: str
}
class Administrativo {
    +codigo_empleado: str
    +area: str
}
class UsuarioSistema {
    +id_usuario: int
    +nombre_usuario: str
    +rol: Rol
    +estado_cuenta: EstadoCuenta
    +contrasena_hash: str
    +debe_cambiar_clave: bool
    +ultimo_acceso: datetime
}
class SesionUsuario {
    +id_sesion: str
    +fecha_inicio: datetime
    +ultima_actividad: datetime
    +fecha_cierre: datetime
}
class TipoPersona {
    <<enumeration>>
    ESTUDIANTE
    DOCENTE
    ADMINISTRATIVO
}
class EstadoPersona {
    <<enumeration>>
    ACTIVA
    INACTIVA
}
class EstadoMatricula {
    <<enumeration>>
    VIGENTE
    NO_VIGENTE
}
class Rol {
    <<enumeration>>
    USUARIO
    ENCARGADO_PRESTAMOS
    ADMINISTRADOR
}
class EstadoCuenta {
    <<enumeration>>
    ACTIVA
    INACTIVA
    BLOQUEADA
}
Persona <|-- Estudiante
Persona <|-- Docente
Persona <|-- Administrativo
Persona "1" -- "0..1" UsuarioSistema : tiene cuenta
UsuarioSistema "1" *-- "0..*" SesionUsuario : tiene sesiones
Persona ..> TipoPersona
Persona ..> EstadoPersona
Estudiante ..> EstadoMatricula
UsuarioSistema ..> Rol
UsuarioSistema ..> EstadoCuenta
```

### Relaciones y multiplicidades

| Relación | Significado |
|---|---|
| `Persona` → `Estudiante`, `Docente`, `Administrativo` | Generalización: los tres tipos comparten los atributos y reglas de `Persona`. La clasificación institucional es exclusiva. |
| `Persona` (1) — `UsuarioSistema` (0..1) | Una persona puede no tener cuenta o tener una sola. Cada cuenta pertenece a una persona. |
| `UsuarioSistema` (1) — `SesionUsuario` (0..*) | Una cuenta puede tener varias sesiones o ninguna. Cada sesión pertenece a una cuenta. |
| Entidades → enumeraciones | Los tipos y estados válidos se representan con enumeraciones. |

El modelo conceptual conserva la composición entre cuenta y sesiones del diseño previo. Esta relación no exige guardar una lista de sesiones dentro del objeto Python: el vínculo puede persistirse mediante `id_usuario`.

Los datos opcionales, como `ciclo`, `ultimo_acceso` y `fecha_cierre`, deben conservar su multiplicidad `0..1` en StarUML. Se mantiene la distinción entre el tipo institucional de una persona y el rol de su cuenta.

## 4. Organización propuesta del código

Se mantienen los mismos seis módulos de negocio y el archivo de inicialización del paquete.

```text
dominio/
└── gestion_personas_usuarios/
    ├── __init__.py
    ├── persona.py
    │   ├── TipoPersona
    │   ├── EstadoPersona
    │   ├── EstadoMatricula
    │   ├── Persona (abstracta)
    │   ├── Estudiante
    │   ├── Docente
    │   ├── Administrativo
    │   ├── PersonaParaPrestamo
    │   └── Funciones de elegibilidad
    ├── rol.py
    │   ├── Rol
    │   └── Permisos y obtener_permisos_del_rol()
    ├── cuenta.py
    │   ├── EstadoCuenta             [por implementar como enumeración]
    │   ├── UsuarioSistema          [por implementar]
    │   ├── CuentaCreada
    │   └── Funciones de administración de cuentas
    ├── acceso.py
    │   ├── CuentaAcceso            [por adaptar]
    │   └── exigir_permiso()
    ├── sesion.py
    │   ├── SesionUsuario           [por implementar]
    │   ├── LimitadorIntentos
    │   ├── AccesoBloqueado
    │   └── Funciones de seguridad de sesiones
    └── contratos_personas_usuarios.py
        ├── IRepositorioPersona
        ├── IRepositorioCuenta
        └── IRepositorioAcceso
```

| Archivo | Responsabilidad | Cambio |
|---|---|---|
| `persona.py` | Datos institucionales, tipos de persona y elegibilidad. | Conservar la nueva herencia y revisar redundancias. |
| `rol.py` | Roles y permisos. | Mantener. |
| `cuenta.py` | Datos y reglas de las cuentas. | Implementar `UsuarioSistema` y `EstadoCuenta`. |
| `acceso.py` | Información de autenticación y autorización. | Adaptar `CuentaAcceso` para utilizar `UsuarioSistema`. |
| `sesion.py` | Vigencia de sesiones y control de intentos fallidos. | Implementar `SesionUsuario`. |
| `contratos_personas_usuarios.py` | Operaciones de persistencia requeridas por los servicios. | Adaptar firmas cuando sea necesario. |

No se requieren fábricas, gestores nuevos, servicios adicionales ni un archivo independiente para cada clase.

## 5. Diseño detallado del dominio

### 5.1. `persona.py`

La clase `Persona` es abstracta y contiene los atributos comunes. Cada subclase define su tipo institucional y valida los campos que le corresponden.

```mermaid
classDiagram
direction TB
class Persona {
    <<abstract>>
    +dni: str
    +nombres: str
    +apellidos: str
    +correo: str
    +telefono: str
    +estado: EstadoPersona
    +tipo: TipoPersona
    +nombre_completo: str
    +obtener_tipo() TipoPersona
    +validar_elegibilidad() None
    +desde_diccionario(datos, exigir_correo) Persona$
    +a_diccionario() dict
}
class Estudiante {
    +cui: str
    +ciclo: int
    +estado_matricula: EstadoMatricula
    +obtener_tipo() TipoPersona
}
class Docente {
    +codigo_docente: str
    +departamento_academico: str
    +facultad: str
    +escuela_profesional: str
    +obtener_tipo() TipoPersona
}
class Administrativo {
    +codigo_empleado: str
    +area: str
    +obtener_tipo() TipoPersona
}
Persona <|-- Estudiante
Persona <|-- Docente
Persona <|-- Administrativo
```

En StarUML, `obtener_tipo()` debe ser abstracto en `Persona` y concreto en cada subclase; `desde_diccionario()` es estático. Las propiedades `tipo` y `nombre_completo` son derivadas. El método especial `__post_init__()` puede conservarse en el modelo de implementación sin mostrarse en el gráfico principal.

Revisar si `calcular_nombre_completo()` tiene llamadas externas antes de simplificarlo dentro de la propiedad `nombre_completo`. Conservar las reglas de validación, la obligatoriedad del correo según la decisión vigente del proyecto y el comportamiento de `desde_diccionario()`.

`PersonaParaPrestamo` es un `TypedDict`, no una subclase de `Persona`. Se conserva porque define los datos necesarios para comprobar la elegibilidad sin recuperar una entidad completa.

```mermaid
classDiagram
direction LR
class Persona {
    +validar_elegibilidad()
}
class PersonaParaPrestamo {
    <<TypedDict>>
    +dni: str
    +nombres: str
    +apellidos: str
    +estado: str
    +tipo: str
    +estado_matricula: str
}
class persona_py {
    <<module>>
    +validar_elegibilidad_del_solicitante(persona) PersonaParaPrestamo
    -_validar_elegibilidad(estado, tipo, matricula) None
}
Persona ..> persona_py : comparte la regla
persona_py ..> PersonaParaPrestamo
```

El método y la función pública pueden seguir llamando a `_validar_elegibilidad()` para evitar duplicar las reglas. Antes de eliminar alguno, comprobar su uso real. La validación exige que la persona esté activa, tenga un tipo institucional válido y, si es estudiante, tenga matrícula vigente.

### 5.2. `rol.py`

Se conserva `Rol` como enumeración y se mantienen las definiciones de permisos y la función `obtener_permisos_del_rol()`.

```mermaid
classDiagram
class Rol {
    <<enumeration>>
    USUARIO
    ENCARGADO_PRESTAMOS
    ADMINISTRADOR
}
class rol_py {
    <<module>>
    +obtener_permisos_del_rol(rol) frozenset
}
rol_py ..> Rol
```

No se propone crear una entidad `Permiso` ni un gestor adicional. En los diagramas se debe usar el nombre `Rol`, en lugar de `NombreRol`.

### 5.3. `cuenta.py`

Implementar la entidad `UsuarioSistema` para representar la cuenta registrada. La entidad puede aplicar reglas sobre sus propios datos, pero no debe realizar consultas SQL ni coordinar un registro completo.

```mermaid
classDiagram
direction LR
class UsuarioSistema {
    +id_usuario: int
    +dni_persona: str
    +nombre_usuario: str
    +rol: Rol
    +estado_cuenta: EstadoCuenta
    +contrasena_hash: str
    +debe_cambiar_clave: bool
    +ultimo_acceso: datetime
    +cambiar_clave(hash_clave) None
    +asignar_rol(rol) None
    +cambiar_estado(estado) None
    +registrar_acceso(fecha) None
}
class EstadoCuenta {
    <<enumeration>>
    ACTIVA
    INACTIVA
    BLOQUEADA
}
class CuentaCreada {
    +id_usuario: int
    +nombre_usuario: str
    +codigo_activacion: str
}
class cuenta_py {
    <<module>>
    +generar_codigo_de_activacion(ahora)
    +codigo_de_activacion_valido(registro, codigo, ahora)
    +obtener_base_del_nombre_usuario(persona, dominios)
    +elegir_nombre_de_usuario_disponible(base, ocupados)
    +version_cuenta(cuenta) str
    +validar_nombre_usuario(nombre) str
    +validar_clave(clave) str
    +proteger_administradores(cuentas, actual, nueva, actor)
}
UsuarioSistema ..> EstadoCuenta
cuenta_py ..> UsuarioSistema : reglas de cuenta
```

Las relaciones y métodos de esta figura son propuestos. Las firmas exactas de las funciones existentes y su eventual traslado deben confirmarse durante la integración.

#### Fragmento orientativo de la nueva entidad

```python
from dataclasses import dataclass, field
from datetime import datetime

from dominio.compartido.codigos import Codigo
from dominio.gestion_personas_usuarios.rol import Rol


class EstadoCuenta(Codigo):
    ACTIVA = 'ACTIVA'
    INACTIVA = 'INACTIVA'
    BLOQUEADA = 'BLOQUEADA'


@dataclass(kw_only=True)
class UsuarioSistema:
    id_usuario: int
    dni_persona: str
    nombre_usuario: str
    rol: Rol
    contrasena_hash: str = field(repr=False)
    estado_cuenta: EstadoCuenta = EstadoCuenta.ACTIVA
    debe_cambiar_clave: bool = False
    ultimo_acceso: datetime | None = None
```

Este fragmento muestra la estructura de la entidad. No reemplaza `cuenta.py` ni implementa todavía las validaciones, transiciones y casos de uso existentes.

En la primera propuesta se consideraron los métodos `activar()`, `desactivar()`, `bloquear()` y `desbloquear()`. La segunda revisión plantea agruparlos en `cambiar_estado()` para evitar métodos que únicamente asignan un valor. Se debe elegir una sola representación, siempre que se conserven las restricciones de cada transición.

`cambiar_clave()` debe manejar el hash y los indicadores de cambio obligatorio según las reglas vigentes; el servicio sigue coordinando la validación de la contraseña, su almacenamiento y el cierre de sesiones cuando corresponda.

### 5.4. Destino de las ocho funciones actuales de `cuenta.py`

| Función | Ubicación en el diseño objetivo |
|---|---|
| `generar_codigo_de_activacion()` | Función de `cuenta.py`; se utiliza durante el registro y el restablecimiento. |
| `codigo_de_activacion_valido()` | Candidata a convertirse en `UsuarioSistema.validar_codigo_de_activacion()`, si la entidad dispone de todos los datos necesarios. Mientras tanto, conservar como función. |
| `obtener_base_del_nombre_usuario()` | Función de `cuenta.py`, independiente de una cuenta ya registrada. |
| `elegir_nombre_de_usuario_disponible()` | Función de `cuenta.py`; opera sobre los nombres ocupados proporcionados por el servicio. |
| `version_cuenta()` | Candidata a convertirse en método de `UsuarioSistema` o mantenerse como función; debe considerar también el estado de la persona. |
| `validar_nombre_usuario()` | Función reutilizable de `cuenta.py`. |
| `validar_clave()` | Función reutilizable de `cuenta.py`. |
| `proteger_administradores()` | Función de dominio de `cuenta.py`; requiere información de varias cuentas. |

La protección del último administrador no es una regla de una cuenta aislada. El servicio obtiene las cuentas necesarias dentro de una transacción, invoca la regla y solo persiste los cambios si la operación es válida.

La segunda propuesta también mencionó `restablecer_credenciales(huella)` como posible método de la entidad. Su firma y necesidad deben revisarse con el mecanismo actual de activación y restablecimiento. No se debe introducir un método sin uso únicamente para completar el UML.

Por eso, en el gráfico anterior se conservan las ocho funciones actuales y se deja explícitamente pendiente el traslado de las dos funciones candidatas. No se duplicarán como funciones y métodos definitivos si ambos realizan exactamente la misma tarea.

### 5.5. `acceso.py`

Adaptar `CuentaAcceso` para contener una referencia a `UsuarioSistema`. De esta forma, no se repiten todos los datos de la cuenta.

```mermaid
classDiagram
direction LR
class CuentaAcceso {
    +usuario: UsuarioSistema
    +estado_persona: EstadoPersona
    +nombres: str
    +apellidos: str
    +permisos: frozenset
    +puede_acceder() bool
    +tiene_permiso(codigo) bool
}
class UsuarioSistema {
    +id_usuario: int
    +dni_persona: str
    +nombre_usuario: str
    +rol: Rol
    +estado_cuenta: EstadoCuenta
}
CuentaAcceso --> "1" UsuarioSistema : usuario
```

- `UsuarioSistema` representa los datos de la cuenta registrada.
- `CuentaAcceso` reúne la información necesaria para autenticar y autorizar a esa persona.
- `exigir_permiso()` se mantiene en `acceso.py`; se debe revisar su compatibilidad con los servicios que actualmente reciben diccionarios.

La adaptación requiere revisar los servicios y controladores que utilizan atributos de `CuentaAcceso` directamente. Se deben conservar las propiedades derivadas y la versión de credenciales que se utilizan para controlar la vigencia del acceso.

### 5.6. `sesion.py`

Implementar `SesionUsuario` y mantener el control de intentos fallidos en `LimitadorIntentos`.

```mermaid
classDiagram
direction TB
class SesionUsuario {
    +id_sesion: str
    +id_usuario: int
    +fecha_inicio: datetime
    +ultima_actividad: datetime
    +fecha_cierre: datetime
    +esta_vigente(ahora) bool
    +registrar_actividad(ahora) None
    +cerrar(ahora) None
}
class LimitadorIntentos {
    +maximo: int
    +ventana: timedelta
    +bloqueo: timedelta
    +calcular_minutos_de_bloqueo_restantes(clave) int
    +registrar_intento_de_acceso_fallido(clave) None
    +restablecer_intentos_y_bloqueo(clave) None
}
class AccesoBloqueado {
    <<exception>>
}
class sesion_py {
    <<module>>
    +calcular_huella_del_token_de_sesion(token) str
}
```

La regla de `sesion_vigente()` se trasladaría a `SesionUsuario.esta_vigente()` después de comprobar todos sus parámetros y usos. Se mantienen la duración máxima, el límite de inactividad y el comportamiento de actualización de actividad. El repositorio sigue siendo responsable de almacenar los cambios en MySQL.

La función que calcula la huella del token permanece independiente. `LimitadorIntentos` y `AccesoBloqueado` conservan sus responsabilidades actuales.

### 5.7. Contratos de repositorio

Se mantienen las interfaces `IRepositorioPersona`, `IRepositorioCuenta` e `IRepositorioAcceso`, en `contratos_personas_usuarios.py`.

```mermaid
classDiagram
direction TB
class IRepositorioPersona {
    <<interface>>
}
class IRepositorioCuenta {
    <<interface>>
    +registrar_cuenta()
    +registrar_cuenta_administradora_inicial()
    +guardar_cambios_cuenta()
    +consultar_cuentas_con_bloqueo()
    +cerrar_sesiones_de_cuenta()
}
class IRepositorioAcceso {
    <<interface>>
    +registrar_sesion()
    +consultar_sesion()
    +registrar_actividad_sesion()
    +cerrar_sesion()
}
class Persona
class UsuarioSistema
class CuentaAcceso
class SesionUsuario
IRepositorioPersona ..> Persona
IRepositorioCuenta ..> UsuarioSistema
IRepositorioAcceso ..> CuentaAcceso
IRepositorioAcceso ..> SesionUsuario
```

Las operaciones mostradas son una selección relacionada con los cambios propuestos, no un reemplazo de los contratos completos. Se deben mantener sus demás operaciones y adaptar los tipos de retorno únicamente cuando las entidades correspondientes estén integradas.

## 6. Servicios de aplicación: conservación de los casos de uso

### 6.1. `ServicioAplicacionCuenta`

La creación de cuentas, activación, restablecimiento y demás operaciones completas permanecen en el servicio. Este coordina los permisos, las validaciones, los repositorios y las transacciones.

```mermaid
classDiagram
direction LR
class ServicioAplicacionCuenta {
    -repositorio: IRepositorioCuenta
    -dominios_institucionales
    +registrar_cuenta()
    +registrar_cuenta_administradora_inicial()
    +editar_cuenta()
    +activar_cuenta()
    +cambiar_clave_propia()
    +restablecer_clave()
    +consultar_cuenta()
    +tiene_cuenta()
    +consultar_propuesta_cuenta()
    -_proponer_nombre_usuario_disponible()
    -_validar_persona_sin_cuenta()
    -_validar_datos_de_edicion_de_cuenta()
}
class IRepositorioCuenta {
    <<interface>>
}
class UsuarioSistema
class CuentaCreada
ServicioAplicacionCuenta --> IRepositorioCuenta
ServicioAplicacionCuenta ..> UsuarioSistema
ServicioAplicacionCuenta ..> CuentaCreada
```

El servicio conserva las doce operaciones identificadas en la revisión previa, sin contar el constructor. Las firmas se muestran abreviadas para facilitar la lectura.

La diferencia será que el servicio podrá aplicar las reglas de una cuenta mediante un objeto `UsuarioSistema`, en lugar de modificar directamente todos los datos de un diccionario.

### 6.2. Ubicación de las operaciones del sistema

| Operación | Servicio que coordina | Entidad o regla del dominio |
|---|---|---|
| Registrar cuenta | `ServicioAplicacionCuenta` | `UsuarioSistema`, generación del código de activación y nombre de usuario. |
| Registrar primer administrador | `ServicioAplicacionCuenta` | `Persona`, `UsuarioSistema`. |
| Activar cuenta | `ServicioAplicacionCuenta` | Validación del código de activación. |
| Cambiar contraseña propia | `ServicioAplicacionCuenta` | `UsuarioSistema`, validación de la contraseña. |
| Restablecer contraseña | `ServicioAplicacionCuenta` | `UsuarioSistema`, generación del código de activación. |
| Cambiar rol | `ServicioAplicacionCuenta` | `UsuarioSistema`, `Rol`. |
| Cambiar estado | `ServicioAplicacionCuenta` | `UsuarioSistema`, `EstadoCuenta`. |
| Proteger al último administrador | `ServicioAplicacionCuenta` y `ServicioAplicacionPersona` | `proteger_administradores()`. |
| Iniciar sesión | `ServicioAplicacionAcceso` | `CuentaAcceso`. |
| Validar sesión | `ServicioAplicacionAcceso` | `SesionUsuario`. |
| Cerrar sesión | `ServicioAplicacionAcceso` | `SesionUsuario`. |
| Controlar intentos fallidos | `ServicioAplicacionAcceso` | `LimitadorIntentos`. |

## 7. Creación de la primera cuenta administradora

Esta funcionalidad se conserva. No debe convertirse en un método de instancia de `UsuarioSistema`, pues requiere comprobar que la base de datos todavía no tiene cuentas y puede necesitar registrar una persona nueva.

```mermaid
flowchart TD
    A["herramientas/crear_administrador.py"] --> B["ServicioAplicacionCuenta.registrar_cuenta_administradora_inicial()"]
    B --> C["Persona.desde_diccionario(): si se crea una persona"]
    B --> D["cuenta.py: generar_codigo_de_activacion()"]
    B --> U["UsuarioSistema: entidad propuesta"]
    B --> E["IRepositorioCuenta"]
    F["RepositorioCuentaSQL"] -. implementa .-> E
    B -. invoca mediante el contrato .-> F
    F --> G[("MySQL")]
```

| Componente | Responsabilidad |
|---|---|
| `herramientas/crear_administrador.py` | Recibe los datos desde la consola y muestra el código de activación. |
| `ServicioAplicacionCuenta` | Valida los datos y coordina el registro inicial. |
| `Persona` | Valida los datos institucionales cuando se necesita registrar una persona nueva. |
| `UsuarioSistema` | Representa la cuenta administradora en el diseño propuesto. |
| `cuenta.py` | Genera el código de activación y aplica las reglas de cuenta que correspondan. |
| `IRepositorioCuenta` | Declara la operación de registro inicial. |
| `RepositorioCuentaSQL` | Comprueba las condiciones de persistencia y registra la primera cuenta. |

### Reglas que deben conservarse

- La base de datos no debe tener ninguna cuenta registrada.
- La persona asociada debe estar activa.
- La primera cuenta recibe el rol `ADMINISTRADOR`.
- El código de activación vence después de 24 horas, según la revisión anterior.
- Se conserva el bloqueo y la transacción que impiden que dos inicializaciones simultáneas registren la primera cuenta.
- Se mantienen las validaciones, el tratamiento de las credenciales y el comportamiento de activación existentes.

La entidad no sustituye la transacción. El servicio y el repositorio siguen coordinando y garantizando el registro inicial.

## 8. Diagrama de la arquitectura extendida

### 8.1. Vista del paquete de dominio

Esta es la estructura objetivo que debe reflejarse en el UML extendido. Las clases auxiliares permanecen separadas de las entidades conceptuales.

```mermaid
classDiagram
direction TB
class Persona {
    <<abstract>>
}
class Estudiante
class Docente
class Administrativo
class UsuarioSistema
class SesionUsuario
class CuentaAcceso
class CuentaCreada
class LimitadorIntentos
class AccesoBloqueado {
    <<exception>>
}
class PersonaParaPrestamo {
    <<TypedDict>>
}
class Rol {
    <<enumeration>>
}
class TipoPersona {
    <<enumeration>>
}
class EstadoPersona {
    <<enumeration>>
}
class EstadoMatricula {
    <<enumeration>>
}
class EstadoCuenta {
    <<enumeration>>
}
Persona <|-- Estudiante
Persona <|-- Docente
Persona <|-- Administrativo
Persona "1" -- "0..1" UsuarioSistema
UsuarioSistema "1" *-- "0..*" SesionUsuario
CuentaAcceso --> UsuarioSistema
UsuarioSistema ..> EstadoCuenta
UsuarioSistema ..> Rol
Persona ..> EstadoPersona
Persona ..> TipoPersona
Estudiante ..> EstadoMatricula
CuentaAcceso ..> EstadoPersona
```

`CuentaCreada`, `PersonaParaPrestamo`, `LimitadorIntentos` y `AccesoBloqueado` pueden aparecer como elementos auxiliares sin asociaciones ficticias. Las dependencias se deben incluir cuando correspondan a un uso real en el código.

### 8.2. Vista integrada de servicios, dominio y repositorios

La presentación se conecta con los servicios. El siguiente gráfico se concentra en las otras tres capas para facilitar la lectura de las entidades y los contratos.

```mermaid
classDiagram
direction TB
namespace servicios {
    class ServicioAplicacionCuenta
    class ServicioAplicacionAcceso
    class ServicioAplicacionPersona
}
namespace dominio {
    class Persona {
        <<abstract>>
    }
    class Estudiante
    class Docente
    class Administrativo
    class UsuarioSistema
    class CuentaAcceso
    class CuentaCreada
    class SesionUsuario
    class LimitadorIntentos
    class Rol {
        <<enumeration>>
    }
    class IRepositorioCuenta {
        <<interface>>
    }
    class IRepositorioPersona {
        <<interface>>
    }
    class IRepositorioAcceso {
        <<interface>>
    }
}
namespace repositorio {
    class RepositorioCuentaSQL
    class RepositorioPersonaSQL
    class RepositorioAccesoSQL
}
Persona <|-- Estudiante
Persona <|-- Docente
Persona <|-- Administrativo
Persona "1" -- "0..1" UsuarioSistema
UsuarioSistema "1" *-- "0..*" SesionUsuario
UsuarioSistema ..> Rol
CuentaAcceso --> UsuarioSistema
ServicioAplicacionCuenta ..> UsuarioSistema
ServicioAplicacionCuenta ..> CuentaCreada
ServicioAplicacionCuenta --> IRepositorioCuenta
ServicioAplicacionPersona --> IRepositorioPersona
ServicioAplicacionPersona ..> Persona
ServicioAplicacionAcceso --> IRepositorioAcceso
ServicioAplicacionAcceso ..> CuentaAcceso
ServicioAplicacionAcceso ..> SesionUsuario
ServicioAplicacionAcceso --> LimitadorIntentos
IRepositorioCuenta <|.. RepositorioCuentaSQL
IRepositorioPersona <|.. RepositorioPersonaSQL
IRepositorioAcceso <|.. RepositorioAccesoSQL
```

### 8.3. Correspondencia entre diagramas y código

| Elemento | Modelo conceptual | Arquitectura extendida | Código objetivo |
|---|:---:|:---:|---|
| `Persona`, `Estudiante`, `Docente`, `Administrativo` | Sí | Sí | `persona.py` |
| `TipoPersona`, `EstadoPersona`, `EstadoMatricula` | Sí | Sí | `persona.py` |
| `UsuarioSistema`, `EstadoCuenta` | Sí | Sí | `cuenta.py` |
| `Rol` | Sí | Sí | `rol.py` |
| `SesionUsuario` | Sí | Sí | `sesion.py` |
| `CuentaCreada` | No | Sí | `cuenta.py` |
| `CuentaAcceso` | No | Sí | `acceso.py` |
| `LimitadorIntentos`, `AccesoBloqueado` | No | Sí | `sesion.py` |
| `PersonaParaPrestamo` | No | Sí | `persona.py` |
| Funciones independientes | No | Sí, en módulos cuando aporten a la explicación | Sus respectivos archivos |
| Interfaces de repositorio | No | Sí | `contratos_personas_usuarios.py` |

El modelo conceptual sigue sin mostrar métodos de implementación. La arquitectura extendida muestra las operaciones, dependencias y contratos del código.

## 9. Orden de refactorización

| Orden | Archivo o componente | Acción |
|---:|---|---|
| 1 | `persona.py` | Consolidar la herencia y verificar que la serialización y las validaciones actuales se conserven. |
| 2 | `rol.py` | Mantener los roles y permisos. Ajustar la nomenclatura UML. |
| 3 | `cuenta.py` | Implementar `UsuarioSistema` y `EstadoCuenta`; decidir qué reglas pasan a métodos sin duplicarlas. |
| 4 | `acceso.py` | Adaptar `CuentaAcceso` a `UsuarioSistema` y mantener la autorización existente. |
| 5 | `sesion.py` | Implementar `SesionUsuario` y trasladar las reglas de vigencia sin alterar su comportamiento. |
| 6 | Contratos | Adaptar los tipos de retorno y las firmas necesarias. |
| 7 | Servicios y repositorios | Integrar cada entidad con los casos de uso y la persistencia. |
| 8 | Pruebas | Comprobar la creación de cuentas, activación, cambio de clave, permisos, estados, sesiones y protección del último administrador. |
| 9 | UML | Actualizar atributos, operaciones, dependencias y relaciones conforme a la implementación definitiva. |

Conviene realizar la integración de servicios, repositorios y pruebas después de cada cambio de entidad, en lugar de acumular todos los cambios hasta el final.

### Comprobaciones antes de dar por terminada la refactorización

- [ ] La nueva jerarquía de `Persona` se integra con los servicios y repositorios.
- [ ] El registro y la edición de los tres tipos institucionales conservan sus validaciones.
- [ ] La primera cuenta administradora se registra correctamente y no puede repetirse.
- [ ] La generación y caducidad de códigos de activación se mantienen.
- [ ] La activación y el restablecimiento de contraseña funcionan.
- [ ] Los cambios de rol y estado respetan permisos y restricciones.
- [ ] La protección del último administrador funciona dentro de la transacción.
- [ ] Se conserva el cálculo de la versión de cuenta y el estado de la persona que interviene en él.
- [ ] Las sesiones conservan sus reglas de vigencia, actividad y cierre.
- [ ] Los intentos fallidos y los bloqueos de acceso siguen funcionando.
- [ ] No se mantienen funciones duplicadas ni métodos sin uso añadidos solo para el UML.
- [ ] Los nombres, atributos, firmas y relaciones del UML extendido corresponden al código final.

## 10. Decisiones y estado de la propuesta

Se adopta `cambiar_estado()` como alternativa preferida a los cuatro métodos individuales de cambio de estado, sujeta a verificar las transiciones reales. Se mantienen provisionalmente `codigo_de_activacion_valido()` y `version_cuenta()` como funciones hasta confirmar que pueden trasladarse a la entidad sin perder información ni validaciones. Esta precisión reúne las dos propuestas anteriores, que planteaban ambas posibilidades.

No se ha realizado ningún cambio en los archivos Python, SQL ni MDJ. Los diagramas representan el diseño que se pretende alcanzar, no una confirmación de que la refactorización ya exista. Las firmas abreviadas y los métodos nuevos deben contrastarse con la versión más reciente del proyecto antes de implementarlos.

El documento reúne las dos últimas revisiones de la conversación y el texto compartido en `Texto pegado(5).txt`. No sustituye una nueva revisión funcional del proyecto actualizado.

> Los diagramas están escritos en Mermaid. Se pueden visualizar en un visor Markdown compatible, como GitHub o una extensión de vista previa de Mermaid para VS Code.
