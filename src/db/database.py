"""Conexión e inicialización de la base de datos SQLite."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def get_default_db_path() -> Path:
    """`%LOCALAPPDATA%\\MuestraStock\\stock_muestras.db`."""
    base = os.environ.get("LOCALAPPDATA")
    raiz = Path(base) if base else Path.home() / "AppData" / "Local"
    return raiz / "MuestraStock" / "stock_muestras.db"


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Abre una conexión en modo autocommit (las transacciones son explícitas).

    Quien la pide debe cerrarla.
    """
    ruta = Path(db_path) if db_path is not None else get_default_db_path()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(ruta, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(db_path: Path | str | None = None) -> None:
    """Crea las tablas que falten. Se puede ejecutar más de una vez."""
    esquema = SCHEMA_PATH.read_text(encoding="utf-8")
    with closing(get_connection(db_path)) as conn:
        conn.executescript(esquema)
