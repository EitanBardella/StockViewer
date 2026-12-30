"""Preferencias del usuario, en `config.json` junto a la base de datos."""

import json
from pathlib import Path

NOMBRE_ARCHIVO = "config.json"


def cargar_config(carpeta: Path) -> dict:
    """Devuelve `{}` si el archivo no existe o está dañado: nunca impide arrancar."""
    try:
        datos = json.loads((Path(carpeta) / NOMBRE_ARCHIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def guardar_config(carpeta: Path, cambios: dict) -> None:
    """Actualiza las claves indicadas y conserva las demás."""
    destino = Path(carpeta) / NOMBRE_ARCHIVO
    datos = cargar_config(carpeta) | cambios
    temporal = destino.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(destino)
