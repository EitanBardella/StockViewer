-- Cantidades: INTEGER en milésimas de la unidad base (cm3 o g).
-- Fechas: TEXT en formato ISO 'AAAA-MM-DD'.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS productos (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre_comercial TEXT NOT NULL CHECK (trim(nombre_comercial) <> ''),
    nombre_tecnico   TEXT NOT NULL CHECK (trim(nombre_tecnico) <> ''),
    tipo_unidad      TEXT NOT NULL CHECK (tipo_unidad IN ('VOLUMEN', 'MASA')),
    notas            TEXT NOT NULL DEFAULT '',
    creado_en        TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS lotes (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    producto_id       INTEGER NOT NULL REFERENCES productos (id),
    fecha_elaboracion TEXT NOT NULL CHECK (date(fecha_elaboracion) IS fecha_elaboracion),
    fecha_vencimiento TEXT NOT NULL CHECK (date(fecha_vencimiento) IS fecha_vencimiento),
    cantidad_inicial  INTEGER NOT NULL CHECK (cantidad_inicial > 0),
    stock_actual      INTEGER NOT NULL CHECK (stock_actual >= 0),
    -- Estado al momento de la última escritura. El vigente se calcula al listar.
    estado            TEXT NOT NULL CHECK (estado IN ('ACTIVO', 'AGOTADO', 'VENCIDO')),
    notas             TEXT NOT NULL DEFAULT '',
    creado_en         TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (fecha_vencimiento >= fecha_elaboracion)
);

CREATE TABLE IF NOT EXISTS movimientos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id    INTEGER NOT NULL REFERENCES lotes (id),
    tipo       TEXT NOT NULL CHECK (tipo IN ('INGRESO', 'GASTO', 'AJUSTE', 'ANULACION')),
    fecha      TEXT NOT NULL CHECK (date(fecha) IS fecha),
    -- Con signo: es la variación que aplica al stock del lote.
    cantidad   INTEGER NOT NULL CHECK (cantidad <> 0),
    anula_a_id INTEGER REFERENCES movimientos (id),
    notas      TEXT NOT NULL DEFAULT '',
    creado_en  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (tipo <> 'INGRESO' OR cantidad > 0),
    CHECK (tipo <> 'GASTO' OR cantidad < 0),
    CHECK ((tipo = 'ANULACION') = (anula_a_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS idx_productos_nombres
    ON productos (nombre_comercial, nombre_tecnico);
CREATE INDEX IF NOT EXISTS idx_lotes_vencimiento ON lotes (fecha_vencimiento);
CREATE INDEX IF NOT EXISTS idx_movimientos_fecha ON movimientos (fecha DESC);
CREATE INDEX IF NOT EXISTS idx_movimientos_lote ON movimientos (lote_id);

-- Un movimiento solo puede anularse una vez.
CREATE UNIQUE INDEX IF NOT EXISTS idx_movimientos_anula_a
    ON movimientos (anula_a_id) WHERE anula_a_id IS NOT NULL;

-- El historial es inmutable: las correcciones se hacen por anulación.
CREATE TRIGGER IF NOT EXISTS movimientos_sin_borrado
BEFORE DELETE ON movimientos
BEGIN
    SELECT RAISE(ABORT, 'Los movimientos no se borran: se anulan.');
END;

CREATE TRIGGER IF NOT EXISTS movimientos_sin_cambios
BEFORE UPDATE ON movimientos
BEGIN
    SELECT RAISE(ABORT, 'Los movimientos no se modifican: se anulan.');
END;
