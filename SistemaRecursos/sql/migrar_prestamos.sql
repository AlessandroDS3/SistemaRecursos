-- MySQL 8.0.16+. Selecciona tu base con USE antes de ejecutar este archivo completo.
-- Deten la aplicacion y el procesador y guarda un respaldo antes de migrar.
-- Conserva las tablas antiguas. El DDL hace COMMIT implicito: no usar --force.
SET NAMES utf8mb4;
DELIMITER $$
DROP PROCEDURE IF EXISTS sr_migrar_prestamos$$
CREATE PROCEDURE sr_migrar_prestamos()
principal: BEGIN
DECLARE v_safe BOOLEAN DEFAULT @@SESSION.sql_safe_updates;
DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; SET SESSION sql_safe_updates=v_safe; RESIGNAL; END;
SET SESSION sql_safe_updates=0;
IF DATABASE() IS NULL THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Selecciona primero la base con USE.'; END IF;
SET SESSION information_schema_stats_expiry=0;
IF EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='reserva_nueva') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='detalle_reserva_nuevo') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='participante_prestamo_nuevo') THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hay tablas de una migracion interrumpida; revisa la copia.'; END IF;
IF NOT (EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='reserva') AND EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='participante_prestamo') AND EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='historial_estado')) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Faltan tablas requeridas de prestamos.'; END IF;
IF NOT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='reserva' AND column_name='id_reserva_principal') AND NOT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='participante_prestamo' AND column_name='responsable') AND EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='detalle_reserva') THEN
START TRANSACTION;
IF EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='reserva_legacy') THEN
UPDATE historial_estado h JOIN reserva_legacy r ON r.id_reserva=h.id_entidad
        SET h.id_entidad=r.id_reserva_principal,
            h.datos=JSON_SET(COALESCE(h.datos,JSON_OBJECT()),'$.id_reserva_anterior',r.id_reserva)
        WHERE h.entidad='RESERVA' AND r.id_reserva_principal IS NOT NULL AND NOT JSON_CONTAINS_PATH(COALESCE(h.datos,JSON_OBJECT()),'one','$.id_reserva_anterior');
END IF;
COMMIT;
SET SESSION sql_safe_updates=v_safe;
SELECT FALSE AS cambiada; LEAVE principal;
END IF;
IF EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='reserva_legacy') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='participante_prestamo_legacy') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='detalle_reserva') OR NOT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='reserva' AND column_name='id_reserva_principal') OR NOT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='participante_prestamo' AND column_name='responsable') THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='El esquema no coincide con la version anterior de prestamos.'; END IF;
IF EXISTS(SELECT h.id_reserva FROM reserva h
        LEFT JOIN reserva p ON p.id_reserva=h.id_reserva_principal
        WHERE h.id_reserva_principal IS NOT NULL AND (
            p.id_reserva IS NULL OR p.id_reserva_principal IS NOT NULL
            OR h.dni_persona<>p.dni_persona OR h.fecha_solicitud<>p.fecha_solicitud
            OR h.fecha_requerida<>p.fecha_requerida OR h.estado<>p.estado
            OR NOT (h.fecha_preparacion <=> p.fecha_preparacion)
            OR NOT (h.fecha_limite_vencimiento <=> p.fecha_limite_vencimiento)
            OR h.observaciones<>p.observaciones OR h.salida_solicitada<>p.salida_solicitada
            OR (h.id_prestamo_ref IS NOT NULL AND NOT (h.id_prestamo_ref <=> p.id_prestamo_ref))
            OR (h.participantes IS NOT NULL AND h.participantes<>JSON_ARRAY()
                AND NOT (h.participantes <=> p.participantes))
        ) LIMIT 1) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Datos antiguos inconsistentes; revisa reservas, participantes e historial.'; END IF;
IF EXISTS(SELECT pp.id_participante FROM participante_prestamo pp
        JOIN prestamo p ON p.id_prestamo=pp.id_prestamo
        WHERE pp.responsable AND pp.dni_persona<>p.dni_persona LIMIT 1) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Datos antiguos inconsistentes; revisa reservas, participantes e historial.'; END IF;
IF EXISTS(SELECT h.id_historial_estado FROM historial_estado h
        JOIN reserva r ON r.id_reserva=h.id_entidad WHERE h.entidad='RESERVA'
        AND r.id_reserva_principal IS NOT NULL
        AND h.datos IS NOT NULL AND JSON_TYPE(h.datos)<>'OBJECT' LIMIT 1) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Datos antiguos inconsistentes; revisa reservas, participantes e historial.'; END IF;
SELECT COALESCE(auto_increment,1) INTO @sr_reserva FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='reserva';
SELECT COALESCE(auto_increment,1) INTO @sr_participante FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='participante_prestamo';
CREATE TABLE reserva_nueva (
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
  CONSTRAINT fk_reserva_nueva_prestamo FOREIGN KEY (id_prestamo_ref) REFERENCES prestamo(id_prestamo)
) ENGINE=InnoDB;
CREATE TABLE detalle_reserva_nuevo (
  id_detalle_reserva INT AUTO_INCREMENT PRIMARY KEY,
  id_reserva         INT NOT NULL,
  id_recurso         INT NOT NULL,
  id_bien            INT NULL,
  INDEX idx_detalle_reserva_recurso (id_recurso,id_reserva),
  FOREIGN KEY (id_reserva) REFERENCES reserva_nueva(id_reserva) ON DELETE CASCADE,
  FOREIGN KEY (id_recurso) REFERENCES recurso(id_recurso),
  CONSTRAINT fk_detalle_reserva_bien_recurso FOREIGN KEY (id_recurso, id_bien)
    REFERENCES bien_material(id_recurso, id_bien)
) ENGINE=InnoDB;
CREATE TABLE participante_prestamo_nuevo (
  id_participante   INT AUTO_INCREMENT PRIMARY KEY,
  id_prestamo       INT NOT NULL,
  dni_persona    VARCHAR(8) NOT NULL,
  UNIQUE (id_prestamo, dni_persona),
  INDEX idx_participante_persona_prestamo (dni_persona, id_prestamo),
  FOREIGN KEY (id_prestamo)     REFERENCES prestamo(id_prestamo) ON DELETE CASCADE,
  FOREIGN KEY (dni_persona)  REFERENCES persona(dni) ON UPDATE CASCADE
) ENGINE=InnoDB;
INSERT INTO reserva_nueva (id_reserva,dni_persona,fecha_solicitud,fecha_requerida,fecha_preparacion,fecha_limite_vencimiento,observaciones,salida_solicitada,id_prestamo_ref,participantes,estado) SELECT id_reserva,dni_persona,fecha_solicitud,fecha_requerida,fecha_preparacion,fecha_limite_vencimiento,observaciones,salida_solicitada,id_prestamo_ref,participantes,estado FROM reserva WHERE id_reserva_principal IS NULL;
INSERT INTO detalle_reserva_nuevo (id_detalle_reserva,id_reserva,id_recurso,id_bien)
        SELECT id_reserva,COALESCE(id_reserva_principal,id_reserva),id_recurso,id_bien FROM reserva;
INSERT INTO participante_prestamo_nuevo (id_participante,id_prestamo,dni_persona)
        SELECT pp.id_participante,pp.id_prestamo,pp.dni_persona FROM participante_prestamo pp
        JOIN prestamo p ON p.id_prestamo=pp.id_prestamo WHERE pp.dni_persona<>p.dni_persona;
IF NOT ((SELECT COUNT(*) FROM reserva_nueva)=(SELECT COUNT(*) FROM reserva WHERE id_reserva_principal IS NULL)
        AND (SELECT COUNT(*) FROM detalle_reserva_nuevo)=(SELECT COUNT(*) FROM reserva)
        AND (SELECT COUNT(*) FROM participante_prestamo_nuevo)=(
            SELECT COUNT(*) FROM participante_prestamo pp JOIN prestamo p USING (id_prestamo)
            WHERE pp.dni_persona<>p.dni_persona)) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Las cantidades difieren despues de copiar prestamos.'; END IF;
SET @sr_ddl=CONCAT('ALTER TABLE reserva_nueva AUTO_INCREMENT=',@sr_reserva); PREPARE sr_stmt FROM @sr_ddl; EXECUTE sr_stmt; DEALLOCATE PREPARE sr_stmt;
SET @sr_ddl=CONCAT('ALTER TABLE detalle_reserva_nuevo AUTO_INCREMENT=',@sr_reserva); PREPARE sr_stmt FROM @sr_ddl; EXECUTE sr_stmt; DEALLOCATE PREPARE sr_stmt;
SET @sr_ddl=CONCAT('ALTER TABLE participante_prestamo_nuevo AUTO_INCREMENT=',@sr_participante); PREPARE sr_stmt FROM @sr_ddl; EXECUTE sr_stmt; DEALLOCATE PREPARE sr_stmt;
RENAME TABLE reserva TO reserva_legacy, reserva_nueva TO reserva,
        detalle_reserva_nuevo TO detalle_reserva, participante_prestamo TO participante_prestamo_legacy,
        participante_prestamo_nuevo TO participante_prestamo;
START TRANSACTION;
UPDATE historial_estado h JOIN reserva_legacy r ON r.id_reserva=h.id_entidad
        SET h.id_entidad=r.id_reserva_principal,
            h.datos=JSON_SET(COALESCE(h.datos,JSON_OBJECT()),'$.id_reserva_anterior',r.id_reserva)
        WHERE h.entidad='RESERVA' AND r.id_reserva_principal IS NOT NULL AND NOT JSON_CONTAINS_PATH(COALESCE(h.datos,JSON_OBJECT()),'one','$.id_reserva_anterior');
COMMIT;
SET SESSION sql_safe_updates=v_safe;
SELECT TRUE AS cambiada;
END$$
DELIMITER ;
CALL sr_migrar_prestamos();
DROP PROCEDURE sr_migrar_prestamos;
