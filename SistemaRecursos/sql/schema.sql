-- Estructura del sistema de prestamos de recursos para MySQL 8.
-- Crea prestamos_escuela para una instalación nueva. Los datos ficticios se cargan con datos_prueba.sql.
-- Esquema vigente para instalar el sistema desde cero.
-- Incluye roles fijos, sanciones por gravedad, sesiones, mantenimientos, ampliaciones,
-- y auditoría en historial_estado. Importa el archivo completo en una base nueva.
-- CREATE TABLE IF NOT EXISTS no modifica la estructura de tablas ya existentes.
SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS prestamos_escuela
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE prestamos_escuela;

-- ESTRUCTURA DE TABLAS

-- 1. PERSONAS Y USUARIOS

CREATE TABLE IF NOT EXISTS persona (
  dni        VARCHAR(8) PRIMARY KEY CHECK (dni REGEXP '^[0-9]{8}$'),
  nombres    VARCHAR(100) NOT NULL,
  apellidos  VARCHAR(100) NOT NULL,
  telefono   VARCHAR(20),
  correo     VARCHAR(120) NOT NULL CHECK (CHAR_LENGTH(TRIM(correo)) > 0),
  estado     ENUM('ACTIVA','INACTIVA') NOT NULL DEFAULT 'ACTIVA',
  CONSTRAINT uq_persona_correo UNIQUE (correo),
  INDEX idx_persona_apellidos_nombres (apellidos, nombres)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS estudiante (
  dni               VARCHAR(8) PRIMARY KEY,
  cui               VARCHAR(8) NOT NULL CHECK (cui REGEXP '^[0-9]{8}$'),
  ciclo             INT CHECK (ciclo > 0),
  estado_matricula  ENUM('VIGENTE','NO_VIGENTE') NOT NULL DEFAULT 'VIGENTE',
  CONSTRAINT uq_estudiante_cui UNIQUE (cui),
  FOREIGN KEY (dni) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS docente (
  dni                     VARCHAR(8) PRIMARY KEY,
  codigo_docente          VARCHAR(20) NOT NULL UNIQUE,
  departamento_academico  VARCHAR(100) NOT NULL,
  facultad                VARCHAR(100) NOT NULL,
  escuela_profesional     VARCHAR(100) NOT NULL,
  FOREIGN KEY (dni) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS administrativo (
  dni              VARCHAR(8) PRIMARY KEY,
  codigo_empleado  VARCHAR(20) NOT NULL UNIQUE,
  area             VARCHAR(100) NOT NULL,
  FOREIGN KEY (dni) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS usuario_sistema (
  id_usuario      INT AUTO_INCREMENT PRIMARY KEY,
  dni_persona     VARCHAR(8) NOT NULL UNIQUE,
  nombre_usuario  VARCHAR(50) NOT NULL UNIQUE,
  contrasena_hash VARCHAR(255) NOT NULL,
  debe_cambiar_clave BOOLEAN NOT NULL DEFAULT FALSE,
  rol             ENUM('USUARIO','ENCARGADO_PRESTAMOS','ADMINISTRADOR') NOT NULL DEFAULT 'USUARIO',
  estado_cuenta   ENUM('ACTIVA','INACTIVA','BLOQUEADA') NOT NULL DEFAULT 'ACTIVA',
  ultimo_acceso   DATETIME,
  FOREIGN KEY (dni_persona) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

-- 2. RECURSOS Y BIENES

CREATE TABLE IF NOT EXISTS categoria_recurso (
  id_categoria  INT AUTO_INCREMENT PRIMARY KEY,
  nombre        VARCHAR(80) NOT NULL UNIQUE,
  descripcion   VARCHAR(255)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS recurso (
  id_recurso        INT AUTO_INCREMENT PRIMARY KEY,
  id_categoria  INT NOT NULL,
  nombre            VARCHAR(120) NOT NULL,
  marca             VARCHAR(80),
  modelo            VARCHAR(80),
  descripcion       VARCHAR(255),
  INDEX idx_recurso_nombre (nombre),
  INDEX idx_recurso_marca_modelo (marca, modelo),
  FOREIGN KEY (id_categoria) REFERENCES categoria_recurso(id_categoria)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bien_material (
  id_bien            INT AUTO_INCREMENT PRIMARY KEY,
  id_recurso     INT NOT NULL,
  codigo_inventario  VARCHAR(40) NOT NULL UNIQUE,
  identificador_sistema VARCHAR(20) NOT NULL,
  numero_serie       VARCHAR(60),
  fecha_adquisicion  DATE NULL,
  fecha_registro     DATETIME NOT NULL DEFAULT (UTC_TIMESTAMP()),
  estado             ENUM('DISPONIBLE','PRESTADO','RESERVADO','DANADO','MANTENIMIENTO','PERDIDO')
                     NOT NULL DEFAULT 'DISPONIBLE',
  ubicacion          VARCHAR(120),
  descripcion_bien   VARCHAR(255) NULL,
  INDEX idx_bien_estado_recurso_codigo (estado, id_recurso, codigo_inventario),
  INDEX idx_bien_recurso_codigo (id_recurso, codigo_inventario),
  UNIQUE KEY uq_bien_identificador_sistema (identificador_sistema),
  UNIQUE KEY uq_bien_recurso (id_recurso, id_bien),
  FOREIGN KEY (id_recurso) REFERENCES recurso(id_recurso)
) ENGINE=InnoDB;



-- 3. CONTROL: REGLAS DEL SERVICIO

CREATE TABLE IF NOT EXISTS configuracion_general (
  id_configuracion TINYINT PRIMARY KEY CHECK (id_configuracion=1),
  hora_apertura TIME NOT NULL,
  hora_cierre TIME NOT NULL,
  dias_atencion TINYINT UNSIGNED NOT NULL DEFAULT 31 CHECK (dias_atencion BETWEEN 1 AND 127),
  plazo_espera INT NOT NULL,
  unidad_espera ENUM('HORAS','DIAS') NOT NULL DEFAULT 'DIAS',
  plazo_retiro INT NOT NULL,
  unidad_retiro ENUM('HORAS','DIAS') NOT NULL DEFAULT 'HORAS',
  dias_leve INT NOT NULL DEFAULT 14 CHECK (dias_leve BETWEEN 1 AND 3650),
  dias_grave INT NOT NULL DEFAULT 180 CHECK (dias_grave BETWEEN 1 AND 3650),
  dias_espera_perdida INT NOT NULL DEFAULT 7 CHECK (dias_espera_perdida BETWEEN 1 AND 365),
  CHECK (hora_apertura >= '00:00:00' AND hora_apertura < hora_cierre AND hora_cierre < '24:00:00'),
  CHECK (plazo_espera BETWEEN 1 AND CASE WHEN unidad_espera='HORAS' THEN 720 ELSE 30 END),
  CHECK (plazo_retiro BETWEEN 1 AND CASE WHEN unidad_retiro='HORAS' THEN 720 ELSE 30 END)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS limite_articulos_prestamo (
  tipo_persona      ENUM('ESTUDIANTE','DOCENTE','ADMINISTRATIVO') PRIMARY KEY,
  maximo_articulos  INT NULL CHECK (maximo_articulos > 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS politica_prestamo (
  id_politica               INT AUTO_INCREMENT PRIMARY KEY,
  tipo_persona              ENUM('ESTUDIANTE','DOCENTE','ADMINISTRATIVO') NOT NULL,
  id_categoria            INT NOT NULL,
  plazo_maximo              INT NOT NULL CHECK (plazo_maximo > 0),
  unidad_plazo              ENUM('HORAS','DIAS') NOT NULL,
  permite_salida            BOOLEAN NOT NULL DEFAULT FALSE,
  vigente                   BOOLEAN NOT NULL DEFAULT TRUE,
  categoria_vigente         INT GENERATED ALWAYS AS (CASE WHEN vigente THEN id_categoria ELSE NULL END) STORED,
  UNIQUE KEY uq_politica_persona_categoria_vigente (tipo_persona, categoria_vigente),
  FOREIGN KEY (id_categoria) REFERENCES categoria_recurso(id_categoria)
) ENGINE=InnoDB;

-- 4. PRESTAMOS, RESERVAS Y DEVOLUCIONES

CREATE TABLE IF NOT EXISTS prestamo (
  id_prestamo       INT AUTO_INCREMENT PRIMARY KEY,
  dni_persona    VARCHAR(8) NOT NULL,
  dni_encargado  VARCHAR(8) NOT NULL,
  tipo_prestamo     ENUM('INDIVIDUAL','GRUPAL') NOT NULL DEFAULT 'INDIVIDUAL',
  fecha_solicitud   DATETIME NOT NULL,
  fecha_entrega     DATETIME,
  estado            ENUM('ACTIVO','VENCIDO','DEVUELTO','PARCIALMENTE_DEVUELTO','REGULARIZADO') NOT NULL DEFAULT 'ACTIVO',
  observaciones     VARCHAR(255),
  INDEX idx_prestamo_fecha_id (fecha_entrega, id_prestamo),
  FOREIGN KEY (dni_persona)   REFERENCES persona(dni) ON UPDATE CASCADE,
  FOREIGN KEY (dni_encargado) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS detalle_prestamo (
  id_detalle INT AUTO_INCREMENT PRIMARY KEY,
  id_prestamo INT NOT NULL,
  id_bien INT NOT NULL,
  id_politica INT NOT NULL,
  fecha_limite_devolucion DATETIME NOT NULL,
  ampliado BOOLEAN NOT NULL DEFAULT FALSE,
  condicion_entrega ENUM('BUENO','DANADO') NOT NULL DEFAULT 'BUENO',
  observaciones_entrega VARCHAR(255),
  fecha_devolucion DATETIME NULL,
  fecha_regularizacion DATETIME NULL,
  CHECK (fecha_regularizacion IS NULL OR fecha_devolucion IS NULL),
  dni_encargado_devolucion VARCHAR(8) NULL,
  condicion_devolucion ENUM('BUENO','DANADO') NULL,
  observaciones_devolucion VARCHAR(255) NULL,
  bien_pendiente INT GENERATED ALWAYS AS (
    CASE WHEN fecha_devolucion IS NULL AND fecha_regularizacion IS NULL THEN id_bien ELSE NULL END
  ) STORED,
  UNIQUE KEY uq_bien_pendiente (bien_pendiente),
  UNIQUE (id_prestamo,id_bien),
  INDEX idx_detalle_vencimiento(fecha_devolucion,fecha_limite_devolucion,id_prestamo),
  CHECK (
    (fecha_devolucion IS NULL AND condicion_devolucion IS NULL
      AND observaciones_devolucion IS NULL)
    OR (fecha_devolucion IS NOT NULL AND condicion_devolucion IS NOT NULL)
  ),
  FOREIGN KEY (id_prestamo) REFERENCES prestamo(id_prestamo) ON DELETE CASCADE,
  FOREIGN KEY (id_bien) REFERENCES bien_material(id_bien),
  FOREIGN KEY (id_politica) REFERENCES politica_prestamo(id_politica),
  FOREIGN KEY (dni_encargado_devolucion) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS participante_prestamo (
  id_participante   INT AUTO_INCREMENT PRIMARY KEY,
  id_prestamo       INT NOT NULL,
  dni_persona    VARCHAR(8) NOT NULL,
  UNIQUE (id_prestamo, dni_persona),
  INDEX idx_participante_persona_prestamo (dni_persona, id_prestamo),
  FOREIGN KEY (id_prestamo)     REFERENCES prestamo(id_prestamo) ON DELETE CASCADE,
  FOREIGN KEY (dni_persona)  REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reserva (
  id_reserva        INT AUTO_INCREMENT PRIMARY KEY,
  dni_persona    VARCHAR(8) NOT NULL,
  fecha_solicitud   DATETIME NOT NULL,
  fecha_requerida   DATETIME NOT NULL,
  fecha_preparacion DATETIME NULL,
  fecha_limite_vencimiento DATETIME NULL,
  observaciones     VARCHAR(220) NOT NULL DEFAULT '',
  salida_solicitada BOOLEAN NOT NULL DEFAULT FALSE,
  id_prestamo_ref   INT NULL,
  participantes JSON NULL,
  estado            ENUM('EN_ESPERA','LISTA_PARA_RETIRO','ATENDIDA','CANCELADA','EXPIRADA','RECHAZADA') NOT NULL DEFAULT 'EN_ESPERA',
  UNIQUE KEY uq_reserva_prestamo (id_prestamo_ref),
  INDEX idx_reserva_persona_estado (dni_persona,estado),
  INDEX idx_reserva_vencimiento (estado,fecha_limite_vencimiento,id_reserva),
  FOREIGN KEY (dni_persona) REFERENCES persona(dni) ON UPDATE CASCADE,
  CONSTRAINT fk_reserva_prestamo FOREIGN KEY (id_prestamo_ref) REFERENCES prestamo(id_prestamo)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS detalle_reserva (
  id_detalle_reserva INT AUTO_INCREMENT PRIMARY KEY,
  id_reserva         INT NOT NULL,
  id_recurso         INT NOT NULL,
  id_bien            INT NULL,
  INDEX idx_detalle_reserva_recurso (id_recurso,id_reserva),
  FOREIGN KEY (id_reserva) REFERENCES reserva(id_reserva) ON DELETE CASCADE,
  FOREIGN KEY (id_recurso) REFERENCES recurso(id_recurso),
  CONSTRAINT fk_detalle_reserva_bien_recurso FOREIGN KEY (id_recurso, id_bien)
    REFERENCES bien_material(id_recurso, id_bien)
) ENGINE=InnoDB;

-- 5. CONTROL: SANCIONES

CREATE TABLE IF NOT EXISTS sancion (
  id_sancion         INT AUTO_INCREMENT PRIMARY KEY,
  id_detalle         INT NOT NULL,
  causa              ENUM('RETRASO','DANIO','PERDIDA','SALIDA_NO_AUTORIZADA','CUSTODIA') NOT NULL,
  motivo             VARCHAR(255) NOT NULL,
  fecha              DATETIME NOT NULL,
  estado             ENUM('ACTIVA','CUMPLIDA','LEVANTADA','ANULADA') NOT NULL DEFAULT 'ACTIVA',
  fecha_cierre          DATETIME NULL,
  dni_cierre            VARCHAR(8) NULL,
  justificacion_cierre  VARCHAR(255) NULL,
  gravedad ENUM('LEVE','GRAVE','MUY_GRAVE') NOT NULL DEFAULT 'LEVE',
  dias_leve INT NOT NULL DEFAULT 14,
  dias_grave INT NOT NULL DEFAULT 180,
  dias_espera_perdida INT NOT NULL DEFAULT 7,
  fecha_inicio_nivel DATETIME NULL,
  fecha_fin DATETIME NULL,
  fecha_revision DATETIME NULL,
  fecha_regularizacion DATETIME NULL,
  tipo_regularizacion ENUM('DEVOLUCION','RECUPERACION','REPARACION','REPOSICION','VERIFICACION') NULL,
  dni_regularizacion VARCHAR(8) NULL,
  observacion_regularizacion VARCHAR(255) NULL,
  id_bien_reposicion INT NULL,
  fecha_recuperacion_original DATETIME NULL,
  FOREIGN KEY (dni_regularizacion) REFERENCES persona(dni) ON UPDATE CASCADE,
  FOREIGN KEY (id_bien_reposicion) REFERENCES bien_material(id_bien),
  FOREIGN KEY (dni_cierre) REFERENCES persona(dni) ON UPDATE CASCADE,
  FOREIGN KEY (id_detalle) REFERENCES detalle_prestamo(id_detalle),
  activa_unica TINYINT GENERATED ALWAYS AS (CASE WHEN estado='ACTIVA' THEN 1 ELSE NULL END) STORED,
  UNIQUE KEY uq_sancion_activa_detalle (id_detalle,activa_unica),
  CONSTRAINT ck_sancion_cierre CHECK (
    (estado='ACTIVA' AND fecha_cierre IS NULL) OR (estado<>'ACTIVA' AND fecha_cierre IS NOT NULL)
  ),
  CONSTRAINT ck_sancion_levantada CHECK (estado<>'LEVANTADA' OR fecha_regularizacion IS NOT NULL),
  CONSTRAINT ck_sancion_cumplida CHECK (
    estado<>'CUMPLIDA' OR (gravedad<>'MUY_GRAVE' AND fecha_regularizacion IS NOT NULL
      AND fecha_fin IS NOT NULL AND fecha_cierre>=fecha_fin)
  ),
  CONSTRAINT ck_sancion_muy_grave CHECK (gravedad<>'MUY_GRAVE' OR fecha_fin IS NULL)
) ENGINE=InnoDB;

-- 6. HISTORIALES

CREATE TABLE IF NOT EXISTS historial_estado (
  id_historial_estado  INT AUTO_INCREMENT PRIMARY KEY,
  entidad              ENUM('BIEN_MATERIAL','RESERVA','SANCION','PRESTAMO','CONFIGURACION_SANCIONES','TIPO_PERSONA','AUTORIZACION_PROPIA','RECTIFICACION_DEVOLUCION','CUENTA','INCIDENCIA_HISTORICA','PERSONA') NOT NULL,
  id_entidad           INT NULL,
  estado_anterior      VARCHAR(30),
  estado_nuevo         VARCHAR(30) NOT NULL,
  fecha                DATETIME NOT NULL,
  observacion          VARCHAR(255),
  dni_responsable   VARCHAR(8),
  dni_objetivo        VARCHAR(8) NULL,
  datos               JSON NULL,
  INDEX (entidad, id_entidad),
  INDEX idx_historial_dni_objetivo (entidad, dni_objetivo),
  FOREIGN KEY (dni_responsable) REFERENCES persona(dni) ON UPDATE CASCADE,
  CONSTRAINT fk_historial_dni_objetivo FOREIGN KEY (dni_objetivo) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

-- 7. SESIONES Y SOLICITUDES DE AMPLIACION

CREATE TABLE IF NOT EXISTS sesion_usuario (
  id_sesion         CHAR(64) PRIMARY KEY,
  id_usuario        INT NOT NULL,
  fecha_inicio      DATETIME NOT NULL,
  ultima_actividad  DATETIME NOT NULL,
  fecha_cierre      DATETIME NULL,
  INDEX idx_sesion_usuario (id_usuario, fecha_cierre),
  FOREIGN KEY (id_usuario) REFERENCES usuario_sistema(id_usuario) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS solicitud_ampliacion (
  id_solicitud            INT AUTO_INCREMENT PRIMARY KEY,
  id_prestamo             INT NOT NULL,
  id_detalle              INT NOT NULL,
  dni_solicitante         VARCHAR(8) NOT NULL,
  cantidad                INT NOT NULL CHECK (cantidad > 0),
  unidad                  ENUM('HORAS','DIAS') NOT NULL,
  motivo                  VARCHAR(255) NOT NULL,
  fecha_solicitud         DATETIME NOT NULL,
  fecha_limite_anterior   DATETIME NOT NULL,
  estado                  ENUM('PENDIENTE','APROBADA','RECHAZADA') NOT NULL DEFAULT 'PENDIENTE',
  fecha_resolucion        DATETIME NULL,
  dni_resolucion          VARCHAR(8) NULL,
  fecha_limite_nueva      DATETIME NULL,
  observacion_resolucion  VARCHAR(255) NULL,
  pendiente               TINYINT GENERATED ALWAYS AS (IF(estado='PENDIENTE', 1, NULL)) STORED,
  UNIQUE KEY uq_solicitud_pendiente (id_detalle, pendiente),
  INDEX idx_solicitud_estado (estado, fecha_solicitud),
  FOREIGN KEY (id_prestamo) REFERENCES prestamo(id_prestamo),
  FOREIGN KEY (id_detalle) REFERENCES detalle_prestamo(id_detalle),
  FOREIGN KEY (dni_solicitante) REFERENCES persona(dni) ON UPDATE CASCADE,
  FOREIGN KEY (dni_resolucion) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;
