"""Copia de seguridad automática al abrir y cerrar la aplicación."""

import sqlite3

from src.core.backup import create_backup
from src.db.repository import StockRepository


def respaldo_automatico(repo: StockRepository) -> str | None:
    """Hace la copia del día. Devuelve un mensaje si falla; nunca lanza el error.

    Sin movimientos no se copia: así una base vacía (recién creada o perdida) no pisa
    una copia con datos ni desplaza las anteriores.
    """
    try:
        if repo.listar_movimientos():
            create_backup(repo.db_path)
    except (OSError, sqlite3.Error) as error:
        return f"No se pudo hacer la copia de seguridad: {error}"
    return None
