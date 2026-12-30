"""Lectura de etiquetas con un modelo de visión local (Ollama). Es opcional.

La foto solo se envía a `localhost`.
"""

import base64
import json
import math
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImageReader

URL_OLLAMA = "http://localhost:11434/api/chat"
MODELO_POR_DEFECTO = "qwen2.5vl:7b"
# La primera lectura carga el modelo en memoria y puede tardar varios minutos.
TIMEOUT_SEGUNDOS = 300
LADO_MAXIMO = 1600
CAMPOS = (
    "nombre_comercial",
    "nombre_tecnico",
    "fecha_elaboracion",
    "fecha_vencimiento",
    "cantidad",
    "unidad",
)
_TEXTO_O_NULO = {"type": ["string", "null"]}
ESQUEMA = {
    "type": "object",
    "properties": {
        "nombre_comercial": _TEXTO_O_NULO,
        "nombre_tecnico": _TEXTO_O_NULO,
        "fecha_elaboracion": _TEXTO_O_NULO,
        "fecha_vencimiento": _TEXTO_O_NULO,
        "cantidad": {"type": ["number", "null"]},
        "unidad": {"type": ["string", "null"], "enum": ["L", "cm3", "kg", "g", None]},
    },
    "required": list(CAMPOS),
}
INSTRUCCION = """Leé la etiqueta de la foto y respondé solo con un JSON con estas claves:
- nombre_comercial: marca o nombre del producto.
- nombre_tecnico: principio activo o composición.
- fecha_elaboracion: fecha de elaboración o fabricación, como "AAAA-MM-DD".
- fecha_vencimiento: fecha de vencimiento o expiración, como "AAAA-MM-DD".
- cantidad: contenido neto, como número.
- unidad: "L", "cm3", "kg" o "g" (ml es cm3).
Las fechas de la etiqueta están en orden día/mes/año.
Si un dato no está en la etiqueta, no se lee bien o una fecha no trae el día, usá null.
No inventes ni completes datos."""


class OllamaError(Exception):
    """Fallo de la lectura, con un mensaje para mostrar al usuario."""


def _imagen_en_base64(ruta: Path) -> str:
    """Endereza y achica la foto, y la convierte a JPEG (sirve también para webp)."""
    lector = QImageReader(str(ruta))
    lector.setAutoTransform(True)
    medida = lector.size()
    if medida.isValid() and max(medida.width(), medida.height()) > LADO_MAXIMO:
        lector.setScaledSize(
            medida.scaled(QSize(LADO_MAXIMO, LADO_MAXIMO), Qt.AspectRatioMode.KeepAspectRatio)
        )
    imagen = lector.read()
    if imagen.isNull():
        raise OllamaError(f"No se pudo abrir la imagen: {ruta.name}")
    datos = QByteArray()
    memoria = QBuffer(datos)
    memoria.open(QIODevice.OpenModeFlag.WriteOnly)
    imagen.save(memoria, "JPEG", 90)
    return base64.b64encode(bytes(datos)).decode("ascii")


def _pedir(cuerpo: dict, modelo: str, timeout: float) -> str:
    pedido = urllib.request.Request(
        URL_OLLAMA,
        data=json.dumps(cuerpo).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    # Sin proxy: la foto no debe salir de la computadora.
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    demora = (
        "Ollama tardó demasiado en responder. Intente de nuevo (la primera vez es más"
        " lenta) o cargue los datos a mano."
    )
    try:
        with abridor.open(pedido, timeout=timeout) as respuesta:
            return respuesta.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        detalle = error.read().decode("utf-8", errors="replace")
        if error.code == 404 and "not found" in detalle:
            raise OllamaError(
                f"El modelo «{modelo}» no está descargado. En PowerShell ejecute:"
                f"\nollama pull {modelo}"
            ) from error
        raise OllamaError(f"Ollama respondió con un error ({error.code}): {detalle}") from error
    except TimeoutError as error:
        raise OllamaError(demora) from error
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise OllamaError(demora) from error
        raise OllamaError(
            "No se pudo conectar con Ollama. Verifique que esté instalado y abierto, o cargue"
            " los datos a mano."
        ) from error
    except OSError as error:
        raise OllamaError(f"Se cortó la comunicación con Ollama: {error}") from error


def _texto(valor: object) -> str | None:
    if not isinstance(valor, str) or valor.strip().lower() in ("", "null", "none", "n/a"):
        return None
    return " ".join(valor.split())


def _fecha(valor: object) -> str | None:
    texto = _texto(valor)
    try:
        fecha = date.fromisoformat(texto) if texto else None
    except ValueError:
        return None
    return fecha.isoformat() if fecha and 2000 <= fecha.year <= 2100 else None


def _cantidad(valor: object) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return valor if math.isfinite(valor) and valor > 0 else None


def normalizar_datos(datos: dict) -> dict:
    """Devuelve siempre las seis claves; lo que no sea válido queda en `None`."""
    unidad = datos.get("unidad")
    return {
        "nombre_comercial": _texto(datos.get("nombre_comercial")),
        "nombre_tecnico": _texto(datos.get("nombre_tecnico")),
        "fecha_elaboracion": _fecha(datos.get("fecha_elaboracion")),
        "fecha_vencimiento": _fecha(datos.get("fecha_vencimiento")),
        "cantidad": _cantidad(datos.get("cantidad")),
        "unidad": unidad if unidad in ("L", "cm3", "kg", "g") else None,
    }


def extract_label_from_image(
    image_path: Path, model: str = MODELO_POR_DEFECTO, timeout: float = TIMEOUT_SEGUNDOS
) -> dict:
    """Lee una foto de etiqueta. Lanza `OllamaError` con un mensaje en español."""
    cuerpo = {
        "model": model,
        "stream": False,
        "format": ESQUEMA,
        "options": {"temperature": 0},
        "messages": [
            {
                "role": "user",
                "content": INSTRUCCION,
                "images": [_imagen_en_base64(Path(image_path))],
            }
        ],
    }
    respuesta = _pedir(cuerpo, model, timeout)
    try:
        datos = json.loads(json.loads(respuesta)["message"]["content"])
    except (ValueError, KeyError, TypeError) as error:
        raise OllamaError("El modelo no devolvió datos legibles. Pruebe otra foto.") from error
    if not isinstance(datos, dict):
        raise OllamaError("El modelo no devolvió datos legibles. Pruebe otra foto.")
    return normalizar_datos(datos)
