-- Selecciona el esquema del sistema antes de ejecutar este archivo.
-- Amplía los tipos de evento y conserva las filas existentes.
ALTER TABLE historial_estado
    MODIFY COLUMN entidad ENUM(
        'BIEN_MATERIAL','RESERVA','SANCION','PRESTAMO','CONFIGURACION_SANCIONES',
        'TIPO_PERSONA','AUTORIZACION_PROPIA','RECTIFICACION_DEVOLUCION','CUENTA',
        'INCIDENCIA_HISTORICA','PERSONA'
    ) NOT NULL;
