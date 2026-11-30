-- MySQL 8.0.16+. Selecciona tu base con USE antes de ejecutar el archivo.
-- 1. Edita los datos de este bloque. Solo sirve si aun no existen cuentas.
-- Para una persona ya registrada: SET @admin_persona = NULL;
-- Para una persona nueva, usa un objeto JSON como el siguiente.
SET NAMES utf8mb4;
SET @admin_dni = '10000001';
SET @admin_usuario = 'ana';
SET @admin_persona = JSON_OBJECT(
    'tipo','ADMINISTRATIVO',
    'nombres','Ana', 'apellidos','Perez', 'correo','ana@example.edu',
    'codigo_empleado','ADM001', 'area','Administracion'
);
-- ESTUDIANTE: tipo, nombres, apellidos, correo, cui; opcionales ciclo y estado_matricula.
-- DOCENTE: tipo, nombres, apellidos, correo, codigo_docente,
--          departamento_academico, facultad y escuela_profesional.

DELIMITER $$
DROP PROCEDURE IF EXISTS sr_crear_administrador$$
CREATE PROCEDURE sr_crear_administrador(IN p_dni VARCHAR(255), IN p_usuario VARCHAR(255), IN p_persona JSON)
BEGIN
    DECLARE v_lock INT DEFAULT 0;
    DECLARE v_lock_nombre VARCHAR(64);
    DECLARE v_tipo VARCHAR(30);
    DECLARE v_campo VARCHAR(60);
    DECLARE v_campos JSON;
    DECLARE v_i INT DEFAULT 0;
    DECLARE v_codigo VARCHAR(43);
    DECLARE v_vence BIGINT;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        IF v_lock=1 THEN DO RELEASE_LOCK(v_lock_nombre); END IF;
        RESIGNAL;
    END;
    IF DATABASE() IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Selecciona primero la base con USE.';
    END IF;
    IF p_dni IS NULL OR NOT REGEXP_LIKE(p_dni,'^[0-9]{8}$','c') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='El DNI debe tener ocho digitos.';
    END IF;
    IF p_usuario IS NULL OR NOT REGEXP_LIKE(p_usuario,'^[A-Za-z0-9._-]{3,50}$','c') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Usuario invalido: usa de 3 a 50 letras, numeros, puntos, guiones o guiones bajos.';
    END IF;
    SET v_lock_nombre=CONCAT('sr_admin_',LEFT(SHA2(DATABASE(),256),50));
    SELECT GET_LOCK(v_lock_nombre,10) INTO v_lock;
    IF v_lock IS NULL OR v_lock<>1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='No se pudo bloquear el alta inicial; vuelve a intentarlo.';
    END IF;
    START TRANSACTION;
    IF EXISTS(SELECT 1 FROM usuario_sistema) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='La base ya tiene cuentas; el alta inicial no esta disponible.';
    END IF;
    IF EXISTS(SELECT 1 FROM persona WHERE dni=p_dni) THEN
        IF p_persona IS NOT NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='El DNI ya esta registrado. Usa @admin_persona = NULL.';
        END IF;
        IF NOT EXISTS(SELECT 1 FROM persona WHERE dni=p_dni AND estado='ACTIVA') THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='La persona debe estar activa para crear su cuenta.';
        END IF;
    ELSE
        IF p_persona IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='El DNI no esta registrado; completa @admin_persona.';
        END IF;
        SET v_tipo=UPPER(p_persona->>'$.tipo');
        IF v_tipo IS NULL OR v_tipo NOT IN ('ADMINISTRATIVO','ESTUDIANTE','DOCENTE') THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Indica un tipo institucional valido.';
        END IF;
        SET v_campos=JSON_ARRAY('nombres','apellidos','correo');
        SET v_campos=JSON_MERGE_PRESERVE(v_campos,CASE v_tipo
            WHEN 'ADMINISTRATIVO' THEN JSON_ARRAY('codigo_empleado','area')
            WHEN 'ESTUDIANTE' THEN JSON_ARRAY('cui')
            ELSE JSON_ARRAY('codigo_docente','departamento_academico','facultad','escuela_profesional') END);
        WHILE v_i<JSON_LENGTH(v_campos) DO
            SET v_campo=JSON_UNQUOTE(JSON_EXTRACT(v_campos,CONCAT('$[',v_i,']')));
            IF JSON_EXTRACT(p_persona,CONCAT('$.',v_campo)) IS NULL
                OR JSON_TYPE(JSON_EXTRACT(p_persona,CONCAT('$.',v_campo)))<>'STRING'
                OR TRIM(JSON_UNQUOTE(JSON_EXTRACT(p_persona,CONCAT('$.',v_campo))))='' THEN
                SET v_campo=CONCAT('Falta un dato obligatorio: ',v_campo);
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT=v_campo;
            END IF;
            SET v_i=v_i+1;
        END WHILE;
        INSERT INTO persona(dni,nombres,apellidos,correo,estado)
        VALUES(p_dni,TRIM(p_persona->>'$.nombres'),TRIM(p_persona->>'$.apellidos'),TRIM(p_persona->>'$.correo'),'ACTIVA');
        CASE v_tipo
            WHEN 'ADMINISTRATIVO' THEN
                INSERT INTO administrativo(dni,codigo_empleado,area)
                VALUES(p_dni,p_persona->>'$.codigo_empleado',p_persona->>'$.area');
            WHEN 'ESTUDIANTE' THEN
                INSERT INTO estudiante(dni,cui,ciclo,estado_matricula)
                VALUES(p_dni,p_persona->>'$.cui',p_persona->>'$.ciclo',COALESCE(p_persona->>'$.estado_matricula','VIGENTE'));
            WHEN 'DOCENTE' THEN
                INSERT INTO docente(dni,codigo_docente,departamento_academico,facultad,escuela_profesional)
                VALUES(p_dni,p_persona->>'$.codigo_docente',p_persona->>'$.departamento_academico',
                       p_persona->>'$.facultad',p_persona->>'$.escuela_profesional');
        END CASE;
    END IF;
    -- 32 bytes aleatorios en base64url, compatibles con la activacion de la web.
    SET v_codigo=REPLACE(REPLACE(REPLACE(TO_BASE64(RANDOM_BYTES(32)),'=',''),'+','-'),'/','_');
    SET v_vence=TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP())+86400;
    INSERT INTO usuario_sistema(dni_persona,nombre_usuario,contrasena_hash,debe_cambiar_clave,rol,estado_cuenta)
    VALUES(p_dni,p_usuario,CONCAT('activacion$',v_vence,'$',SHA2(v_codigo,256)),TRUE,'ADMINISTRADOR','ACTIVA');
    COMMIT;
    DO RELEASE_LOCK(v_lock_nombre);
    SET v_lock=0;
    SELECT p_usuario AS usuario,v_codigo AS codigo_activacion,
           'Abre /cuentas/activar dentro de 24 horas para elegir tu contrasena.' AS instrucciones;
END$$
DELIMITER ;
CALL sr_crear_administrador(@admin_dni,@admin_usuario,@admin_persona);
DROP PROCEDURE sr_crear_administrador;
