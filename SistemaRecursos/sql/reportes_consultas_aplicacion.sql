-- Vistas de consulta de los reportes e historiales del sistema (MySQL 8).
-- Usa la base de pruebas de datos_prueba.sql. Si instalaste con schema.sql,
-- cambia el USE a prestamos_escuela.
-- Las vistas de historial muestran la cronología para consultas directas en SQL.

USE prestamos_escuela_pruebas;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 01. Personas
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_personas AS
SELECT
    per.dni, per.nombres, per.apellidos,
    CASE
        WHEN e.dni IS NOT NULL THEN 'ESTUDIANTE'
        WHEN doc.dni IS NOT NULL THEN 'DOCENTE'
        WHEN a.dni IS NOT NULL THEN 'ADMINISTRATIVO'
        ELSE 'SIN_TIPO'
    END AS tipo_persona,
    per.telefono, per.correo, per.estado
FROM persona per
LEFT JOIN estudiante e ON e.dni = per.dni
LEFT JOIN docente doc ON doc.dni = per.dni
LEFT JOIN administrativo a ON a.dni = per.dni
ORDER BY per.apellidos, per.nombres, per.dni;


-- 02. Daños y pérdidas. Una fila por cambio de estado registrado.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_danos_y_perdidas AS
SELECT
    h.id_historial_estado, h.fecha, b.id_bien,
    b.codigo_inventario, r.nombre AS recurso, c.nombre AS categoria,
    h.estado_nuevo AS tipo_evento, b.estado AS estado_actual,
    h.dni_responsable AS dni_registrador,
    CONCAT(reg.nombres, ' ', reg.apellidos) AS registrado_por,
    h.observacion, c.id_categoria
FROM historial_estado h
JOIN bien_material b ON b.id_bien = h.id_entidad
JOIN recurso r ON r.id_recurso = b.id_recurso
JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
LEFT JOIN persona reg ON reg.dni = h.dni_responsable
WHERE h.entidad = 'BIEN_MATERIAL'
  AND h.estado_nuevo IN ('DANADO', 'PERDIDO')
  AND NOT (h.estado_anterior <=> h.estado_nuevo)
ORDER BY h.fecha DESC, h.id_historial_estado DESC;


-- 03. Préstamos. Una fila por bien. El estado general se calcula por préstamo.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_prestamos AS
WITH RECURSIVE
participantes_ordenados AS (
    SELECT
        pp.id_prestamo,
        ROW_NUMBER() OVER (
            PARTITION BY pp.id_prestamo ORDER BY pp.id_participante
        ) AS orden,
        COUNT(*) OVER (PARTITION BY pp.id_prestamo) AS cantidad,
        CONCAT(per.nombres, ' ', per.apellidos, ' (', pp.dni_persona, ')') AS nombre
    FROM participante_prestamo pp
    JOIN persona per ON per.dni = pp.dni_persona
),
-- El ancho admite los 100 participantes adicionales que acepta el sistema.
participantes_por_prestamo AS (
    SELECT id_prestamo, orden, cantidad,
        CAST(nombre AS CHAR(22000) CHARACTER SET utf8mb4) AS nombres
    FROM participantes_ordenados
    WHERE orden = 1
    UNION ALL
    SELECT siguiente.id_prestamo, siguiente.orden, anterior.cantidad,
        CONCAT(anterior.nombres, '; ', siguiente.nombre)
    FROM participantes_por_prestamo anterior
    JOIN participantes_ordenados siguiente
        ON siguiente.id_prestamo = anterior.id_prestamo
       AND siguiente.orden = anterior.orden + 1
),
estado_por_prestamo AS (
    SELECT id_prestamo,
        CASE
            WHEN SUM(fecha_devolucion IS NULL AND fecha_regularizacion IS NULL) = 0
                THEN IF(SUM(fecha_regularizacion IS NOT NULL) > 0, 'REGULARIZADO', 'DEVUELTO')
            WHEN SUM(fecha_devolucion IS NULL AND fecha_regularizacion IS NULL
                     AND fecha_limite_devolucion < UTC_TIMESTAMP()) > 0 THEN 'VENCIDO'
            WHEN SUM(fecha_devolucion IS NOT NULL OR fecha_regularizacion IS NOT NULL) > 0
                THEN 'PARCIALMENTE_DEVUELTO'
            ELSE 'ACTIVO'
        END AS estado_prestamo
    FROM detalle_prestamo
    GROUP BY id_prestamo
)
SELECT
    p.id_prestamo, p.dni_persona,
    CONCAT(per.nombres, ' ', per.apellidos) AS solicitante,
    p.tipo_prestamo, p.fecha_entrega,
    b.codigo_inventario, r.nombre AS recurso, c.nombre AS categoria,
    d.fecha_limite_devolucion, d.fecha_devolucion,
    CASE
        WHEN d.fecha_regularizacion IS NOT NULL THEN 'REGULARIZADO'
        WHEN d.fecha_devolucion IS NOT NULL THEN 'DEVUELTO'
        WHEN b.estado = 'PERDIDO' THEN 'PERDIDO'
        WHEN d.fecha_limite_devolucion < UTC_TIMESTAMP() THEN 'VENCIDO'
        ELSE 'PENDIENTE'
    END AS situacion,
    COALESCE(adicionales.nombres, '') AS participantes_adicionales,
    per.tipo_persona, estado.estado_prestamo, c.id_categoria, d.id_detalle
FROM prestamo p
JOIN reporte_personas per ON per.dni = p.dni_persona
JOIN detalle_prestamo d ON d.id_prestamo = p.id_prestamo
JOIN estado_por_prestamo estado ON estado.id_prestamo = p.id_prestamo
JOIN bien_material b ON b.id_bien = d.id_bien
JOIN recurso r ON r.id_recurso = b.id_recurso
JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
LEFT JOIN participantes_por_prestamo adicionales
    ON p.tipo_prestamo = 'GRUPAL'
   AND adicionales.id_prestamo = p.id_prestamo
   AND adicionales.orden = adicionales.cantidad
ORDER BY p.fecha_entrega DESC, p.id_prestamo DESC, d.id_detalle;


-- 04. Sanciones. La sanción se vincula directamente al detalle del préstamo.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_sanciones AS
SELECT
    s.id_sancion, s.gravedad, s.fecha_fin, s.fecha_regularizacion, s.tipo_regularizacion,
    p.id_prestamo, p.dni_persona, p.solicitante,
    p.tipo_prestamo, p.codigo_inventario, p.recurso, p.categoria,
    s.fecha, s.causa, s.motivo, s.estado, s.fecha_cierre, s.justificacion_cierre,
    p.participantes_adicionales, p.id_categoria, p.id_detalle
FROM sancion s
JOIN reporte_prestamos p ON p.id_detalle = s.id_detalle
ORDER BY s.fecha DESC, s.id_sancion DESC;


-- 05. Reservas. Una fila por unidad solicitada, incluso sin asignación de inventario.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_solicitudes_y_reservas AS
SELECT
    p.id_reserva, p.dni_persona,
    CONCAT(per.nombres, ' ', per.apellidos) AS solicitante,
    r.nombre AS recurso, c.nombre AS categoria,
    p.fecha_solicitud, p.fecha_requerida, p.estado, p.fecha_limite_vencimiento,
    per.tipo_persona,
    per.tipo_persona = 'ESTUDIANTE' AS es_estudiante,
    per.tipo_persona = 'DOCENTE' AS es_docente,
    per.tipo_persona = 'ADMINISTRATIVO' AS es_administrativo,
    CASE WHEN JSON_LENGTH(p.participantes) > 0 THEN 'GRUPAL' ELSE 'INDIVIDUAL' END AS tipo_reserva,
    c.id_categoria, d.id_detalle_reserva
FROM reserva p
JOIN reporte_personas per ON per.dni = p.dni_persona
JOIN detalle_reserva d ON d.id_reserva = p.id_reserva
JOIN recurso r ON r.id_recurso = d.id_recurso
JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
ORDER BY p.fecha_solicitud DESC, p.id_reserva DESC, d.id_detalle_reserva;


-- 06. Inventario
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_inventario AS
SELECT
    b.id_bien, b.codigo_inventario, b.identificador_sistema,
    r.nombre AS recurso, c.nombre AS categoria,
    r.marca, r.modelo, b.numero_serie,
    b.estado, b.ubicacion, b.fecha_adquisicion, b.fecha_registro, c.id_categoria
FROM bien_material b
JOIN recurso r ON r.id_recurso = b.id_recurso
JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
ORDER BY r.nombre, b.codigo_inventario, b.id_bien;


-- 07. Bienes vencidos. Excluye entregas devueltas o regularizadas.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_bienes_atrasados AS
SELECT
    p.id_prestamo, p.dni_persona,
    CONCAT(per.nombres, ' ', per.apellidos) AS solicitante,
    b.codigo_inventario, r.nombre AS recurso,
    p.fecha_entrega, d.fecha_limite_devolucion,
    TIMESTAMPDIFF(SECOND, d.fecha_limite_devolucion, UTC_TIMESTAMP()) / 60 AS retraso_minutos,
    c.nombre AS categoria, c.id_categoria, d.id_detalle
FROM detalle_prestamo d
JOIN prestamo p ON p.id_prestamo = d.id_prestamo
JOIN persona per ON per.dni = p.dni_persona
JOIN bien_material b ON b.id_bien = d.id_bien
JOIN recurso r ON r.id_recurso = b.id_recurso
JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
WHERE d.fecha_devolucion IS NULL
  AND d.fecha_regularizacion IS NULL
  AND d.fecha_limite_devolucion < UTC_TIMESTAMP()
ORDER BY d.fecha_limite_devolucion, p.id_prestamo, d.id_detalle;


-- 08. Devoluciones y cumplimiento
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_devoluciones_y_cumplimiento AS
SELECT
    p.id_prestamo, p.dni_persona, p.solicitante,
    p.tipo_prestamo, p.codigo_inventario, p.recurso, p.categoria,
    p.fecha_entrega, d.fecha_limite_devolucion, d.fecha_devolucion, d.condicion_devolucion,
    (
        SELECT h.datos->>'$.evaluacion_danio'
        FROM historial_estado h
        WHERE h.entidad = 'BIEN_MATERIAL'
          AND h.id_entidad = d.id_bien
          AND h.datos->>'$.id_detalle' = CAST(d.id_detalle AS CHAR)
          AND h.datos->>'$.fecha_devolucion' = REPLACE(CAST(d.fecha_devolucion AS CHAR), ' ', 'T')
        ORDER BY h.id_historial_estado DESC
        LIMIT 1
    ) AS evaluacion_danio,
    d.observaciones_devolucion,
    CASE
        WHEN d.fecha_devolucion <= d.fecha_limite_devolucion THEN 'A_TIEMPO'
        ELSE 'TARDIA'
    END AS cumplimiento,
    GREATEST(TIMESTAMPDIFF(SECOND, d.fecha_limite_devolucion, d.fecha_devolucion) / 60, 0) AS retraso_minutos,
    p.participantes_adicionales, p.id_categoria, d.id_detalle
FROM detalle_prestamo d
JOIN reporte_prestamos p ON p.id_detalle = d.id_detalle
WHERE d.fecha_devolucion IS NOT NULL
ORDER BY d.fecha_devolucion DESC, p.id_prestamo DESC, d.id_detalle;


-- Hechos compartidos por las dos cronologías.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW consulta_eventos_historial AS
WITH auditoria AS (
    SELECT h.*,
        CASE
            WHEN h.entidad IN ('RECTIFICACION_DEVOLUCION', 'INCIDENCIA_HISTORICA') THEN h.id_entidad
            WHEN h.entidad = 'SANCION' THEN s.id_detalle
            WHEN h.entidad = 'PRESTAMO' THEN COALESCE(
                CAST(h.datos->>'$.id_detalle' AS UNSIGNED),
                a.id_detalle,
                CAST(REGEXP_SUBSTR(
                    REGEXP_SUBSTR(h.observacion,
                        '^(Solicitud( de ampliación)? #[0-9]+ aprobada[.] +)?Detalle #[0-9]+:|^Discrepancia en detalle #[0-9]+:|^Rectificación de devolución del detalle #[0-9]+[.]'),
                    '[0-9]+(?=[:.]$)') AS UNSIGNED)
            )
        END AS detalle_asociado
    FROM historial_estado h
    LEFT JOIN sancion s ON h.entidad = 'SANCION' AND s.id_sancion = h.id_entidad
    LEFT JOIN solicitud_ampliacion a
        ON h.entidad = 'PRESTAMO' AND h.estado_nuevo = 'SOLICITUD_RECHAZADA'
       AND h.datos->>'$.id_detalle' IS NULL AND a.id_prestamo = h.id_entidad
       AND a.id_solicitud = CAST(REGEXP_SUBSTR(
           REGEXP_SUBSTR(h.observacion, '^Solicitud( de ampliación)? #[0-9]+'), '[0-9]+$') AS UNSIGNED)
),
eventos AS (
    SELECT
        CONCAT('auditoria-', h.id_historial_estado) AS clave_evento,
        h.fecha,
        CASE
            WHEN h.entidad = 'BIEN_MATERIAL' THEN 'Estado del bien'
            WHEN h.entidad = 'PERSONA' THEN 'Estado de la persona'
            WHEN h.entidad = 'CUENTA' THEN 'Estado de la cuenta'
            WHEN h.entidad = 'RESERVA' THEN
                IF(h.estado_anterior IS NULL AND h.estado_nuevo = 'EN_ESPERA',
                   'Reserva registrada', 'Estado de reserva')
            WHEN h.entidad = 'PRESTAMO' THEN CASE
                WHEN h.estado_nuevo = 'SOLICITUD_RECHAZADA' THEN 'Solicitud de ampliación rechazada'
                WHEN h.datos->>'$.evento' = 'AMPLIACION_PLAZO'
                     OR h.observacion REGEXP '^(Solicitud( de ampliación)? #[0-9]+ aprobada[.] +)?Detalle #[0-9]+:'
                    THEN 'Ampliación de plazo'
                WHEN h.datos->>'$.evento' = 'DISCREPANCIA_DEVOLUCION'
                     OR h.observacion REGEXP '^Discrepancia en detalle #[0-9]+:'
                    THEN 'Discrepancia de devolución'
                WHEN h.observacion REGEXP '^Rectificación de devolución del detalle #[0-9]+[.]'
                    THEN 'Rectificación de devolución'
                WHEN h.estado_anterior <=> h.estado_nuevo THEN 'Seguimiento del préstamo'
                ELSE 'Estado del préstamo'
            END
            WHEN h.entidad = 'SANCION' THEN CASE
                WHEN h.estado_anterior IS NULL AND h.estado_nuevo = 'ACTIVA' THEN 'Sanción aplicada'
                WHEN (h.estado_anterior <=> h.estado_nuevo)
                     AND h.observacion REGEXP '^Regularización (DEVOLUCION|RECUPERACION|REPARACION|REPOSICION|VERIFICACION):'
                    THEN 'Regularización de sanción'
                WHEN h.estado_anterior <=> h.estado_nuevo THEN 'Estado de sanción'
                WHEN h.estado_nuevo = 'LEVANTADA' THEN 'Levantamiento de sanción'
                WHEN h.estado_nuevo = 'CUMPLIDA' THEN 'Cumplimiento de sanción'
                WHEN h.estado_nuevo = 'ANULADA' THEN 'Anulación de sanción'
                ELSE 'Estado de sanción'
            END
            WHEN h.entidad = 'RECTIFICACION_DEVOLUCION' THEN 'Rectificación de devolución'
            WHEN h.entidad = 'INCIDENCIA_HISTORICA' THEN 'Incidencia histórica'
            ELSE CONCAT('Estado de ', LOWER(REPLACE(h.entidad, '_', ' ')))
        END AS evento,
        h.entidad, h.id_entidad, h.id_historial_estado,
        IF(h.entidad = 'BIEN_MATERIAL', h.id_entidad, NULL) AS id_bien,
        h.detalle_asociado AS id_detalle,
        IF(h.entidad = 'PRESTAMO', h.id_entidad, NULL) AS id_prestamo,
        IF(h.entidad = 'RESERVA', h.id_entidad, NULL) AS id_reserva,
        NULL AS dni_solicitante,
        h.dni_responsable AS dni_registrador, h.dni_objetivo,
        h.estado_anterior, h.estado_nuevo, h.observacion
    FROM auditoria h
    WHERE h.entidad <> 'PRESTAMO'
       OR h.observacion IS NULL
       OR h.observacion NOT REGEXP '^Rectificación de devolución del detalle #[0-9]+[.]'
       OR NOT EXISTS (
           SELECT 1 FROM historial_estado x
           WHERE x.entidad = 'RECTIFICACION_DEVOLUCION' AND x.id_entidad = h.detalle_asociado
       )

    UNION ALL
    SELECT CONCAT('entrega-', d.id_detalle), p.fecha_entrega, 'Entrega del bien',
        'DETALLE_PRESTAMO', d.id_detalle, NULL, NULL, d.id_detalle, NULL, NULL,
        NULL, p.dni_encargado, NULL, NULL, 'PRESTADO', d.observaciones_entrega
    FROM detalle_prestamo d JOIN prestamo p ON p.id_prestamo = d.id_prestamo
    WHERE p.fecha_entrega IS NOT NULL

    UNION ALL
    SELECT CONCAT('devolucion-', d.id_detalle), d.fecha_devolucion, 'Devolución del bien',
        'DETALLE_PRESTAMO', d.id_detalle, NULL, NULL, d.id_detalle, NULL, NULL,
        NULL, d.dni_encargado_devolucion, NULL,
        recepcion.estado_anterior, recepcion.estado_nuevo, d.observaciones_devolucion
    FROM detalle_prestamo d
    LEFT JOIN historial_estado recepcion ON recepcion.id_historial_estado = (
        SELECT MAX(h.id_historial_estado) FROM historial_estado h
        WHERE h.entidad = 'BIEN_MATERIAL' AND h.id_entidad = d.id_bien
          AND h.datos->>'$.evento' = 'DEVOLUCION'
          AND h.datos->>'$.id_prestamo' = CAST(d.id_prestamo AS CHAR)
          AND h.datos->>'$.id_detalle' = CAST(d.id_detalle AS CHAR)
          AND h.datos->>'$.fecha_devolucion' = REPLACE(CAST(d.fecha_devolucion AS CHAR), ' ', 'T')
    )
    WHERE d.fecha_devolucion IS NOT NULL

    UNION ALL
    SELECT CONCAT('rectificacion-original-', h.id_historial_estado),
        CAST(REPLACE(h.datos->>'$.fecha_devolucion_original', 'T', ' ') AS DATETIME),
        'Devolución original rectificada', 'DETALLE_PRESTAMO', h.id_entidad,
        h.id_historial_estado, NULL, h.id_entidad, NULL, NULL,
        NULL, h.dni_objetivo, NULL, NULL, NULL, h.datos->>'$.observacion_original'
    FROM historial_estado h
    WHERE h.entidad = 'RECTIFICACION_DEVOLUCION'
      AND h.datos->>'$.fecha_devolucion_original' IS NOT NULL

    UNION ALL
    SELECT CONCAT('reposicion-', d.id_detalle), d.fecha_regularizacion, 'Regularización por reposición',
        'DETALLE_PRESTAMO', d.id_detalle, NULL, NULL, d.id_detalle, NULL, NULL,
        NULL, NULL, NULL, NULL, 'REGULARIZADO', NULL
    FROM detalle_prestamo d
    WHERE d.fecha_regularizacion IS NOT NULL

    UNION ALL
    SELECT CONCAT('reserva-', r.id_reserva), r.fecha_solicitud, 'Reserva registrada',
        'RESERVA', r.id_reserva, NULL, NULL, NULL, NULL, r.id_reserva,
        NULL, NULL, NULL, NULL, 'EN_ESPERA', r.observaciones
    FROM reserva r
    WHERE NOT EXISTS (
        SELECT 1 FROM historial_estado h
        WHERE h.entidad = 'RESERVA' AND h.id_entidad = r.id_reserva
          AND h.estado_anterior IS NULL AND h.estado_nuevo = 'EN_ESPERA'
    )

    UNION ALL
    SELECT CONCAT('solicitud-', a.id_solicitud), a.fecha_solicitud, 'Solicitud de ampliación',
        'SOLICITUD_AMPLIACION', a.id_solicitud, NULL, NULL, a.id_detalle, NULL, NULL,
        a.dni_solicitante, NULL, NULL, NULL, 'PENDIENTE', a.motivo
    FROM solicitud_ampliacion a

    UNION ALL
    SELECT CONCAT('resolucion-', a.id_solicitud), a.fecha_resolucion, 'Resolución de ampliación',
        'SOLICITUD_AMPLIACION', a.id_solicitud, NULL, NULL, a.id_detalle, NULL, NULL,
        a.dni_solicitante, a.dni_resolucion, NULL, 'PENDIENTE', a.estado, a.observacion_resolucion
    FROM solicitud_ampliacion a
    WHERE a.fecha_resolucion IS NOT NULL

    UNION ALL
    SELECT CONCAT('sancion-', s.id_sancion), s.fecha, 'Sanción aplicada',
        'SANCION', s.id_sancion, NULL, NULL, s.id_detalle, NULL, NULL,
        NULL, NULL, NULL, NULL, 'ACTIVA', s.motivo
    FROM sancion s
    WHERE NOT EXISTS (
        SELECT 1 FROM historial_estado h
        WHERE h.entidad = 'SANCION' AND h.id_entidad = s.id_sancion
          AND h.estado_anterior IS NULL AND h.estado_nuevo = 'ACTIVA'
    )

    UNION ALL
    SELECT CONCAT('regularizacion-sancion-', s.id_sancion), s.fecha_regularizacion, 'Regularización de sanción',
        'SANCION', s.id_sancion, NULL, NULL, s.id_detalle, NULL, NULL,
        NULL, s.dni_regularizacion, NULL, NULL, 'REGULARIZADA', s.observacion_regularizacion
    FROM sancion s
    WHERE s.fecha_regularizacion IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM historial_estado h
          WHERE h.entidad = 'SANCION' AND h.id_entidad = s.id_sancion
            AND (h.estado_anterior <=> h.estado_nuevo)
            AND (h.dni_responsable <=> s.dni_regularizacion)
            AND h.observacion = LEFT(CONCAT(
                'Regularización ', s.tipo_regularizacion, ': ', COALESCE(s.observacion_regularizacion, '')
            ), 255)
      )

    UNION ALL
    SELECT CONCAT('cierre-sancion-', s.id_sancion), s.fecha_cierre,
        CASE s.estado WHEN 'LEVANTADA' THEN 'Levantamiento de sanción'
                      WHEN 'CUMPLIDA' THEN 'Cumplimiento de sanción'
                      WHEN 'ANULADA' THEN 'Anulación de sanción'
                      ELSE 'Cierre de sanción' END,
        'SANCION', s.id_sancion, NULL, NULL, s.id_detalle, NULL, NULL,
        NULL, s.dni_cierre, NULL, NULL, s.estado, s.justificacion_cierre
    FROM sancion s
    WHERE s.fecha_cierre IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM historial_estado h
        WHERE h.entidad = 'SANCION' AND h.id_entidad = s.id_sancion
          AND h.estado_nuevo = s.estado AND NOT (h.estado_anterior <=> h.estado_nuevo)
    )
)
SELECT
    e.clave_evento, e.fecha, e.evento, e.entidad, e.id_entidad, e.id_historial_estado,
    CASE
        WHEN e.entidad = 'SANCION' THEN CONCAT('Sanción #', e.id_entidad)
        WHEN e.entidad = 'SOLICITUD_AMPLIACION' THEN CONCAT('Solicitud de ampliación #', e.id_entidad)
        WHEN e.entidad = 'PERSONA' THEN CONCAT('DNI ', e.dni_objetivo)
        WHEN e.entidad = 'CUENTA' THEN CONCAT('Cuenta #', e.id_entidad)
        WHEN p.id_prestamo IS NOT NULL THEN CONCAT('Préstamo #', p.id_prestamo,
            COALESCE(CONCAT(' / detalle #', d.id_detalle), ''))
        WHEN e.id_reserva IS NOT NULL THEN CONCAT('Reserva #', e.id_reserva)
        WHEN e.id_bien IS NOT NULL THEN CONCAT('Bien #', e.id_bien)
        WHEN e.id_entidad IS NOT NULL THEN CONCAT(e.entidad, ' #', e.id_entidad)
    END AS referencia,
    COALESCE(e.id_bien, d.id_bien) AS id_bien, d.id_detalle, p.id_prestamo, e.id_reserva,
    COALESCE(e.dni_solicitante, p.dni_persona, r.dni_persona) AS dni_solicitante,
    e.dni_registrador, e.dni_objetivo, e.estado_anterior, e.estado_nuevo, e.observacion
FROM eventos e
LEFT JOIN detalle_prestamo d ON d.id_detalle = e.id_detalle
    AND (e.id_prestamo IS NULL OR e.id_prestamo = d.id_prestamo)
LEFT JOIN prestamo p ON p.id_prestamo = COALESCE(e.id_prestamo, d.id_prestamo)
LEFT JOIN reserva r ON r.id_reserva = e.id_reserva;


-- 09. Historial por bien. Las reservas se vinculan por la unidad asignada.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_historial_por_bien AS
WITH bienes_de_eventos AS (
    SELECT e.*, e.id_bien AS id_bien_consultado
    FROM consulta_eventos_historial e
    WHERE e.id_bien IS NOT NULL
    UNION ALL
    SELECT e.*, d.id_bien
    FROM consulta_eventos_historial e
    JOIN detalle_prestamo d ON d.id_prestamo = e.id_prestamo
    WHERE e.entidad = 'PRESTAMO' AND e.id_detalle IS NULL
      AND e.evento IN ('Estado del préstamo', 'Seguimiento del préstamo')
    UNION ALL
    SELECT e.*, asignacion.id_bien
    FROM consulta_eventos_historial e
    JOIN (
        SELECT DISTINCT id_reserva, id_bien
        FROM detalle_reserva WHERE id_bien IS NOT NULL
    ) asignacion ON asignacion.id_reserva = e.id_reserva
)
SELECT
    b.id_bien, b.codigo_inventario, b.recurso, b.estado AS estado_bien_actual,
    e.fecha, e.evento, e.referencia, e.entidad, e.id_entidad, e.id_historial_estado,
    e.id_prestamo, e.id_detalle, e.id_reserva, e.dni_solicitante,
    e.dni_registrador, CONCAT(reg.nombres, ' ', reg.apellidos) AS registrado_por,
    e.estado_anterior, e.estado_nuevo, e.observacion
FROM bienes_de_eventos e
JOIN reporte_inventario b ON b.id_bien = e.id_bien_consultado
LEFT JOIN persona reg ON reg.dni = e.dni_registrador
ORDER BY e.fecha DESC, e.clave_evento;


-- 10. Historial por persona. Cada evento indica cómo intervino la persona.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_historial_por_persona AS
WITH eventos AS (
    SELECT * FROM consulta_eventos_historial
),
intervenciones AS (
    SELECT clave_evento, dni_solicitante AS dni, 1 AS orden, 'Solicitante' AS intervencion
    FROM eventos WHERE dni_solicitante IS NOT NULL
    UNION ALL
    SELECT e.clave_evento, pp.dni_persona, 2, 'Participante'
    FROM eventos e JOIN participante_prestamo pp ON pp.id_prestamo = e.id_prestamo
    UNION ALL
    SELECT e.clave_evento, integrante.dni, 2, 'Participante'
    FROM eventos e
    JOIN reserva r ON r.id_reserva = e.id_reserva
    JOIN JSON_TABLE(COALESCE(r.participantes, JSON_ARRAY()), '$[*]'
        COLUMNS (dni VARCHAR(8) PATH '$')) integrante ON integrante.dni IS NOT NULL
    UNION ALL
    SELECT clave_evento, dni_registrador, 3,
        IF(evento IN ('Devolución del bien', 'Devolución original rectificada'),
           'Recepción', 'Gestión administrativa')
    FROM eventos WHERE dni_registrador IS NOT NULL
    UNION ALL
    SELECT clave_evento, dni_objetivo, 4, 'Persona afectada'
    FROM eventos WHERE dni_objetivo IS NOT NULL
),
personas_de_eventos AS (
    SELECT clave_evento, dni,
        GROUP_CONCAT(DISTINCT intervencion ORDER BY orden SEPARATOR ' / ') AS intervencion
    FROM intervenciones
    GROUP BY clave_evento, dni
)
SELECT
    per.dni, CONCAT(per.nombres, ' ', per.apellidos) AS nombre_completo, sujeto.intervencion,
    e.fecha, e.evento, e.referencia, e.entidad, e.id_entidad, e.id_historial_estado,
    e.id_prestamo, e.id_detalle, e.id_reserva, b.codigo_inventario, b.recurso,
    e.dni_solicitante, e.dni_registrador, CONCAT(reg.nombres, ' ', reg.apellidos) AS registrado_por,
    e.estado_anterior, e.estado_nuevo, e.observacion
FROM personas_de_eventos sujeto
JOIN persona per ON per.dni = sujeto.dni
JOIN eventos e ON e.clave_evento = sujeto.clave_evento
LEFT JOIN reporte_inventario b ON b.id_bien = e.id_bien
LEFT JOIN persona reg ON reg.dni = e.dni_registrador
ORDER BY e.fecha DESC, e.id_historial_estado DESC, e.clave_evento;


-- 11. Recursos. Una fila por recurso, incluso si no tiene bienes registrados.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_recursos AS
SELECT
    r.id_recurso, r.nombre AS recurso, c.id_categoria, c.nombre AS categoria,
    r.marca, r.modelo, r.descripcion,
    COUNT(b.id_bien) AS total_bienes,
    COUNT(CASE WHEN b.estado = 'DISPONIBLE' THEN 1 END) AS disponibles,
    COUNT(CASE WHEN b.estado = 'PRESTADO' THEN 1 END) AS prestados,
    COUNT(CASE WHEN b.estado = 'RESERVADO' THEN 1 END) AS reservados,
    COUNT(CASE WHEN b.estado = 'DANADO' THEN 1 END) AS danados,
    COUNT(CASE WHEN b.estado = 'MANTENIMIENTO' THEN 1 END) AS en_mantenimiento,
    COUNT(CASE WHEN b.estado = 'PERDIDO' THEN 1 END) AS perdidos
FROM recurso r
JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
LEFT JOIN bien_material b ON b.id_recurso = r.id_recurso
GROUP BY r.id_recurso, r.nombre, c.id_categoria, c.nombre,
    r.marca, r.modelo, r.descripcion
ORDER BY r.nombre, r.id_recurso;


-- 12. Políticas vigentes e históricas. El límite de bienes es el actual.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_politicas AS
SELECT
    p.id_politica, p.id_categoria, c.nombre AS categoria,
    p.tipo_persona, p.plazo_maximo, p.unidad_plazo,
    p.permite_salida, p.vigente, l.maximo_articulos AS maximo_articulos_actual
FROM politica_prestamo p
JOIN categoria_recurso c ON c.id_categoria = p.id_categoria
LEFT JOIN limite_articulos_prestamo l ON l.tipo_persona = p.tipo_persona
ORDER BY c.nombre, p.tipo_persona, p.vigente DESC, p.id_politica DESC;


-- 13. Solicitudes de ampliación. Una fila por solicitud y bien solicitado.
-- Las ampliaciones directas se consultan en el detalle del préstamo y su historial.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_ampliaciones AS
SELECT
    a.id_solicitud, d.id_prestamo, a.id_detalle,
    a.dni_solicitante, CONCAT(per.nombres, ' ', per.apellidos) AS solicitante,
    per.tipo_persona, r.id_recurso, r.nombre AS recurso,
    c.id_categoria, c.nombre AS categoria,
    b.id_bien, b.codigo_inventario, b.identificador_sistema,
    a.cantidad, a.unidad, a.motivo, a.fecha_solicitud,
    a.fecha_limite_anterior, a.fecha_limite_nueva,
    d.fecha_limite_devolucion AS fecha_limite_actual,
    a.estado, a.fecha_resolucion, a.dni_resolucion,
    CONCAT(res.nombres, ' ', res.apellidos) AS responsable_resolucion,
    a.observacion_resolucion
FROM solicitud_ampliacion a
JOIN detalle_prestamo d ON d.id_detalle = a.id_detalle
JOIN reporte_personas per ON per.dni = a.dni_solicitante
JOIN bien_material b ON b.id_bien = d.id_bien
JOIN recurso r ON r.id_recurso = b.id_recurso
JOIN categoria_recurso c ON c.id_categoria = r.id_categoria
LEFT JOIN persona res ON res.dni = a.dni_resolucion
ORDER BY a.fecha_solicitud DESC, a.id_solicitud DESC;


-- 14. Sesiones. Muestra el rol actual de la cuenta, sin exponer id_sesion.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW reporte_sesiones AS
SELECT
    u.id_usuario, u.dni_persona,
    CONCAT(p.nombres, ' ', p.apellidos) AS nombre_completo,
    u.nombre_usuario, u.rol, u.estado_cuenta,
    s.fecha_inicio, s.ultima_actividad, s.fecha_cierre
FROM sesion_usuario s
JOIN usuario_sistema u ON u.id_usuario = s.id_usuario
JOIN persona p ON p.dni = u.dni_persona
ORDER BY s.fecha_inicio DESC, u.id_usuario;


-- Ejemplos para consultar un bien o una persona.
-- SELECT * FROM reporte_historial_por_bien WHERE codigo_inventario = 'CODIGO';
-- SELECT * FROM reporte_historial_por_persona WHERE dni = '12345678';

-- Verificación de las vistas de reportes instaladas en la base seleccionada.
SELECT TABLE_NAME AS nombre_vista
FROM information_schema.VIEWS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN (
      'reporte_personas', 'reporte_danos_y_perdidas', 'reporte_prestamos',
      'reporte_sanciones', 'reporte_solicitudes_y_reservas', 'reporte_inventario',
      'reporte_bienes_atrasados', 'reporte_devoluciones_y_cumplimiento',
      'reporte_historial_por_bien', 'reporte_historial_por_persona',
      'reporte_recursos', 'reporte_politicas', 'reporte_ampliaciones',
      'reporte_sesiones'
  )
ORDER BY TABLE_NAME;
