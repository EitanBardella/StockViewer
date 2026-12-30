"""Copias de seguridad de la base de datos, con rotación."""

import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path


def create_backup(db_path: Path, backup_dir: Path | None = None, keep_last: int = 15) -> Path:
    """Copia la base con la API de backup de SQLite (segura con WAL).

    Conserva las `keep_last` copias más recientes. Por defecto las guarda en
    `backups/`, junto a la base.
    """
    db_path = Path(db_path)
    if keep_last < 1:
        raise ValueError("keep_last debe ser al menos 1.")
    if not db_path.is_file():
        raise FileNotFoundError(f"No existe la base de datos: {db_path}")
    carpeta = Path(backup_dir) if backup_dir is not None else db_path.parent / "backups"
    carpeta.mkdir(parents=True, exist_ok=True)

    momento = datetime.now()
    while (destino := carpeta / f"{db_path.stem}_{momento:%Y%m%d_%H%M%S_%f}.db").exists():
        momento += timedelta(microseconds=1)

    # Se escribe en un temporal para no dejar una copia a medias con nombre válido.
    temporal = destino.with_suffix(".tmp")
    try:
        with (
            closing(sqlite3.connect(db_path)) as origen,
            closing(sqlite3.connect(temporal)) as copia,
        ):
            origen.backup(copia)
            # La copia queda en un solo archivo, sin -wal ni -shm.
            copia.execute("PRAGMA journal_mode = DELETE")
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)

    _rotar(carpeta, db_path.stem, keep_last)
    return destino


def _rotar(carpeta: Path, nombre_base: str, keep_last: int) -> None:
    """Borra las copias más viejas; no toca archivos que no haya creado este módulo."""
    patron = re.compile(rf"{re.escape(nombre_base)}_\d{{8}}_\d{{6}}_\d{{6}}\.db")
    copias = sorted(
        (p for p in carpeta.iterdir() if patron.fullmatch(p.name)),
        key=lambda p: p.name,
        reverse=True,
    )
    for vieja in copias[keep_last:]:
        vieja.unlink()
