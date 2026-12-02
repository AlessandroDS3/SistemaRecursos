-- VERSION CORREGIDA: SIN LEAST(), comparaciones de fechas numericas.
-- SISTEMA DE PRESTAMOS DE RECURSOS - CARGA DE DEMOSTRACION V9 - HORARIOS CORREGIDOS (MySQL 8)
-- Operaciones simuladas distribuidas entre Quisocala y Mamani Salazar.
-- 48 estudiantes del VI ciclo, 6 docentes, 2 administrativos (1 de directorio y 1 ficticio).
-- 20 recursos y 30 unidades inventariadas: 9 prestadas, 1 reservada, 20 disponibles.
-- En horario: 7 bienes con plazo vigente y 2 vencidos; los prestamos por horas pueden vencer al cierre.
-- Prestamo grupal mixto, devolucion parcial y seis prestamos historicos de estudiantes.
-- Los nombres y correos de estudiantes/docentes provienen de las listas suministradas.
-- Raquel se incorpora con los datos del directorio previamente consultado.
-- 13 CUI se asignaron por orden alfabetico y requieren confirmacion individual.
-- Los DNI, codigos de empleado/docente, claves y operaciones son ficticios.
-- Matricula vigente asumida para los estudiantes; telefonos sin datos (NULL).
-- Solo para pruebas locales. No enviar mensajes a los correos institucionales
-- ni usar estos datos o credenciales en produccion.
-- Ejecutar completo sobre una base nueva o vacia. No borra datos existentes.
-- Si desea reconstruir la base de pruebas, y SOLO si acepta perder sus datos:
-- DROP DATABASE IF EXISTS prestamos_escuela_pruebas;
-- Ejecutar esa sentencia por separado. Si falla una carga: ROLLBACK;
--
-- ACCESOS LOCALES: nombre de usuario = correo registrado en persona.
-- Clave comun de prueba (todos los roles): UsuarioPrueba2026!
-- cquisocalac@unsa.edu.pe y jgutierrezca@unsa.edu.pe: ADMINISTRADOR.
-- dmamanisal@unsa.edu.pe: ENCARGADO_PRESTAMOS.
-- Se conservan los roles de Raquel y Mariana.
-- Las cuentas de prueba tienen debe_cambiar_clave=FALSE.

SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS prestamos_escuela_pruebas
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE prestamos_escuela_pruebas;

-- 1. PERSONAS Y USUARIOS
CREATE TABLE IF NOT EXISTS persona (
  dni VARCHAR(8) PRIMARY KEY CHECK (dni REGEXP '^[0-9]{8}$'),
  nombres VARCHAR(100) NOT NULL,
  apellidos VARCHAR(100) NOT NULL,
  telefono VARCHAR(20),
  correo VARCHAR(120) NOT NULL CHECK (CHAR_LENGTH(TRIM(correo)) > 0),
  estado ENUM('ACTIVA','INACTIVA') NOT NULL DEFAULT 'ACTIVA',
  CONSTRAINT uq_persona_correo UNIQUE (correo),
  INDEX idx_persona_apellidos_nombres (apellidos, nombres)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS estudiante (
  dni VARCHAR(8) PRIMARY KEY,
  cui VARCHAR(8) NOT NULL CHECK (cui REGEXP '^[0-9]{8}$'),
  ciclo INT CHECK (ciclo > 0),
  estado_matricula ENUM('VIGENTE','NO_VIGENTE') NOT NULL DEFAULT 'VIGENTE',
  CONSTRAINT uq_estudiante_cui UNIQUE (cui),
  FOREIGN KEY (dni) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS docente (
  dni VARCHAR(8) PRIMARY KEY,
  codigo_docente VARCHAR(20) NOT NULL UNIQUE,
  departamento_academico VARCHAR(100) NOT NULL,
  facultad VARCHAR(100) NOT NULL,
  escuela_profesional VARCHAR(100) NOT NULL,
  FOREIGN KEY (dni) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS administrativo (
  dni VARCHAR(8) PRIMARY KEY,
  codigo_empleado VARCHAR(20) NOT NULL UNIQUE,
  area VARCHAR(100) NOT NULL,
  FOREIGN KEY (dni) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS usuario_sistema (
  id_usuario INT AUTO_INCREMENT PRIMARY KEY,
  dni_persona VARCHAR(8) NOT NULL UNIQUE,
  nombre_usuario VARCHAR(50) NOT NULL UNIQUE,
  contrasena_hash VARCHAR(255) NOT NULL,
  debe_cambiar_clave BOOLEAN NOT NULL DEFAULT FALSE,
  rol ENUM('USUARIO','ENCARGADO_PRESTAMOS','ADMINISTRADOR') NOT NULL DEFAULT 'USUARIO',
  estado_cuenta ENUM('ACTIVA','INACTIVA','BLOQUEADA') NOT NULL DEFAULT 'ACTIVA',
  ultimo_acceso DATETIME,
  FOREIGN KEY (dni_persona) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

-- 2. RECURSOS Y BIENES
CREATE TABLE IF NOT EXISTS categoria_recurso (
  id_categoria INT AUTO_INCREMENT PRIMARY KEY,
  nombre VARCHAR(80) NOT NULL UNIQUE,
  descripcion VARCHAR(255)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS recurso (
  id_recurso INT AUTO_INCREMENT PRIMARY KEY,
  id_categoria INT NOT NULL,
  nombre VARCHAR(120) NOT NULL,
  marca VARCHAR(80),
  modelo VARCHAR(80),
  descripcion VARCHAR(255),
  INDEX idx_recurso_nombre (nombre),
  INDEX idx_recurso_marca_modelo (marca, modelo),
  FOREIGN KEY (id_categoria) REFERENCES categoria_recurso(id_categoria)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bien_material (
  id_bien INT AUTO_INCREMENT PRIMARY KEY,
  id_recurso INT NOT NULL,
  codigo_inventario VARCHAR(40) NOT NULL UNIQUE,
  identificador_sistema VARCHAR(20) NOT NULL,
  numero_serie VARCHAR(60),
  fecha_adquisicion DATE NULL,
  fecha_registro DATETIME NOT NULL DEFAULT (UTC_TIMESTAMP()),
  estado ENUM('DISPONIBLE','PRESTADO','RESERVADO','DANADO','MANTENIMIENTO','PERDIDO') NOT NULL DEFAULT 'DISPONIBLE',
  ubicacion VARCHAR(120),
  descripcion_bien VARCHAR(255) NULL,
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
  tipo_persona ENUM('ESTUDIANTE','DOCENTE','ADMINISTRATIVO') PRIMARY KEY,
  maximo_articulos INT NULL CHECK (maximo_articulos > 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS politica_prestamo (
  id_politica INT AUTO_INCREMENT PRIMARY KEY,
  tipo_persona ENUM('ESTUDIANTE','DOCENTE','ADMINISTRATIVO') NOT NULL,
  id_categoria INT NOT NULL,
  plazo_maximo INT NOT NULL CHECK (plazo_maximo > 0),
  unidad_plazo ENUM('HORAS','DIAS') NOT NULL,
  permite_salida BOOLEAN NOT NULL DEFAULT FALSE,
  vigente BOOLEAN NOT NULL DEFAULT TRUE,
  categoria_vigente INT GENERATED ALWAYS AS (CASE WHEN vigente THEN id_categoria ELSE NULL END) STORED,
  UNIQUE KEY uq_politica_persona_categoria_vigente (tipo_persona, categoria_vigente),
  FOREIGN KEY (id_categoria) REFERENCES categoria_recurso(id_categoria)
) ENGINE=InnoDB;

-- 4. PRESTAMOS, RESERVAS Y DEVOLUCIONES
CREATE TABLE IF NOT EXISTS prestamo (
  id_prestamo INT AUTO_INCREMENT PRIMARY KEY,
  dni_persona VARCHAR(8) NOT NULL,
  dni_encargado VARCHAR(8) NOT NULL,
  tipo_prestamo ENUM('INDIVIDUAL','GRUPAL') NOT NULL DEFAULT 'INDIVIDUAL',
  fecha_solicitud DATETIME NOT NULL,
  fecha_entrega DATETIME,
  estado ENUM('ACTIVO','VENCIDO','DEVUELTO','PARCIALMENTE_DEVUELTO','REGULARIZADO') NOT NULL DEFAULT 'ACTIVO',
  observaciones VARCHAR(255),
  INDEX idx_prestamo_fecha_id (fecha_entrega, id_prestamo),
  FOREIGN KEY (dni_persona) REFERENCES persona(dni) ON UPDATE CASCADE,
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
    (fecha_devolucion IS NULL AND condicion_devolucion IS NULL AND observaciones_devolucion IS NULL)
    OR (fecha_devolucion IS NOT NULL AND condicion_devolucion IS NOT NULL)
  ),
  FOREIGN KEY (id_prestamo) REFERENCES prestamo(id_prestamo) ON DELETE CASCADE,
  FOREIGN KEY (id_bien) REFERENCES bien_material(id_bien),
  FOREIGN KEY (id_politica) REFERENCES politica_prestamo(id_politica),
  FOREIGN KEY (dni_encargado_devolucion) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS participante_prestamo (
  id_participante INT AUTO_INCREMENT PRIMARY KEY,
  id_prestamo INT NOT NULL,
  dni_persona VARCHAR(8) NOT NULL,
  UNIQUE (id_prestamo, dni_persona),
  INDEX idx_participante_persona_prestamo (dni_persona, id_prestamo),
  FOREIGN KEY (id_prestamo) REFERENCES prestamo(id_prestamo) ON DELETE CASCADE,
  FOREIGN KEY (dni_persona) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reserva (
  id_reserva INT AUTO_INCREMENT PRIMARY KEY,
  dni_persona VARCHAR(8) NOT NULL,
  fecha_solicitud DATETIME NOT NULL,
  fecha_requerida DATETIME NOT NULL,
  fecha_preparacion DATETIME NULL,
  fecha_limite_vencimiento DATETIME NULL,
  observaciones VARCHAR(220) NOT NULL DEFAULT '',
  salida_solicitada BOOLEAN NOT NULL DEFAULT FALSE,
  id_prestamo_ref INT NULL,
  participantes JSON NULL,
  estado ENUM('EN_ESPERA','LISTA_PARA_RETIRO','ATENDIDA','CANCELADA','EXPIRADA','RECHAZADA') NOT NULL DEFAULT 'EN_ESPERA',
  UNIQUE KEY uq_reserva_prestamo (id_prestamo_ref),
  INDEX idx_reserva_persona_estado (dni_persona,estado),
  INDEX idx_reserva_vencimiento (estado,fecha_limite_vencimiento,id_reserva),
  FOREIGN KEY (dni_persona) REFERENCES persona(dni) ON UPDATE CASCADE,
  CONSTRAINT fk_reserva_prestamo FOREIGN KEY (id_prestamo_ref) REFERENCES prestamo(id_prestamo)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS detalle_reserva (
  id_detalle_reserva INT AUTO_INCREMENT PRIMARY KEY,
  id_reserva INT NOT NULL,
  id_recurso INT NOT NULL,
  id_bien INT NULL,
  INDEX idx_detalle_reserva_recurso (id_recurso,id_reserva),
  FOREIGN KEY (id_reserva) REFERENCES reserva(id_reserva) ON DELETE CASCADE,
  FOREIGN KEY (id_recurso) REFERENCES recurso(id_recurso),
  CONSTRAINT fk_detalle_reserva_bien_recurso FOREIGN KEY (id_recurso, id_bien)
    REFERENCES bien_material(id_recurso, id_bien)
) ENGINE=InnoDB;

-- 5. CONTROL: SANCIONES
CREATE TABLE IF NOT EXISTS sancion (
  id_sancion INT AUTO_INCREMENT PRIMARY KEY,
  id_detalle INT NOT NULL,
  causa ENUM('RETRASO','DANIO','PERDIDA','SALIDA_NO_AUTORIZADA','CUSTODIA') NOT NULL,
  motivo VARCHAR(255) NOT NULL,
  fecha DATETIME NOT NULL,
  estado ENUM('ACTIVA','CUMPLIDA','LEVANTADA','ANULADA') NOT NULL DEFAULT 'ACTIVA',
  fecha_cierre DATETIME NULL,
  dni_cierre VARCHAR(8) NULL,
  justificacion_cierre VARCHAR(255) NULL,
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
  id_historial_estado INT AUTO_INCREMENT PRIMARY KEY,
  entidad ENUM('BIEN_MATERIAL','RESERVA','SANCION','PRESTAMO','CONFIGURACION_SANCIONES','TIPO_PERSONA','AUTORIZACION_PROPIA','RECTIFICACION_DEVOLUCION','CUENTA','INCIDENCIA_HISTORICA','PERSONA') NOT NULL,
  id_entidad INT NULL,
  estado_anterior VARCHAR(30),
  estado_nuevo VARCHAR(30) NOT NULL,
  fecha DATETIME NOT NULL,
  observacion VARCHAR(255),
  dni_responsable VARCHAR(8),
  dni_objetivo VARCHAR(8) NULL,
  datos JSON NULL,
  INDEX (entidad, id_entidad),
  INDEX idx_historial_dni_objetivo (entidad, dni_objetivo),
  FOREIGN KEY (dni_responsable) REFERENCES persona(dni) ON UPDATE CASCADE,
  CONSTRAINT fk_historial_dni_objetivo FOREIGN KEY (dni_objetivo) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

-- 7. SESIONES Y SOLICITUDES DE AMPLIACION
CREATE TABLE IF NOT EXISTS sesion_usuario (
  id_sesion CHAR(64) PRIMARY KEY,
  id_usuario INT NOT NULL,
  fecha_inicio DATETIME NOT NULL,
  ultima_actividad DATETIME NOT NULL,
  fecha_cierre DATETIME NULL,
  INDEX idx_sesion_usuario (id_usuario, fecha_cierre),
  FOREIGN KEY (id_usuario) REFERENCES usuario_sistema(id_usuario) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS solicitud_ampliacion (
  id_solicitud INT AUTO_INCREMENT PRIMARY KEY,
  id_prestamo INT NOT NULL,
  id_detalle INT NOT NULL,
  dni_solicitante VARCHAR(8) NOT NULL,
  cantidad INT NOT NULL CHECK (cantidad > 0),
  unidad ENUM('HORAS','DIAS') NOT NULL,
  motivo VARCHAR(255) NOT NULL,
  fecha_solicitud DATETIME NOT NULL,
  fecha_limite_anterior DATETIME NOT NULL,
  estado ENUM('PENDIENTE','APROBADA','RECHAZADA') NOT NULL DEFAULT 'PENDIENTE',
  fecha_resolucion DATETIME NULL,
  dni_resolucion VARCHAR(8) NULL,
  fecha_limite_nueva DATETIME NULL,
  observacion_resolucion VARCHAR(255) NULL,
  pendiente TINYINT GENERATED ALWAYS AS (IF(estado='PENDIENTE', 1, NULL)) STORED,
  UNIQUE KEY uq_solicitud_pendiente (id_detalle, pendiente),
  INDEX idx_solicitud_estado (estado, fecha_solicitud),
  FOREIGN KEY (id_prestamo) REFERENCES prestamo(id_prestamo),
  FOREIGN KEY (id_detalle) REFERENCES detalle_prestamo(id_detalle),
  FOREIGN KEY (dni_solicitante) REFERENCES persona(dni) ON UPDATE CASCADE,
  FOREIGN KEY (dni_resolucion) REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;

-- CARGA INICIAL DE DATOS
START TRANSACTION;

-- Fechas UTC relativas a la carga. Lima = UTC-5.
-- Las entregas y devoluciones se simulan de lunes a viernes, de 08:00 a 16:00 Lima.
-- Las solicitudes de reserva pueden efectuarse a cualquier hora.
SET @ahora = UTC_TIMESTAMP();
SET @ahora_lima = @ahora - INTERVAL 5 HOUR;

-- Ultimo dia de atencion con tiempo suficiente para simular la solicitud y entrega.
-- Si se carga antes de las 08:15, usar el dia habil anterior.
SET @dia_atencion = DATE(@ahora_lima) - INTERVAL (IF(TIME_TO_SEC(TIME(@ahora_lima)) < 29700, 1, 0)) DAY;
SET @dia_atencion = @dia_atencion - INTERVAL (CASE WEEKDAY(@dia_atencion) WHEN 5 THEN 1 WHEN 6 THEN 2 ELSE 0 END) DAY;
SET @cierre = TIMESTAMP(@dia_atencion, '21:00:00'); -- 16:00 Lima

SET @entrega = CASE
    WHEN TIMESTAMPDIFF(SECOND, CAST(@cierre AS DATETIME) - INTERVAL 10 MINUTE, CAST(@ahora AS DATETIME) - INTERVAL 10 MINUTE) > 0
    THEN CAST(@cierre AS DATETIME) - INTERVAL 10 MINUTE
    ELSE CAST(@ahora AS DATETIME) - INTERVAL 10 MINUTE
END;
SET @solicitud = @entrega - INTERVAL 5 MINUTE;
SET @devolucion_parcial = @entrega + INTERVAL 5 MINUTE;

-- Los prestamos por horas no exceden el cierre de atencion.
-- TIMESTAMPDIFF compara fechas mediante una diferencia numerica de segundos.
SET @limite_8h = CASE
    WHEN TIMESTAMPDIFF(SECOND, CAST(@cierre AS DATETIME), CAST(@entrega AS DATETIME) + INTERVAL 8 HOUR) > 0
    THEN CAST(@cierre AS DATETIME)
    ELSE CAST(@entrega AS DATETIME) + INTERVAL 8 HOUR
END;
SET @limite_3h = CASE
    WHEN TIMESTAMPDIFF(SECOND, CAST(@cierre AS DATETIME), CAST(@entrega AS DATETIME) + INTERVAL 3 HOUR) > 0
    THEN CAST(@cierre AS DATETIME)
    ELSE CAST(@entrega AS DATETIME) + INTERVAL 3 HOUR
END;
SET @estado_8h = IF(TIMESTAMPDIFF(SECOND, CAST(@limite_8h AS DATETIME), CAST(@ahora AS DATETIME)) > 0, 'VENCIDO', 'ACTIVO');
SET @estado_3h = IF(TIMESTAMPDIFF(SECOND, CAST(@limite_3h AS DATETIME), CAST(@ahora AS DATETIME)) > 0, 'VENCIDO', 'ACTIVO');
SET @estado_parcial = IF(TIMESTAMPDIFF(SECOND, CAST(@limite_3h AS DATETIME), CAST(@ahora AS DATETIME)) > 0, 'VENCIDO', 'PARCIALMENTE_DEVUELTO');

-- Plazos por dias: si terminan en fin de semana, pasan al siguiente dia habil.
SET @limite_libro = @entrega + INTERVAL 7 DAY;
SET @limite_libro_ampliado = @limite_libro + INTERVAL 1 DAY;
SET @limite_libro_ampliado = @limite_libro_ampliado + INTERVAL (CASE WEEKDAY(@limite_libro_ampliado) WHEN 5 THEN 2 WHEN 6 THEN 1 ELSE 0 END) DAY;
SET @limite_laptop = @entrega + INTERVAL 5 DAY;
SET @limite_laptop = @limite_laptop + INTERVAL (CASE WEEKDAY(@limite_laptop) WHEN 5 THEN 2 WHEN 6 THEN 1 ELSE 0 END) DAY;

-- Prestamos historicos y vencidos: entregas en dias habiles, a media manana.
SET @dia_vencida1 = DATE(@ahora_lima) - INTERVAL 9 DAY;
SET @dia_vencida1 = @dia_vencida1 - INTERVAL (CASE WEEKDAY(@dia_vencida1) WHEN 5 THEN 1 WHEN 6 THEN 2 ELSE 0 END) DAY;
SET @dia_vencida2 = DATE(@ahora_lima) - INTERVAL 8 DAY;
SET @dia_vencida2 = @dia_vencida2 - INTERVAL (CASE WEEKDAY(@dia_vencida2) WHEN 5 THEN 1 WHEN 6 THEN 2 ELSE 0 END) DAY;
SET @entrega_vencida1 = TIMESTAMP(@dia_vencida1, '15:00:00'); -- 10:00 Lima
SET @entrega_vencida2 = TIMESTAMP(@dia_vencida2, '16:00:00'); -- 11:00 Lima
SET @limite_vencido1 = @entrega_vencida1 + INTERVAL 7 DAY;
SET @limite_vencido2 = @entrega_vencida2 + INTERVAL 7 DAY;

SET @dia_hist = DATE(@ahora_lima) - INTERVAL 35 DAY;
SET @dia_hist = @dia_hist - INTERVAL (CASE WEEKDAY(@dia_hist) WHEN 5 THEN 1 WHEN 6 THEN 2 ELSE 0 END) DAY;
SET @entrega_hist = TIMESTAMP(@dia_hist, '14:30:00'); -- 09:30 Lima
SET @limite_hist = @entrega_hist + INTERVAL 7 DAY;
SET @devolucion_hist = @limite_hist + INTERVAL 1 DAY;
SET @devolucion_hist = @devolucion_hist + INTERVAL (CASE WEEKDAY(@devolucion_hist) WHEN 5 THEN 2 WHEN 6 THEN 1 ELSE 0 END) DAY;
SET @cierre_hist = @limite_hist + INTERVAL 14 DAY;

-- Reservas: conservar fechas relativas y permitir solicitudes fuera del horario.
SET @preparacion = @ahora - INTERVAL 5 MINUTE;
SET @dia_retiro = DATE(@ahora - INTERVAL 5 HOUR) + INTERVAL 1 DAY;
SET @dia_retiro = @dia_retiro + INTERVAL (CASE WEEKDAY(@dia_retiro) WHEN 5 THEN 2 WHEN 6 THEN 1 ELSE 0 END) DAY;
SET @fecha_reserva = TIMESTAMP(@dia_retiro, '14:00:00'); -- 09:00 Lima

-- 1. PERSONAS Y CUENTAS
-- Matricula vigente asumida; cargo actual de Raquel no confirmado.
INSERT INTO persona (dni, nombres, apellidos, telefono, correo, estado) VALUES
('99000001', 'JESUS ALBERTO', 'ALFARO BUIZA', NULL, 'jalfarob@unsa.edu.pe', 'ACTIVA'),
('99000002', 'MARCO ANTONIO', 'ARMENDARIZ PAREDES', NULL, 'marmendariz@unsa.edu.pe', 'ACTIVA'),
('99000003', 'ALBERT GUSSEPE', 'BLANCO CANA', NULL, 'ablancoc@unsa.edu.pe', 'ACTIVA'),
('99000004', 'KARINA PAOLA', 'CALCINA CHUQUIPALLA', NULL, 'kcalcinac@unsa.edu.pe', 'ACTIVA'),
('99000005', 'DIEGO', 'CANQUI ECOS', NULL, 'dcanqui@unsa.edu.pe', 'ACTIVA'),
('99000006', 'ANDERSON SAMUEL', 'CARPIO CHURA', NULL, 'acarpioch@unsa.edu.pe', 'ACTIVA'),
('99000007', 'MOISES ROBERT', 'CCASO IDME', NULL, 'mccasoi@unsa.edu.pe', 'ACTIVA'),
('99000008', 'ELYUD EDGAR', 'CHAYÑA CALCINA', NULL, 'echaynac@unsa.edu.pe', 'ACTIVA'),
('99000009', 'LUIS ANTONIO', 'CHIPANA CHURA', NULL, 'lchipanac@unsa.edu.pe', 'ACTIVA'),
('99000010', 'ALDAIR DANIEL', 'CONDORI ATAUCURI', NULL, 'acondoriat@unsa.edu.pe', 'ACTIVA'),
('99000011', 'EMILIO ALEJANDRO', 'CONDORI PALLARDEL', NULL, 'econdoripal@unsa.edu.pe', 'ACTIVA'),
('99000012', 'STEPHANO GIAN PIERRE', 'DELGADO CHAVEZ', NULL, 'sdelgadoch@unsa.edu.pe', 'ACTIVA'),
('99000013', 'MAURICIO ALEJANDRO', 'FARFAN HUAYTA', NULL, 'mfarfanhu@unsa.edu.pe', 'ACTIVA'),
('99000014', 'FERNANDO ANTONIO', 'GAMA LLICAHUA', NULL, 'fgama@unsa.edu.pe', 'ACTIVA'),
('99000015', 'CARLOS ENRIQUE', 'GUTIERREZ CASTILLA', NULL, 'cgutierrezca@unsa.edu.pe', 'ACTIVA'),
('99000016', 'JOHAN DIEGO', 'HUAMANI SABINA', NULL, 'jhuamanisab@unsa.edu.pe', 'ACTIVA'),
('99000017', 'ESTRELLA DE JESÚS EMILIA FABIANA', 'HUARSAYA MÁRQUEZ', NULL, 'ehuarsaya@unsa.edu.pe', 'ACTIVA'),
('99000018', 'LIZZY ARLETTE', 'HUAYHUA PEREZ', NULL, 'lhuayhuape@unsa.edu.pe', 'ACTIVA'),
('99000019', 'ROID NIRO', 'HUAYLLA GUZMAN', NULL, 'rhuayllag@unsa.edu.pe', 'ACTIVA'),
('99000020', 'DAYSI', 'JARA ARISACA', NULL, 'djaraa@unsa.edu.pe', 'ACTIVA'),
('99000021', 'HELLEN GRACE', 'JUAN DE DIOS DELGADO', NULL, 'hjuandedios@unsa.edu.pe', 'ACTIVA'),
('99000022', 'NATALIE MARLENY', 'LAZO PAXI', NULL, 'nlazop@unsa.edu.pe', 'ACTIVA'),
('99000023', 'FERNANDO ENRIQUE', 'LLOSA MANCHEGO', NULL, 'fllosam@unsa.edu.pe', 'ACTIVA'),
('99000024', 'MARIANA VALERY', 'LUIS JIMENEZ', NULL, 'mluisj@unsa.edu.pe', 'ACTIVA'),
('99000025', 'DIEGO DE ALESSANDRO', 'MAMANI SALAZAR', NULL, 'dmamanisal@unsa.edu.pe', 'ACTIVA'),
('99000026', 'LUIS FERNANDO', 'MORALES TACCA', NULL, 'lmoralest@unsa.edu.pe', 'ACTIVA'),
('99000027', 'NEILL ELVERTH', 'OLAZABAL CHAVEZ', NULL, 'nolazabalc@unsa.edu.pe', 'ACTIVA'),
('99000028', 'ALVARO JOHAN', 'PANIBRA CHOCTAYA', NULL, 'apanibrach@unsa.edu.pe', 'ACTIVA'),
('99000029', 'JAVIER ALONZO', 'PEÑALVA HUMIRE', NULL, 'jpenalvah@unsa.edu.pe', 'ACTIVA'),
('99000030', 'JESUS GUSTAVO', 'PEREZ VILLASANTE', NULL, 'jperezvil@unsa.edu.pe', 'ACTIVA'),
('99000031', 'JUAN CARLOS', 'POSTIGO CABANA', NULL, 'jpostigo@unsa.edu.pe', 'ACTIVA'),
('99000032', 'CLAUDIA ROXANA', 'QUISOCALA CRUZ', NULL, 'cquisocalac@unsa.edu.pe', 'ACTIVA'),
('99000033', 'SHARMELY YESENIA', 'QUISPE CHAVEZ', NULL, 'squispechav@unsa.edu.pe', 'ACTIVA'),
('99000034', 'DAVID AUGUSTO', 'QUISPE LLOCCALLASI', NULL, 'dquispello@unsa.edu.pe', 'ACTIVA'),
('99000035', 'ANGELO JOSUE', 'QUISPE SUAREZ', NULL, 'aquispesua@unsa.edu.pe', 'ACTIVA'),
('99000036', 'JOB LORENZO', 'QUISPE TORREZ', NULL, 'jquispetor@unsa.edu.pe', 'ACTIVA'),
('99000037', 'LUIS ENRIQUE', 'RAMOS CHAMBI', NULL, 'lramoscha@unsa.edu.pe', 'ACTIVA'),
('99000038', 'RODRIGO ABRAHAM', 'RAMOS MAMANI', NULL, 'rramosmam@unsa.edu.pe', 'ACTIVA'),
('99000039', 'OMAR JOAQUIN', 'RIVERA OLIVERA', NULL, 'oriverao@unsa.edu.pe', 'ACTIVA'),
('99000040', 'EDU ANDRE', 'SUCARI CCANSAYA', NULL, 'esucari@unsa.edu.pe', 'ACTIVA'),
('99000041', 'CRISTHIAN LUIS', 'TAIPE HUANCA', NULL, 'ctaipe@unsa.edu.pe', 'ACTIVA'),
('99000042', 'LIZETH ANGELICA', 'TITO VILCA', NULL, 'ltitov@unsa.edu.pe', 'ACTIVA'),
('99000043', 'JHAIR ALEJANDRO', 'TORRES CHAVEZ', NULL, 'jtorreschav@unsa.edu.pe', 'ACTIVA'),
('99000044', 'MICAELA BELEN', 'URIBE ZUÑIGA', NULL, 'muribez@unsa.edu.pe', 'ACTIVA'),
('99000045', 'RONALD REYNALDO', 'VALDEZ AGÜERO', NULL, 'rvaldeza@unsa.edu.pe', 'ACTIVA'),
('99000046', 'DIEGO MAURICIO', 'VILLANUEVA FLORES', NULL, 'dvillanuevaf@unsa.edu.pe', 'ACTIVA'),
('99000047', 'MARVING ALONZO', 'ZAMATA HUARACHA', NULL, 'mzamatah@unsa.edu.pe', 'ACTIVA'),
('99000048', 'EDUARDO JOSUE', 'ZELA QUISPE', NULL, 'ezelaquisp@unsa.edu.pe', 'ACTIVA'),
('99000049', 'JUAN CARLOS', 'GUTIERREZ CACERES', NULL, 'jgutierrezca@unsa.edu.pe', 'ACTIVA'),
('99000050', 'ANA MARIA', 'CUADROS VALDIVIA', NULL, 'acuadrosv@unsa.edu.pe', 'ACTIVA'),
('99000051', 'WILBER ROBERTO', 'RAMOS LOVON', NULL, 'wramos@unsa.edu.pe', 'ACTIVA'),
('99000052', 'YESSENIA DEYSI', 'YARI RAMOS', NULL, 'yyarira@unsa.edu.pe', 'ACTIVA'),
('99000053', 'ROXANA', 'FLORES QUISPE', NULL, 'rfloresqu@unsa.edu.pe', 'ACTIVA'),
('99000054', 'YUBER ELMER', 'VELAZCO PAREDES', NULL, 'yvelazco@unsa.edu.pe', 'ACTIVA'),
('99000055', 'RAQUEL CONSUELO', 'ARGUELLES FLORES', NULL, 'rarguelles@unsa.edu.pe', 'ACTIVA'),
('99000057', 'MARIANA', 'PEÑA SALAZAR', NULL, 'mariana.pena@example.invalid', 'ACTIVA');

INSERT INTO estudiante (dni, cui, ciclo, estado_matricula) VALUES
('99000001', '20232283', 6, 'VIGENTE'),
('99000002', '20233375', 6, 'VIGENTE'),
('99000003', '20200719', 6, 'VIGENTE'),
('99000004', '20243472', 6, 'VIGENTE'),
('99000005', '20243465', 6, 'VIGENTE'),
('99000006', '20213148', 6, 'VIGENTE'),
('99000007', '20240826', 6, 'VIGENTE'),
('99000008', '20240827', 6, 'VIGENTE'),
('99000009', '20223114', 6, 'VIGENTE'),
('99000010', '20233580', 6, 'VIGENTE'),
('99000011', '20240845', 6, 'VIGENTE'),
('99000012', '20242427', 6, 'VIGENTE'),
('99000013', '20200736', 6, 'VIGENTE'),
('99000014', '20240830', 6, 'VIGENTE'),
('99000015', '20240831', 6, 'VIGENTE'),
('99000016', '20242426', 6, 'VIGENTE'),
('99000017', '20240834', 6, 'VIGENTE'),
('99000018', '20240829', 6, 'VIGENTE'),
('99000019', '20240835', 6, 'VIGENTE'),
('99000020', '20232278', 6, 'VIGENTE'),
('99000021', '20233584', 6, 'VIGENTE'),
('99000022', '20213147', 6, 'VIGENTE'),
('99000023', '20233591', 6, 'VIGENTE'),
('99000024', '20223084', 6, 'VIGENTE'),
('99000025', '20243469', 6, 'VIGENTE'),
('99000026', '20153703', 6, 'VIGENTE'),
('99000027', '20210680', 6, 'VIGENTE'),
('99000028', '20151100', 6, 'VIGENTE'),
('99000029', '20152574', 6, 'VIGENTE'),
('99000030', '20240839', 6, 'VIGENTE'),
('99000031', '20162924', 6, 'VIGENTE'),
('99000032', '20172351', 6, 'VIGENTE'),
('99000033', '20151600', 6, 'VIGENTE'),
('99000034', '20243473', 6, 'VIGENTE'),
('99000035', '20243463', 6, 'VIGENTE'),
('99000036', '20240841', 6, 'VIGENTE'),
('99000037', '20220721', 6, 'VIGENTE'),
('99000038', '20240842', 6, 'VIGENTE'),
('99000039', '20243468', 6, 'VIGENTE'),
('99000040', '20240828', 6, 'VIGENTE'),
('99000041', '20190224', 6, 'VIGENTE'),
('99000042', '20233592', 6, 'VIGENTE'),
('99000043', '20231499', 6, 'VIGENTE'),
('99000044', '20222070', 6, 'VIGENTE'),
('99000045', '20163274', 6, 'VIGENTE'),
('99000046', '20240836', 6, 'VIGENTE'),
('99000047', '20053497', 6, 'VIGENTE'),
('99000048', '20240847', 6, 'VIGENTE');

INSERT INTO docente (dni, codigo_docente, departamento_academico, facultad, escuela_profesional) VALUES
('99000049', 'DOC-PRUEBA-01', 'Ciencia de la Computación', 'Facultad de Ingeniería de Producción y Servicios', 'Ciencia de la Computación'),
('99000050', 'DOC-PRUEBA-02', 'Ciencia de la Computación', 'Facultad de Ingeniería de Producción y Servicios', 'Ciencia de la Computación'),
('99000051', 'DOC-PRUEBA-03', 'Ciencia de la Computación', 'Facultad de Ingeniería de Producción y Servicios', 'Ciencia de la Computación'),
('99000052', 'DOC-PRUEBA-04', 'Ciencia de la Computación', 'Facultad de Ingeniería de Producción y Servicios', 'Ciencia de la Computación'),
('99000053', 'DOC-PRUEBA-05', 'Ciencia de la Computación', 'Facultad de Ingeniería de Producción y Servicios', 'Ciencia de la Computación'),
('99000054', 'DOC-PRUEBA-06', 'Ciencia de la Computación', 'Facultad de Ingeniería de Producción y Servicios', 'Ciencia de la Computación');

INSERT INTO administrativo (dni, codigo_empleado, area) VALUES
('99000055', 'ADM-001', 'Secretaría de Ciencia de la Computación'),
('99000057', 'ADM-003', 'Préstamos');

INSERT INTO usuario_sistema (dni_persona, nombre_usuario, rol, contrasena_hash, debe_cambiar_clave) VALUES
('99000001', 'jalfarob@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000002', 'marmendariz@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000003', 'ablancoc@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000004', 'kcalcinac@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000005', 'dcanqui@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000006', 'acarpioch@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000007', 'mccasoi@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000008', 'echaynac@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000009', 'lchipanac@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000010', 'acondoriat@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000011', 'econdoripal@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000012', 'sdelgadoch@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000013', 'mfarfanhu@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000014', 'fgama@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000015', 'cgutierrezca@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000016', 'jhuamanisab@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000017', 'ehuarsaya@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000018', 'lhuayhuape@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000019', 'rhuayllag@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000020', 'djaraa@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000021', 'hjuandedios@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000022', 'nlazop@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000023', 'fllosam@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000024', 'mluisj@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000025', 'dmamanisal@unsa.edu.pe', 'ENCARGADO_PRESTAMOS', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000026', 'lmoralest@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000027', 'nolazabalc@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000028', 'apanibrach@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000029', 'jpenalvah@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000030', 'jperezvil@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000031', 'jpostigo@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000032', 'cquisocalac@unsa.edu.pe', 'ADMINISTRADOR', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000033', 'squispechav@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000034', 'dquispello@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000035', 'aquispesua@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000036', 'jquispetor@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000037', 'lramoscha@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000038', 'rramosmam@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000039', 'oriverao@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000040', 'esucari@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000041', 'ctaipe@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000042', 'ltitov@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000043', 'jtorreschav@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000044', 'muribez@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000045', 'rvaldeza@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000046', 'dvillanuevaf@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000047', 'mzamatah@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000048', 'ezelaquisp@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000049', 'jgutierrezca@unsa.edu.pe', 'ADMINISTRADOR', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000050', 'acuadrosv@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000051', 'wramos@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000052', 'yyarira@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000053', 'rfloresqu@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000054', 'yvelazco@unsa.edu.pe', 'USUARIO', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000055', 'rarguelles@unsa.edu.pe', 'ADMINISTRADOR', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0),
('99000057', 'mariana.pena@example.invalid', 'ENCARGADO_PRESTAMOS', 'scrypt:32768:8:1$GLlTvRZr6Kin4Gkx$65ce4a9c7ef057d3a4429b1297f7f5d2ffddb87b7068e46dd92bde33c7220b2ec3dcbced49863d234a8118b664ce836d8c77c724ca9f55336547e1b457002460', 0);

-- 2. CATALOGO E INVENTARIO
-- Solo las siete categorias solicitadas.
INSERT INTO categoria_recurso (id_categoria, nombre, descripcion) VALUES
(1, 'Equipos informáticos', 'Laptops, computadoras, tablets y calculadoras científicas'),
(2, 'Libros', 'Bibliografía y material de consulta'),
(3, 'Deportes', 'Balones, paletas y otros implementos deportivos'),
(4, 'Mobiliario', 'Mesas, sillas y muebles de uso común'),
(5, 'Juegos de mesa', 'Ajedrez y Ludo'),
(6, 'Accesorios tecnológicos', 'Periféricos, monitores, cables y cargadores'),
(7, 'Equipos audiovisuales', 'Proyectores, cámaras y parlantes');

-- Se conservan los 20 recursos originales; los recursos 14 y 15 pasan a la categoria 1.
INSERT INTO recurso (id_recurso, id_categoria, nombre, marca, modelo, descripcion) VALUES
(1, 2, 'Introducción a los algoritmos', 'MIT Press', 'Cuarta edición', 'Libro de consulta'),
(2, 2, 'Estructuras de datos', 'Pearson', 'Tercera edición', 'Texto de estructuras y algoritmos'),
(3, 2, 'Fundamentos de bases de datos', 'Pearson', 'Séptima edición', 'Texto de diseño y gestión de bases de datos'),
(4, 2, 'Ingeniería de software', 'McGraw-Hill', 'Novena edición', 'Texto de procesos de software'),
(5, 2, 'Sistemas operativos modernos', 'Pearson', 'Cuarta edición', 'Texto de sistemas operativos'),
(6, 3, 'Mesa de ping pong', 'Sport', 'Tournament', 'Mesa recreativa con red'),
(7, 3, 'Juego de paletas de ping pong', 'Butterfly', 'Entrenamiento', 'Juego de dos paletas de tenis de mesa'),
(8, 3, 'Juego de pelotas de ping pong', 'DHS', '40 mm', 'Juego de tres pelotas de tenis de mesa'),
(9, 3, 'Pelota de baloncesto', 'Molten', 'BG3800', 'Balón para básquet'),
(10, 5, 'Ajedrez', 'Genérico', 'Estándar', 'Tablero y piezas de ajedrez'),
(11, 5, 'Ludo', 'Genérico', 'Clásico', 'Tablero, dado y 16 fichas de cuatro colores'),
(12, 3, 'Pelota de fútbol', 'Genérico', 'N.º 5', 'Balón para fútbol'),
(13, 3, 'Pelota de vóley', 'Genérico', 'N.º 5', 'Balón para voleibol'),
(14, 1, 'Visor de realidad virtual Meta Quest 3', 'Meta', 'Quest 3', 'Visor para prácticas de simulación'),
(15, 1, 'Controladores de realidad virtual', 'Meta', 'Touch Plus', 'Par de controladores compatible con el visor'),
(16, 1, 'Computadora de escritorio', 'HP', 'ProDesk', 'Equipo para laboratorio'),
(17, 1, 'Laptop Lenovo ThinkPad', 'Lenovo', 'T14', 'Laptop de laboratorio'),
(18, 6, 'Cable HDMI', 'Ugreen', '2 metros', 'Cable para conexión audiovisual'),
(19, 6, 'Teclado USB', 'Genérico', 'Estándar', 'Teclado para equipos de cómputo'),
(20, 6, 'Mouse óptico', 'Logitech', 'M90', 'Mouse USB para equipos de cómputo');

INSERT INTO bien_material (id_bien, id_recurso, codigo_inventario, identificador_sistema, numero_serie, fecha_adquisicion, fecha_registro, estado, ubicacion, descripcion_bien) VALUES
(1, 1, 'PR-LIB-ALG-001', 'SR-2026-002EX4', NULL, '2026-07-02', TIMESTAMP('2026-07-02','12:00:00'), 'PRESTADO', 'Biblioteca', NULL),
(2, 2, 'PR-LIB-ED-001', 'SR-2026-002L13', NULL, '2026-07-02', TIMESTAMP('2026-07-02','12:00:00'), 'DISPONIBLE', 'Biblioteca', NULL),
(3, 3, 'PR-LIB-BD-001', 'SR-2026-002R52', NULL, '2026-07-02', TIMESTAMP('2026-07-02','12:00:00'), 'PRESTADO', 'Biblioteca', NULL),
(4, 4, 'PR-LIB-IS-001', 'SR-2026-002X91', NULL, '2026-07-02', TIMESTAMP('2026-07-02','12:00:00'), 'PRESTADO', 'Biblioteca', NULL),
(5, 5, 'PR-LIB-SO-001', 'SR-2026-0033D0', NULL, '2026-07-02', TIMESTAMP('2026-07-02','12:00:00'), 'PRESTADO', 'Biblioteca', NULL),
(6, 6, 'PR-DEP-MESA-001', 'SR-2026-0039GZ', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Zona recreativa', NULL),
(7, 7, 'PR-DEP-PALETA-001', 'SR-2026-003FKY', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(8, 8, 'PR-DEP-PING-001', 'SR-2026-003LOX', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(9, 9, 'PR-DEP-BASQ-001', 'SR-2026-003RSW', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(10, 10, 'PR-JUE-AJEDREZ-001', 'SR-2026-003XWV', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Sala de estudio', NULL),
(11, 11, 'PR-JUE-LUDO-001', 'SR-2026-00440U', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'RESERVADO', 'Sala de estudio', NULL),
(12, 12, 'PR-DEP-FUT-001', 'SR-2026-004A4T', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(13, 13, 'PR-DEP-VOLEY-001', 'SR-2026-004G8S', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'PRESTADO', 'Almacén deportivo', NULL),
(14, 14, 'PR-VR-QUEST-001', 'SR-2026-004MCR', 'VR-QUEST-001', '2026-09-01', TIMESTAMP('2026-09-01','12:00:00'), 'PRESTADO', 'Laboratorio de simulación', NULL),
(15, 15, 'PR-VR-CONTROL-001', 'SR-2026-004SGQ', NULL, '2026-09-01', TIMESTAMP('2026-09-01','12:00:00'), 'PRESTADO', 'Laboratorio de simulación', NULL),
(16, 16, 'PR-TEC-PC-001', 'SR-2026-004YKP', 'SER-PC-001', '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Laboratorio 1', NULL),
(17, 17, 'PR-LAP-001', 'SR-2026-0054OO', 'SER-LAP-001', '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'PRESTADO', 'Laboratorio 1', NULL),
(18, 18, 'PR-TEC-HDMI-001', 'SR-2026-005ASN', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén', NULL),
(19, 19, 'PR-TEC-TECLADO-001', 'SR-2026-005GWM', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Laboratorio 1', NULL),
(20, 20, 'PR-ACC-MOUSE-001', 'SR-2026-005N0L', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Laboratorio 1', NULL),
(21, 12, 'PR-DEP-FUT-002', 'SR-2026-005T4K', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(22, 12, 'PR-DEP-FUT-003', 'SR-2026-005Z8J', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(23, 13, 'PR-DEP-VOLEY-002', 'SR-2026-0065CI', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'PRESTADO', 'Almacén deportivo', NULL),
(24, 13, 'PR-DEP-VOLEY-003', 'SR-2026-006BGH', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(25, 9, 'PR-DEP-BASQ-002', 'SR-2026-006HKG', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(26, 9, 'PR-DEP-BASQ-003', 'SR-2026-006NOF', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(27, 8, 'PR-DEP-PING-002', 'SR-2026-006TSE', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(28, 8, 'PR-DEP-PING-003', 'SR-2026-006ZWD', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(29, 8, 'PR-DEP-PING-004', 'SR-2026-00760C', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL),
(30, 8, 'PR-DEP-PING-005', 'SR-2026-007C4B', NULL, '2026-08-01', TIMESTAMP('2026-08-01','12:00:00'), 'DISPONIBLE', 'Almacén deportivo', NULL);

-- 3. CONFIGURACION Y POLITICAS
INSERT INTO configuracion_general (id_configuracion, hora_apertura, hora_cierre, dias_atencion, plazo_espera, unidad_espera, plazo_retiro, unidad_retiro, dias_leve, dias_grave, dias_espera_perdida) VALUES
(1, '08:00:00', '16:00:00', 31, 2, 'DIAS', 24, 'HORAS', 14, 180, 7);

INSERT INTO limite_articulos_prestamo (tipo_persona, maximo_articulos) VALUES
('ESTUDIANTE', 3),
('DOCENTE', 5),
('ADMINISTRATIVO', 4);

-- 21 politicas vigentes y tres historicas de categorias conservadas.
INSERT INTO politica_prestamo (id_politica, tipo_persona, plazo_maximo, unidad_plazo, permite_salida, id_categoria, vigente) VALUES
(24, 'ESTUDIANTE', 8, 'HORAS', 0, 1, 0),
(26, 'DOCENTE', 14, 'DIAS', 1, 2, 0),
(130, 'ESTUDIANTE', 8, 'HORAS', 0, 1, 1),
(131, 'DOCENTE', 5, 'DIAS', 1, 1, 1),
(132, 'ADMINISTRATIVO', 8, 'HORAS', 0, 1, 1),
(133, 'ESTUDIANTE', 7, 'DIAS', 1, 2, 1),
(134, 'DOCENTE', 14, 'DIAS', 1, 2, 1),
(135, 'ADMINISTRATIVO', 7, 'DIAS', 1, 2, 1),
(136, 'ESTUDIANTE', 3, 'HORAS', 0, 3, 1),
(137, 'DOCENTE', 3, 'HORAS', 0, 3, 1),
(138, 'ADMINISTRATIVO', 3, 'HORAS', 0, 3, 1),
(139, 'ESTUDIANTE', 3, 'HORAS', 0, 4, 1),
(140, 'DOCENTE', 3, 'HORAS', 0, 4, 1),
(141, 'ADMINISTRATIVO', 3, 'HORAS', 0, 4, 1),
(142, 'ESTUDIANTE', 3, 'HORAS', 0, 5, 1),
(143, 'DOCENTE', 3, 'HORAS', 0, 5, 1),
(144, 'ADMINISTRATIVO', 3, 'HORAS', 0, 5, 1),
(145, 'ESTUDIANTE', 4, 'HORAS', 0, 6, 1),
(146, 'DOCENTE', 8, 'HORAS', 0, 6, 1),
(147, 'ADMINISTRATIVO', 8, 'HORAS', 0, 6, 1),
(148, 'ESTUDIANTE', 4, 'HORAS', 0, 7, 1),
(149, 'DOCENTE', 8, 'HORAS', 0, 7, 1),
(150, 'ADMINISTRATIVO', 8, 'HORAS', 0, 7, 1),
(157, 'ESTUDIANTE', 2, 'DIAS', 1, 2, 0);

-- 4. PRESTAMOS: los casos por horas pueden vencer al llegar el cierre.
-- Los dos prestamos historicos pendientes corresponden a Mariana.
INSERT INTO prestamo (id_prestamo, dni_persona, dni_encargado, tipo_prestamo, fecha_solicitud, fecha_entrega, estado, observaciones) VALUES
(1, '99000001', '99000025', 'INDIVIDUAL', @solicitud, @entrega, 'ACTIVO', 'Préstamo de un libro.'),
(2, '99000002', '99000025', 'INDIVIDUAL', @solicitud, @entrega, 'ACTIVO', 'Préstamo de un libro.'),
(3, '99000003', '99000025', 'GRUPAL', @solicitud, @entrega, @estado_8h, 'Práctica grupal de realidad virtual.'),
(4, '99000049', '99000032', 'INDIVIDUAL', @solicitud, @entrega, 'ACTIVO', 'Préstamo de una laptop a un docente.'),
(5, '99000057', '99000025', 'INDIVIDUAL', @entrega_hist - INTERVAL 5 MINUTE, @entrega_hist, 'DEVUELTO', 'Préstamo de un libro devuelto fuera del plazo.'),
(6, '99000049', '99000025', 'GRUPAL', @solicitud, @entrega, @estado_3h, 'Préstamo recreativo con un docente y dos estudiantes.'),
(7, '99000057', '99000025', 'INDIVIDUAL', @entrega_vencida1 - INTERVAL 5 MINUTE, @entrega_vencida1, 'VENCIDO', 'Libro pendiente de devolución.'),
(8, '99000057', '99000025', 'INDIVIDUAL', @entrega_vencida2 - INTERVAL 5 MINUTE, @entrega_vencida2, 'VENCIDO', 'Segundo libro pendiente de devolución.'),
(9, '99000012', '99000032', 'INDIVIDUAL', @solicitud, @entrega, @estado_parcial, 'Balón de fútbol devuelto; balón de vóley pendiente.');

-- Los detalles 3 y 4 ahora aplican la politica 130: estudiante, equipos informaticos, 8 horas.
INSERT INTO detalle_prestamo (id_detalle, id_prestamo, id_bien, id_politica, fecha_limite_devolucion, condicion_entrega, fecha_devolucion, dni_encargado_devolucion, condicion_devolucion, observaciones_devolucion) VALUES
(1, 1, 1, 133, @limite_libro, 'BUENO', NULL, NULL, NULL, NULL),
(2, 2, 3, 133, @limite_libro, 'BUENO', NULL, NULL, NULL, NULL),
(3, 3, 14, 130, @limite_8h, 'BUENO', NULL, NULL, NULL, NULL),
(4, 3, 15, 130, @limite_8h, 'BUENO', NULL, NULL, NULL, NULL),
(5, 4, 17, 131, @limite_laptop, 'BUENO', NULL, NULL, NULL, NULL),
(6, 5, 2, 135, @limite_hist, 'BUENO', @devolucion_hist, '99000032', 'BUENO', 'Libro recibido en buen estado, fuera del plazo.'),
(7, 6, 13, 137, @limite_3h, 'BUENO', NULL, NULL, NULL, NULL),
(8, 7, 4, 135, @limite_vencido1, 'BUENO', NULL, NULL, NULL, NULL),
(9, 8, 5, 135, @limite_vencido2, 'BUENO', NULL, NULL, NULL, NULL),
(10, 9, 21, 136, @limite_3h, 'BUENO', @devolucion_parcial, '99000032', 'BUENO', 'Balón de fútbol recibido en buen estado.'),
(11, 9, 23, 136, @limite_3h, 'BUENO', NULL, NULL, NULL, NULL);

INSERT INTO participante_prestamo (id_participante, id_prestamo, dni_persona) VALUES
(1, 3, '99000006'),
(2, 3, '99000007'),
(3, 6, '99000010'),
(4, 6, '99000011');

-- 5. RESERVAS: una lista para retiro y otra en espera.
INSERT INTO reserva (id_reserva, dni_persona, fecha_solicitud, fecha_requerida, fecha_preparacion, fecha_limite_vencimiento, observaciones, salida_solicitada, estado) VALUES
(1, '99000008', @preparacion - INTERVAL 10 MINUTE, @preparacion, @preparacion, @preparacion + INTERVAL 24 HOUR, 'Juego preparado para retiro.', 0, 'LISTA_PARA_RETIRO'),
(2, '99000009', @ahora - INTERVAL 2 MINUTE, @fecha_reserva, NULL, @fecha_reserva + INTERVAL 2 DAY, 'Solicitud de un libro actualmente prestado.', 1, 'EN_ESPERA');

INSERT INTO detalle_reserva (id_detalle_reserva, id_reserva, id_recurso, id_bien) VALUES
(1, 1, 11, 11),
(2, 2, 1, NULL);

-- 6. AMPLIACIONES: una pendiente y una aprobada.
INSERT INTO solicitud_ampliacion (id_solicitud, id_prestamo, id_detalle, dni_solicitante, cantidad, unidad, motivo, fecha_solicitud, fecha_limite_anterior, estado) VALUES
(1, 1, 1, '99000001', 2, 'DIAS', 'Dos días adicionales para terminar la lectura.', @entrega + INTERVAL 5 MINUTE, @limite_libro, 'PENDIENTE');

INSERT INTO solicitud_ampliacion (id_solicitud, id_prestamo, id_detalle, dni_solicitante, cantidad, unidad, motivo, fecha_solicitud, fecha_limite_anterior, estado, fecha_resolucion, dni_resolucion, fecha_limite_nueva, observacion_resolucion) VALUES
(2, 2, 2, '99000002', 1, 'DIAS', 'Un día adicional para completar la consulta del libro.', @entrega + INTERVAL 4 MINUTE, @limite_libro, 'APROBADA', @entrega + INTERVAL 7 MINUTE, '99000032', @limite_libro_ampliado, 'Ampliación autorizada antes del vencimiento.');

UPDATE detalle_prestamo
SET fecha_limite_devolucion = @limite_libro_ampliado, ampliado = TRUE
WHERE id_detalle = 2;

-- 7. SANCIONES: una cumplida y dos activas por retraso.
INSERT INTO sancion (id_sancion, id_detalle, causa, motivo, fecha, estado, fecha_cierre, justificacion_cierre, gravedad, fecha_inicio_nivel, fecha_fin, fecha_revision, fecha_regularizacion, tipo_regularizacion, dni_regularizacion) VALUES
(1, 6, 'RETRASO', 'Devolución tardía de un libro.', @limite_hist, 'CUMPLIDA', @cierre_hist, 'Plazo de sanción cumplido y devolución registrada.', 'LEVE', @limite_hist, @cierre_hist, @limite_hist + INTERVAL 21 DAY, @devolucion_hist, 'DEVOLUCION', '99000032'),
(2, 8, 'RETRASO', 'Libro de ingeniería de software pendiente de devolución.', @limite_vencido1, 'ACTIVA', NULL, NULL, 'LEVE', @limite_vencido1, @limite_vencido1 + INTERVAL 14 DAY, @limite_vencido1 + INTERVAL 21 DAY, NULL, NULL, NULL),
(3, 9, 'RETRASO', 'Libro de sistemas operativos pendiente de devolución.', @limite_vencido2, 'ACTIVA', NULL, NULL, 'LEVE', @limite_vencido2, @limite_vencido2 + INTERVAL 14 DAY, @limite_vencido2 + INTERVAL 21 DAY, NULL, NULL, NULL);

-- 8. HISTORIALES
INSERT INTO historial_estado (entidad, id_entidad, estado_anterior, estado_nuevo, fecha, observacion, dni_responsable) VALUES
('PRESTAMO', 1, NULL, 'ACTIVO', @entrega, 'Entrega registrada.', '99000025'),
('PRESTAMO', 2, NULL, 'ACTIVO', @entrega, 'Entrega registrada.', '99000025'),
('PRESTAMO', 3, NULL, 'ACTIVO', @entrega, 'Entrega registrada.', '99000025'),
('PRESTAMO', 4, NULL, 'ACTIVO', @entrega, 'Entrega registrada.', '99000032'),
('BIEN_MATERIAL', 1, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #1.', '99000025'),
('BIEN_MATERIAL', 3, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #2.', '99000025'),
('BIEN_MATERIAL', 14, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #3.', '99000025'),
('BIEN_MATERIAL', 15, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #3.', '99000025'),
('BIEN_MATERIAL', 17, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #4.', '99000032'),
('RESERVA', 1, NULL, 'EN_ESPERA', @preparacion - INTERVAL 10 MINUTE, 'Solicitud registrada.', '99000008'),
('BIEN_MATERIAL', 11, 'DISPONIBLE', 'RESERVADO', @preparacion, 'Bien preparado para retiro.', '99000032'),
('RESERVA', 1, 'EN_ESPERA', 'LISTA_PARA_RETIRO', @preparacion, 'Reserva preparada.', '99000032'),
('RESERVA', 2, NULL, 'EN_ESPERA', @ahora - INTERVAL 2 MINUTE, 'Solicitud registrada.', '99000009'),
('PRESTAMO', 5, NULL, 'ACTIVO', @entrega_hist, 'Entrega registrada.', '99000025'),
('BIEN_MATERIAL', 2, 'DISPONIBLE', 'PRESTADO', @entrega_hist, 'Entrega en préstamo #5.', '99000025'),
('PRESTAMO', 5, 'ACTIVO', 'VENCIDO', @limite_hist, 'Plazo de devolución vencido.', NULL),
('SANCION', 1, NULL, 'ACTIVA', @limite_hist, 'Sanción leve por retraso.', NULL),
('BIEN_MATERIAL', 2, 'PRESTADO', 'DISPONIBLE', @devolucion_hist, 'Libro recibido en buen estado.', '99000032'),
('PRESTAMO', 5, 'VENCIDO', 'DEVUELTO', @devolucion_hist, 'Devolución completa.', '99000032'),
('SANCION', 1, 'ACTIVA', 'ACTIVA', @devolucion_hist, 'Regularización mediante devolución.', '99000032'),
('SANCION', 1, 'ACTIVA', 'CUMPLIDA', @cierre_hist, 'Plazo cumplido y devolución registrada.', NULL),
('PRESTAMO', 9, NULL, 'ACTIVO', @entrega, 'Entrega de dos balones en préstamo #9.', '99000032'),
('BIEN_MATERIAL', 21, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #9.', '99000032'),
('BIEN_MATERIAL', 23, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #9.', '99000032'),
('BIEN_MATERIAL', 21, 'PRESTADO', 'DISPONIBLE', @devolucion_parcial, 'Balón de fútbol devuelto en préstamo #9.', '99000032'),
('PRESTAMO', 9, 'ACTIVO', 'PARCIALMENTE_DEVUELTO', @devolucion_parcial, 'Devolución parcial; balón de vóley pendiente.', '99000032'),
('PRESTAMO', 6, NULL, 'ACTIVO', @entrega, 'Entrega de préstamo grupal mixto.', '99000025'),
('BIEN_MATERIAL', 13, 'DISPONIBLE', 'PRESTADO', @entrega, 'Entrega en préstamo #6.', '99000025'),
('PRESTAMO', 7, NULL, 'ACTIVO', @entrega_vencida1, 'Entrega registrada.', '99000025'),
('BIEN_MATERIAL', 4, 'DISPONIBLE', 'PRESTADO', @entrega_vencida1, 'Entrega en préstamo #7.', '99000025'),
('PRESTAMO', 8, NULL, 'ACTIVO', @entrega_vencida2, 'Entrega registrada.', '99000025'),
('BIEN_MATERIAL', 5, 'DISPONIBLE', 'PRESTADO', @entrega_vencida2, 'Entrega en préstamo #8.', '99000025'),
('PRESTAMO', 7, 'ACTIVO', 'VENCIDO', @limite_vencido1, 'Plazo de devolución vencido.', NULL),
('PRESTAMO', 8, 'ACTIVO', 'VENCIDO', @limite_vencido2, 'Plazo de devolución vencido.', NULL),
('SANCION', 2, NULL, 'ACTIVA', @limite_vencido1, 'Sanción leve por retraso.', NULL),
('SANCION', 3, NULL, 'ACTIVA', @limite_vencido2, 'Sanción leve por retraso.', NULL);

INSERT INTO historial_estado (entidad, id_entidad, estado_anterior, estado_nuevo,
  fecha, observacion, dni_responsable, dni_objetivo, datos) VALUES
('PRESTAMO', 2, 'ACTIVO', 'ACTIVO', @entrega + INTERVAL 7 MINUTE,
 'Solicitud #2 aprobada. Detalle #2: se amplió el plazo un día.',
 '99000032', '99000002', JSON_OBJECT('evento', 'AMPLIACION_PLAZO',
   'id_detalle', 2, 'id_solicitud', 2,
   'fecha_limite_anterior', DATE_FORMAT(@limite_libro, '%Y-%m-%dT%H:%i:%s'),
   'fecha_limite_nueva', DATE_FORMAT(@limite_libro_ampliado, '%Y-%m-%dT%H:%i:%s')));

-- Si se carga fuera de horario, registrar los vencimientos reales de los prestamos por horas.
-- No se simulan nuevas sanciones: se mantienen los tres casos de sancion originales.
INSERT INTO historial_estado (entidad, id_entidad, estado_anterior, estado_nuevo, fecha, observacion, dni_responsable)
SELECT 'PRESTAMO', 3, 'ACTIVO', 'VENCIDO', @limite_8h, 'Plazo de devolución vencido.', NULL
WHERE @estado_8h = 'VENCIDO'
UNION ALL
SELECT 'PRESTAMO', 6, 'ACTIVO', 'VENCIDO', @limite_3h, 'Plazo de devolución vencido.', NULL
WHERE @estado_3h = 'VENCIDO'
UNION ALL
SELECT 'PRESTAMO', 9, 'PARCIALMENTE_DEVUELTO', 'VENCIDO', @limite_3h, 'Plazo de devolución vencido del bien pendiente.', NULL
WHERE @estado_parcial = 'VENCIDO';

-- Dos jornadas anteriores de atencion, para el historial de estudiantes.
SET @dia_hist_est_1 = @dia_atencion - INTERVAL 14 DAY;
SET @dia_hist_est_2 = @dia_atencion - INTERVAL 7 DAY;

-- Seis prestamos finalizados: dos por estudiante, con devoluciones a tiempo.
-- Las horas se almacenan en UTC (hora de Lima + 5 horas).
INSERT INTO prestamo (id_prestamo, dni_persona, dni_encargado, tipo_prestamo, fecha_solicitud, fecha_entrega, estado, observaciones) VALUES
(10, '99000001', '99000025', 'INDIVIDUAL', TIMESTAMP(@dia_hist_est_1, '13:55:00') - INTERVAL 5 MINUTE, TIMESTAMP(@dia_hist_est_1, '13:55:00'), 'DEVUELTO', 'Uso recreativo de la mesa de ping pong.'),
(11, '99000002', '99000032', 'INDIVIDUAL', TIMESTAMP(@dia_hist_est_1, '14:30:00') - INTERVAL 5 MINUTE, TIMESTAMP(@dia_hist_est_1, '14:30:00'), 'DEVUELTO', 'Préstamo de ajedrez para la sala de estudio.'),
(12, '99000012', '99000025', 'INDIVIDUAL', TIMESTAMP(@dia_hist_est_1, '15:15:00') - INTERVAL 5 MINUTE, TIMESTAMP(@dia_hist_est_1, '15:15:00'), 'DEVUELTO', 'Uso de una computadora para una práctica académica.'),
(13, '99000001', '99000032', 'INDIVIDUAL', TIMESTAMP(@dia_hist_est_2, '15:00:00') - INTERVAL 5 MINUTE, TIMESTAMP(@dia_hist_est_2, '15:00:00'), 'DEVUELTO', 'Préstamo de ajedrez para una actividad recreativa.'),
(14, '99000002', '99000025', 'INDIVIDUAL', TIMESTAMP(@dia_hist_est_2, '17:00:00') - INTERVAL 5 MINUTE, TIMESTAMP(@dia_hist_est_2, '17:00:00'), 'DEVUELTO', 'Préstamo de un balón de básquet.'),
(15, '99000012', '99000032', 'INDIVIDUAL', TIMESTAMP(@dia_hist_est_2, '16:15:00') - INTERVAL 5 MINUTE, TIMESTAMP(@dia_hist_est_2, '16:15:00'), 'DEVUELTO', 'Préstamo de un cable HDMI para una exposición.');

INSERT INTO detalle_prestamo (id_detalle, id_prestamo, id_bien, id_politica, fecha_limite_devolucion, condicion_entrega, fecha_devolucion, dni_encargado_devolucion, condicion_devolucion, observaciones_devolucion) VALUES
(12, 10, 6, 136, TIMESTAMP(@dia_hist_est_1, '16:55:00'), 'BUENO', TIMESTAMP(@dia_hist_est_1, '15:30:00'), '99000032', 'BUENO', 'Bien devuelto a tiempo y en buen estado.'),
(13, 11, 10, 142, TIMESTAMP(@dia_hist_est_1, '17:30:00'), 'BUENO', TIMESTAMP(@dia_hist_est_1, '16:00:00'), '99000025', 'BUENO', 'Bien devuelto a tiempo y en buen estado.'),
(14, 12, 16, 130, TIMESTAMP(@dia_hist_est_1, '21:00:00'), 'BUENO', TIMESTAMP(@dia_hist_est_1, '17:45:00'), '99000032', 'BUENO', 'Bien devuelto a tiempo y en buen estado.'),
(15, 13, 10, 142, TIMESTAMP(@dia_hist_est_2, '18:00:00'), 'BUENO', TIMESTAMP(@dia_hist_est_2, '16:45:00'), '99000025', 'BUENO', 'Bien devuelto a tiempo y en buen estado.'),
(16, 14, 25, 136, TIMESTAMP(@dia_hist_est_2, '20:00:00'), 'BUENO', TIMESTAMP(@dia_hist_est_2, '18:30:00'), '99000032', 'BUENO', 'Bien devuelto a tiempo y en buen estado.'),
(17, 15, 18, 145, TIMESTAMP(@dia_hist_est_2, '20:15:00'), 'BUENO', TIMESTAMP(@dia_hist_est_2, '18:15:00'), '99000025', 'BUENO', 'Bien devuelto a tiempo y en buen estado.');

-- Historial de entrega, cambio de estado del bien, devolucion y cierre.
-- Se conserva la trazabilidad por persona, prestamo, detalle y bien.
INSERT INTO historial_estado (entidad, id_entidad, estado_anterior, estado_nuevo,
  fecha, observacion, dni_responsable, dni_objetivo, datos)
SELECT 'PRESTAMO', p.id_prestamo, NULL, 'ACTIVO', p.fecha_entrega,
       'Entrega registrada.', p.dni_encargado, p.dni_persona, NULL
FROM prestamo p WHERE p.id_prestamo BETWEEN 10 AND 15
UNION ALL
SELECT 'BIEN_MATERIAL', d.id_bien, 'DISPONIBLE', 'PRESTADO', p.fecha_entrega,
       CONCAT('Entrega en préstamo #', p.id_prestamo, '.'), p.dni_encargado, p.dni_persona,
       JSON_OBJECT('evento', 'ENTREGA', 'id_prestamo', p.id_prestamo, 'id_detalle', d.id_detalle)
FROM prestamo p JOIN detalle_prestamo d ON d.id_prestamo = p.id_prestamo
WHERE p.id_prestamo BETWEEN 10 AND 15
UNION ALL
SELECT 'BIEN_MATERIAL', d.id_bien, 'PRESTADO', 'DISPONIBLE', d.fecha_devolucion,
       d.observaciones_devolucion, d.dni_encargado_devolucion, p.dni_persona,
       JSON_OBJECT('evento', 'DEVOLUCION', 'id_prestamo', p.id_prestamo,
                   'id_detalle', d.id_detalle,
                   'fecha_devolucion', DATE_FORMAT(d.fecha_devolucion, '%Y-%m-%dT%H:%i:%s'))
FROM prestamo p JOIN detalle_prestamo d ON d.id_prestamo = p.id_prestamo
WHERE p.id_prestamo BETWEEN 10 AND 15
UNION ALL
SELECT 'PRESTAMO', p.id_prestamo, 'ACTIVO', 'DEVUELTO', d.fecha_devolucion,
       'Devolución completa.', d.dni_encargado_devolucion, p.dni_persona, NULL
FROM prestamo p JOIN detalle_prestamo d ON d.id_prestamo = p.id_prestamo
WHERE p.id_prestamo BETWEEN 10 AND 15;

COMMIT;

-- 9. CONSULTAS DE CONTROL (solo lectura)
-- Resultado esperado inmediatamente despues de la carga:
-- categorias=7, recursos=20, articulos=30, disponibles=20, prestados=9, reservados=1.
-- En horario, si los plazos por horas siguen vigentes: 5 activos, 2 vencidos,
-- 1 parcial y 7 devueltos (15 prestamos en total). Fuera del horario, los prestamos por horas ya
-- vencidos se contabilizan como VENCIDO.
SELECT
    (SELECT COUNT(*) FROM estudiante) AS estudiantes,
    (SELECT COUNT(*) FROM docente) AS docentes,
    (SELECT COUNT(*) FROM administrativo) AS administrativos,
    (SELECT COUNT(*) FROM persona) AS personas,
    (SELECT COUNT(*) FROM usuario_sistema) AS cuentas,
    (SELECT COUNT(*) FROM categoria_recurso) AS categorias,
    (SELECT COUNT(*) FROM recurso) AS tipos_recurso,
    (SELECT COUNT(*) FROM bien_material) AS articulos,
    (SELECT COUNT(*) FROM bien_material WHERE estado='DISPONIBLE') AS articulos_disponibles,
    (SELECT COUNT(*) FROM bien_material WHERE estado='PRESTADO') AS articulos_prestados,
    (SELECT COUNT(*) FROM bien_material WHERE estado='RESERVADO') AS articulos_reservados,
    (SELECT COUNT(*) FROM prestamo WHERE estado='ACTIVO') AS prestamos_activos,
    (SELECT COUNT(*) FROM prestamo WHERE estado='VENCIDO') AS prestamos_vencidos,
    (SELECT COUNT(*) FROM prestamo WHERE estado='PARCIALMENTE_DEVUELTO') AS prestamos_parciales,
    (SELECT COUNT(*) FROM prestamo WHERE estado='DEVUELTO') AS prestamos_devueltos,
    (SELECT COUNT(*) FROM sancion WHERE estado='ACTIVA') AS sanciones_activas;

SELECT estado, COUNT(*) AS cantidad FROM prestamo GROUP BY estado;

-- Prestamos activos: 1, 2, 4 y los casos 3 y 6 si sus plazos siguen vigentes.
SELECT p.id_prestamo, p.tipo_prestamo, p.estado, pe.nombres, pe.apellidos,
       p.fecha_entrega
FROM prestamo p JOIN persona pe ON pe.dni=p.dni_persona
WHERE p.estado='ACTIVO'
ORDER BY p.id_prestamo;

SELECT r.nombre, b.codigo_inventario, b.estado, b.ubicacion
FROM bien_material b JOIN recurso r ON r.id_recurso=b.id_recurso
ORDER BY b.id_bien;

-- Los nueve bienes prestados deben aparecer en este resultado.
SELECT p.id_prestamo, p.tipo_prestamo, p.estado, pe.nombres, pe.apellidos, r.nombre,
       b.codigo_inventario, d.fecha_limite_devolucion
FROM detalle_prestamo d
JOIN prestamo p ON p.id_prestamo=d.id_prestamo
JOIN persona pe ON pe.dni=p.dni_persona
JOIN bien_material b ON b.id_bien=d.id_bien
JOIN recurso r ON r.id_recurso=b.id_recurso
WHERE d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL
  AND b.estado='PRESTADO' AND p.estado IN ('ACTIVO','VENCIDO','PARCIALMENTE_DEVUELTO')
ORDER BY p.id_prestamo, d.id_detalle;

-- Participantes adicionales de los prestamos grupales.
SELECT p.id_prestamo, p.tipo_prestamo, pe.nombres, pe.apellidos,
       CASE WHEN e.dni IS NOT NULL THEN 'ESTUDIANTE'
            WHEN doc.dni IS NOT NULL THEN 'DOCENTE' ELSE 'ADMINISTRATIVO' END AS tipo_persona
FROM participante_prestamo pp
JOIN prestamo p ON p.id_prestamo=pp.id_prestamo
JOIN persona pe ON pe.dni=pp.dni_persona
LEFT JOIN estudiante e ON e.dni=pe.dni
LEFT JOIN docente doc ON doc.dni=pe.dni
ORDER BY p.id_prestamo, pp.id_participante;

-- Inconsistencias de inventario: debe devolver cero filas.
SELECT b.id_bien, b.estado, d.id_detalle
FROM bien_material b
LEFT JOIN detalle_prestamo d ON d.id_bien=b.id_bien
    AND d.fecha_devolucion IS NULL AND d.fecha_regularizacion IS NULL
WHERE (b.estado='PRESTADO' AND d.id_detalle IS NULL)
   OR (b.estado<>'PRESTADO' AND d.id_detalle IS NOT NULL);

-- Reservas asignadas al recurso incorrecto: cero filas.
SELECT dr.id_detalle_reserva
FROM detalle_reserva dr JOIN bien_material b ON b.id_bien=dr.id_bien
WHERE dr.id_recurso<>b.id_recurso;

-- Politicas de prestamo de categoria incorrecta: cero filas.
SELECT d.id_detalle, r.id_categoria AS categoria_recurso, pp.id_categoria AS categoria_politica
FROM detalle_prestamo d
JOIN bien_material b ON b.id_bien=d.id_bien
JOIN recurso r ON r.id_recurso=b.id_recurso
JOIN politica_prestamo pp ON pp.id_politica=d.id_politica
WHERE r.id_categoria<>pp.id_categoria;

-- Verificacion de los roles y nombres de usuario.
SELECT rol, COUNT(*) AS cuentas FROM usuario_sistema GROUP BY rol ORDER BY rol;
SELECT p.nombres, p.apellidos, u.nombre_usuario, u.rol
FROM usuario_sistema u JOIN persona p ON p.dni=u.dni_persona
WHERE u.rol <> 'USUARIO' ORDER BY u.rol,p.apellidos,p.nombres;
SELECT COUNT(*) AS usuarios_distintos_del_correo
FROM usuario_sistema u JOIN persona p ON p.dni=u.dni_persona
WHERE u.nombre_usuario<>p.correo;

-- Operaciones registradas por Quisocala.
SELECT fecha, entidad, id_entidad, estado_anterior, estado_nuevo, observacion
FROM historial_estado WHERE dni_responsable = '99000032'
ORDER BY fecha, id_historial_estado;

-- Comprobar horarios en Lima: las entregas y devoluciones deben devolver cero filas.
SELECT 'ENTREGA' AS operacion, id_prestamo AS id, fecha_entrega - INTERVAL 5 HOUR AS fecha_lima
FROM prestamo
WHERE fecha_entrega IS NOT NULL AND (
    WEEKDAY(fecha_entrega - INTERVAL 5 HOUR) >= 5
    OR TIME(fecha_entrega - INTERVAL 5 HOUR) NOT BETWEEN '08:00:00' AND '16:00:00'
)
UNION ALL
SELECT 'DEVOLUCION', id_detalle, fecha_devolucion - INTERVAL 5 HOUR
FROM detalle_prestamo
WHERE fecha_devolucion IS NOT NULL AND (
    WEEKDAY(fecha_devolucion - INTERVAL 5 HOUR) >= 5
    OR TIME(fecha_devolucion - INTERVAL 5 HOUR) NOT BETWEEN '08:00:00' AND '16:00:00'
);


-- Historial de los seis prestamos nuevos: deben aparecer seis filas, todas DEVUELTO.
SELECT p.id_prestamo, p.dni_persona, CONCAT(pe.nombres, ' ', pe.apellidos) AS estudiante,
       r.nombre AS recurso, b.codigo_inventario,
       p.fecha_entrega - INTERVAL 5 HOUR AS entrega_lima,
       d.fecha_limite_devolucion - INTERVAL 5 HOUR AS limite_lima,
       d.fecha_devolucion - INTERVAL 5 HOUR AS devolucion_lima,
       p.estado
FROM prestamo p
JOIN estudiante e ON e.dni = p.dni_persona
JOIN persona pe ON pe.dni = p.dni_persona
JOIN detalle_prestamo d ON d.id_prestamo = p.id_prestamo
JOIN bien_material b ON b.id_bien = d.id_bien
JOIN recurso r ON r.id_recurso = b.id_recurso
WHERE p.id_prestamo BETWEEN 10 AND 15
ORDER BY p.dni_persona, p.fecha_entrega;
