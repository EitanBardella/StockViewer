"""Copia de seguridad diaria de la base de datos."""

import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path


def create_backup(
    db_path: Path,
    backup_dir: Path | None = None,
    keep_days: int = 30,
    today: date | None = None,
) -> Path:
    """Crea o actualiza la copia del día: `<base>_AAAA-MM-DD.db`.

    Conserva las copias de los últimos `keep_days` días en que hubo copia, de modo que
    un período largo sin usar el programa no borra el historial. Usa la API de backup de
    SQLite, segura con WAL. Por defecto guarda en `backups/`, junto a la base.
    """
    db_path = Path(db_path)
    if keep_days < 1:
        raise ValueError("keep_days debe ser al menos 1.")
    if not db_path.is_file():
        raise FileNotFoundError(f"No existe la base de datos: {db_path}")
    carpeta = Path(backup_dir) if backup_dir is not None else db_path.parent / "backups"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"{db_path.stem}_{(today or date.today()).isoformat()}.db"

    # Se escribe en un temporal: la copia anterior del día solo se reemplaza si la
    # nueva quedó completa y sana.
    temporal = destino.with_suffix(".tmp")
    try:
        with (
            closing(sqlite3.connect(db_path)) as origen,
            closing(sqlite3.connect(temporal)) as copia,
        ):
            origen.backup(copia)
            # La copia queda en un solo archivo, sin -wal ni -shm.
            copia.execute("PRAGMA journal_mode = DELETE")
            if copia.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("La copia de seguridad salió dañada.")
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)

    _rotar(carpeta, db_path.stem, keep_days)
    return destino


def _rotar(carpeta: Path, nombre_base: str, keep_days: int) -> None:
    """Borra las copias diarias más viejas; no toca otros archivos."""
    patron = re.compile(rf"{re.escape(nombre_base)}_\d{{4}}-\d{{2}}-\d{{2}}\.db")
    copias = sorted(
        (p for p in carpeta.iterdir() if patron.fullmatch(p.name)),
        key=lambda p: p.name,
        reverse=True,
    )
    for vieja in copias[keep_days:]:
        vieja.unlink()
