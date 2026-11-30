-- MySQL 8.0.16+. Selecciona tu base con USE antes de ejecutar este archivo completo.
-- Deten la aplicacion y el procesador y guarda un respaldo antes de migrar.
-- Conserva las tablas antiguas. El DDL hace COMMIT implicito: no usar --force.
SET NAMES utf8mb4;
DELIMITER $$
DROP PROCEDURE IF EXISTS sr_migrar_sanciones$$
CREATE PROCEDURE sr_migrar_sanciones()
principal: BEGIN
DECLARE v_safe BOOLEAN DEFAULT @@SESSION.sql_safe_updates;
DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; SET SESSION sql_safe_updates=v_safe; RESIGNAL; END;
SET SESSION sql_safe_updates=0;
IF DATABASE() IS NULL THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Selecciona primero la base con USE.'; END IF;
SET SESSION information_schema_stats_expiry=0;
IF EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='sancion_nueva') THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hay una migracion interrumpida; revisa sancion_nueva.'; END IF;
IF NOT (EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='sancion') AND EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='historial_estado')) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Faltan tablas requeridas de sanciones.'; END IF;
IF NOT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='sancion' AND column_name='id_incidencia_ref') AND EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='sancion' AND column_name='id_detalle') AND EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='sancion' AND column_name='causa') THEN
IF EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='sancion_legacy') AND EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='incidencia_legacy') THEN
START TRANSACTION;
INSERT INTO historial_estado
        (entidad,id_entidad,estado_nuevo,fecha,dni_responsable,observacion,datos)
        SELECT 'INCIDENCIA_HISTORICA',i.id_detalle,i.estado,i.fecha,i.dni_registrador,i.descripcion,
            JSON_OBJECT('id_incidencia',i.id_incidencia,'id_sancion',s.id_sancion,'causa',i.tipo,
                        'descripcion_sancion',s.descripcion)
        FROM incidencia_legacy i LEFT JOIN sancion_legacy s ON s.id_incidencia_ref=i.id_incidencia
        WHERE NOT EXISTS(SELECT 1 FROM historial_estado h
            WHERE h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=i.id_detalle
              AND h.datos->>'$.id_incidencia'=CAST(i.id_incidencia AS CHAR));
IF EXISTS(SELECT 1 FROM incidencia_legacy i
        WHERE NOT EXISTS(SELECT 1 FROM historial_estado h
            WHERE h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=i.id_detalle
              AND h.datos->>'$.id_incidencia'=CAST(i.id_incidencia AS CHAR))) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Quedaron incidencias pendientes de archivar.'; END IF;
COMMIT;
ELSE
IF EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='sancion_legacy') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='incidencia_legacy') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='incidencia') THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Combinacion de tablas de distintas versiones.'; END IF;
END IF;
SET SESSION sql_safe_updates=v_safe;
SELECT FALSE AS cambiada; LEAVE principal;
END IF;
IF NOT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='sancion' AND column_name='id_incidencia_ref') OR NOT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='incidencia') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='sancion_legacy') OR EXISTS(SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='incidencia_legacy') THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='El esquema no coincide con la version anterior de sanciones.'; END IF;
IF EXISTS(SELECT i.id_detalle FROM sancion s JOIN incidencia i ON i.id_incidencia=s.id_incidencia_ref WHERE s.estado='ACTIVA' GROUP BY i.id_detalle HAVING COUNT(*)>1) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hay varias sanciones activas para un mismo detalle.'; END IF;
SELECT column_type INTO @sr_tipo FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='historial_estado' AND column_name='entidad';
IF @sr_tipo IS NULL OR LEFT(@sr_tipo,5)<>'enum(' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Revisa el tipo de la entidad del historial.'; END IF;
IF LOCATE('''INCIDENCIA_HISTORICA''',@sr_tipo)=0 THEN
SET @sr_ddl=CONCAT('ALTER TABLE historial_estado MODIFY entidad ',LEFT(@sr_tipo,CHAR_LENGTH(@sr_tipo)-1),',''INCIDENCIA_HISTORICA'') NOT NULL');
PREPARE sr_stmt FROM @sr_ddl; EXECUTE sr_stmt; DEALLOCATE PREPARE sr_stmt; END IF;
SELECT COALESCE(auto_increment,1) INTO @sr_sancion FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='sancion';
CREATE TABLE sancion_nueva (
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
  CONSTRAINT ck_sancion_migrada_cierre CHECK (
    (estado='ACTIVA' AND fecha_cierre IS NULL) OR (estado<>'ACTIVA' AND fecha_cierre IS NOT NULL)
  ),
  CONSTRAINT ck_sancion_migrada_levantada CHECK (estado<>'LEVANTADA' OR fecha_regularizacion IS NOT NULL),
  CONSTRAINT ck_sancion_migrada_cumplida CHECK (
    estado<>'CUMPLIDA' OR (gravedad<>'MUY_GRAVE' AND fecha_regularizacion IS NOT NULL
      AND fecha_fin IS NOT NULL AND fecha_cierre>=fecha_fin)
  ),
  CONSTRAINT ck_sancion_migrada_muy_grave CHECK (gravedad<>'MUY_GRAVE' OR fecha_fin IS NULL)
) ENGINE=InnoDB;
INSERT INTO sancion_nueva (
        id_sancion,id_detalle,causa,motivo,fecha,estado,fecha_cierre,dni_cierre,justificacion_cierre,
        gravedad,dias_leve,dias_grave,dias_espera_perdida,fecha_inicio_nivel,fecha_fin,fecha_revision,
        fecha_regularizacion,tipo_regularizacion,dni_regularizacion,observacion_regularizacion,
        id_bien_reposicion,fecha_recuperacion_original)
        SELECT s.id_sancion,i.id_detalle,i.tipo,s.motivo,s.fecha,s.estado,
            s.fecha_levantamiento,s.dni_levantamiento,s.justificacion_levantamiento,
            s.gravedad,s.dias_leve,s.dias_grave,s.dias_espera_perdida,s.fecha_inicio_nivel,s.fecha_fin,s.fecha_revision,
            s.fecha_regularizacion,s.tipo_regularizacion,s.dni_regularizacion,s.observacion_regularizacion,
            s.id_bien_reposicion,s.fecha_recuperacion_original
        FROM sancion s JOIN incidencia i ON i.id_incidencia=s.id_incidencia_ref;
IF (SELECT COUNT(*) FROM sancion_nueva)<>(SELECT COUNT(*) FROM sancion) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Las cantidades de sanciones no coinciden.'; END IF;
SET @sr_ddl=CONCAT('ALTER TABLE sancion_nueva AUTO_INCREMENT=',@sr_sancion); PREPARE sr_stmt FROM @sr_ddl; EXECUTE sr_stmt; DEALLOCATE PREPARE sr_stmt;
RENAME TABLE sancion TO sancion_legacy, sancion_nueva TO sancion, incidencia TO incidencia_legacy;
START TRANSACTION;
INSERT INTO historial_estado
        (entidad,id_entidad,estado_nuevo,fecha,dni_responsable,observacion,datos)
        SELECT 'INCIDENCIA_HISTORICA',i.id_detalle,i.estado,i.fecha,i.dni_registrador,i.descripcion,
            JSON_OBJECT('id_incidencia',i.id_incidencia,'id_sancion',s.id_sancion,'causa',i.tipo,
                        'descripcion_sancion',s.descripcion)
        FROM incidencia_legacy i LEFT JOIN sancion_legacy s ON s.id_incidencia_ref=i.id_incidencia
        WHERE NOT EXISTS(SELECT 1 FROM historial_estado h
            WHERE h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=i.id_detalle
              AND h.datos->>'$.id_incidencia'=CAST(i.id_incidencia AS CHAR));
IF EXISTS(SELECT 1 FROM incidencia_legacy i
        WHERE NOT EXISTS(SELECT 1 FROM historial_estado h
            WHERE h.entidad='INCIDENCIA_HISTORICA' AND h.id_entidad=i.id_detalle
              AND h.datos->>'$.id_incidencia'=CAST(i.id_incidencia AS CHAR))) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Quedaron incidencias pendientes de archivar.'; END IF;
COMMIT;
SET SESSION sql_safe_updates=v_safe;
SELECT TRUE AS cambiada;
END$$
DELIMITER ;
CALL sr_migrar_sanciones();
DROP PROCEDURE sr_migrar_sanciones;
