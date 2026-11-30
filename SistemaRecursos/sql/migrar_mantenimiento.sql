-- MySQL 8.0.16+. Selecciona primero la base con USE.
-- Ejecuta el archivo completo, con respaldo y la aplicacion detenida.
-- Conserva mantenimiento_bien y permite repetir la migracion.
SET NAMES utf8mb4;
DELIMITER $$
DROP PROCEDURE IF EXISTS sr_evento_mantenimiento$$
CREATE PROCEDURE sr_evento_mantenimiento(
    IN p_id INT, IN p_bien INT, IN p_fase VARCHAR(12),
    IN p_anterior VARCHAR(30), IN p_nuevo VARCHAR(30), IN p_fecha DATETIME,
    IN p_actor VARCHAR(8), IN p_observacion VARCHAR(255), IN p_datos JSON,
    OUT p_insertado INT
)
evento: BEGIN
    DECLARE v_prioridad INT;
    DECLARE v_cantidad INT;
    DECLARE v_historial INT;
    DECLARE v_datos JSON;
    SET p_insertado=0;
    IF EXISTS(SELECT 1 FROM historial_estado
        WHERE entidad='BIEN_MATERIAL' AND id_entidad=p_bien
          AND estado_anterior <=> p_anterior AND estado_nuevo=p_nuevo
          AND dni_responsable <=> p_actor
          AND datos->>'$.id_mantenimiento_anterior'=CAST(p_id AS CHAR)
          AND datos->>'$.fase_mantenimiento'=p_fase) THEN
        LEAVE evento;
    END IF;
    SELECT MIN(CASE
        WHEN LEFT(COALESCE(observacion,''),CHAR_LENGTH(CONCAT('Mantenimiento #',p_id,' ',IF(p_fase='envio','abierto','cerrado'),':')))
             =CONCAT('Mantenimiento #',p_id,' ',IF(p_fase='envio','abierto','cerrado'),':') THEN 0
        WHEN fecha=p_fecha THEN 1
        WHEN COALESCE(p_observacion,'')<>'' AND observacion=p_observacion
             AND ABS(TIMESTAMPDIFF(SECOND,fecha,p_fecha))<=5 THEN 2 ELSE NULL END)
    INTO v_prioridad FROM historial_estado
    WHERE entidad='BIEN_MATERIAL' AND id_entidad=p_bien
      AND estado_anterior <=> p_anterior AND estado_nuevo=p_nuevo
      AND dni_responsable <=> p_actor
      AND NOT JSON_CONTAINS_PATH(COALESCE(datos,JSON_OBJECT()),'one','$.id_mantenimiento_anterior');

    SET p_datos=JSON_SET(p_datos,'$.id_mantenimiento_anterior',p_id,'$.fase_mantenimiento',p_fase);
    IF v_prioridad IS NULL THEN
        INSERT INTO historial_estado
            (entidad,id_entidad,estado_anterior,estado_nuevo,fecha,dni_responsable,observacion,datos)
        VALUES ('BIEN_MATERIAL',p_bien,p_anterior,p_nuevo,p_fecha,p_actor,p_observacion,p_datos);
        SET p_insertado=1;
    ELSE
        SELECT COUNT(*),MIN(id_historial_estado) INTO v_cantidad,v_historial
        FROM historial_estado
        WHERE entidad='BIEN_MATERIAL' AND id_entidad=p_bien
          AND estado_anterior <=> p_anterior AND estado_nuevo=p_nuevo
          AND dni_responsable <=> p_actor
          AND NOT JSON_CONTAINS_PATH(COALESCE(datos,JSON_OBJECT()),'one','$.id_mantenimiento_anterior')
          AND CASE
            WHEN LEFT(COALESCE(observacion,''),CHAR_LENGTH(CONCAT('Mantenimiento #',p_id,' ',IF(p_fase='envio','abierto','cerrado'),':')))
                 =CONCAT('Mantenimiento #',p_id,' ',IF(p_fase='envio','abierto','cerrado'),':') THEN 0
            WHEN fecha=p_fecha THEN 1
            WHEN COALESCE(p_observacion,'')<>'' AND observacion=p_observacion
                 AND ABS(TIMESTAMPDIFF(SECOND,fecha,p_fecha))<=5 THEN 2 ELSE NULL END=v_prioridad;
        IF v_cantidad<>1 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hay varios eventos posibles para un mantenimiento; revisa el historial.';
        END IF;
        SELECT CASE WHEN datos IS NULL THEN JSON_OBJECT()
                    WHEN JSON_TYPE(datos)='OBJECT' THEN datos
                    ELSE JSON_OBJECT('datos_historial_original',datos) END
        INTO v_datos FROM historial_estado WHERE id_historial_estado=v_historial;
        SET v_datos=JSON_MERGE_PATCH(v_datos,p_datos);
        IF p_fase='recepcion' THEN
            SET v_datos=JSON_SET(v_datos,'$.observacion_cierre',p_observacion);
        END IF;
        UPDATE historial_estado SET fecha=p_fecha,datos=v_datos WHERE id_historial_estado=v_historial;
    END IF;
END$$

DROP PROCEDURE IF EXISTS sr_migrar_mantenimiento$$
CREATE PROCEDURE sr_migrar_mantenimiento()
principal: BEGIN
    DECLARE terminado BOOLEAN DEFAULT FALSE;
    DECLARE v_id,v_bien,v_insertado,v_eventos,v_nuevos INT DEFAULT 0;
    DECLARE v_tipo,v_anterior,v_resultado VARCHAR(30);
    DECLARE v_motivo,v_cierre VARCHAR(255);
    DECLARE v_apertura,v_responsable VARCHAR(8);
    DECLARE v_inicio,v_fin DATETIME;
    DECLARE v_estimada DATE;
    DECLARE v_datos JSON;
    DECLARE mantenimientos CURSOR FOR
        SELECT id_mantenimiento,id_bien,tipo,motivo,estado_previo,fecha_inicio,
               fecha_fin_estimada,dni_apertura,fecha_fin_real,dni_cierre,resultado,observacion_cierre
        FROM mantenimiento_bien ORDER BY id_mantenimiento;
    DECLARE CONTINUE HANDLER FOR NOT FOUND SET terminado=TRUE;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
    IF NOT EXISTS(SELECT 1 FROM information_schema.tables
                  WHERE table_schema=DATABASE() AND table_name='mantenimiento_bien') THEN
        SELECT 0 AS verificados,0 AS insertados;
        LEAVE principal;
    END IF;
    START TRANSACTION;
    OPEN mantenimientos;
    ciclo: LOOP
        FETCH mantenimientos INTO v_id,v_bien,v_tipo,v_motivo,v_anterior,v_inicio,
                                  v_estimada,v_apertura,v_fin,v_responsable,v_resultado,v_cierre;
        IF terminado THEN LEAVE ciclo; END IF;
        SET v_datos=JSON_OBJECT('tipo_mantenimiento',v_tipo,'motivo_mantenimiento',v_motivo);
        IF v_estimada IS NOT NULL THEN
            SET v_datos=JSON_SET(v_datos,'$.fecha_fin_estimada',DATE_FORMAT(v_estimada,'%Y-%m-%d'));
        END IF;
        CALL sr_evento_mantenimiento(v_id,v_bien,'envio',v_anterior,'MANTENIMIENTO',
             v_inicio,v_apertura,v_motivo,v_datos,v_insertado);
        SET v_eventos=v_eventos+1,v_nuevos=v_nuevos+v_insertado;
        IF v_fin IS NOT NULL THEN
            CALL sr_evento_mantenimiento(v_id,v_bien,'recepcion','MANTENIMIENTO',v_resultado,
                 v_fin,v_responsable,v_cierre,JSON_OBJECT('observacion_cierre',v_cierre),v_insertado);
            SET v_eventos=v_eventos+1,v_nuevos=v_nuevos+v_insertado;
        END IF;
    END LOOP;
    CLOSE mantenimientos;
    COMMIT;
    SELECT v_eventos AS verificados,v_nuevos AS insertados;
END$$
DELIMITER ;
CALL sr_migrar_mantenimiento();
DROP PROCEDURE sr_migrar_mantenimiento;
DROP PROCEDURE sr_evento_mantenimiento;
