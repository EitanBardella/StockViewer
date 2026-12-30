"""Ejecuta la lectura de una etiqueta fuera del hilo de la interfaz."""

from pathlib import Path

from PySide6.QtCore import QThread, Signal

from src.services.ollama_extractor import OllamaError, extract_label_from_image

# Referencias a las lecturas en curso: un QThread no puede destruirse mientras corre,
# aunque se cierre el diálogo que lo pidió.
_en_curso: set["LectorEtiqueta"] = set()


class LectorEtiqueta(QThread):
    leido = Signal(dict)
    fallo = Signal(str)

    def __init__(self, ruta: Path, modelo: str) -> None:
        super().__init__()
        self.ruta = ruta
        self.modelo = modelo
        _en_curso.add(self)
        self.finished.connect(lambda: _en_curso.discard(self))

    def run(self) -> None:
        try:
            self.leido.emit(extract_label_from_image(self.ruta, self.modelo))
        except OllamaError as error:
            self.fallo.emit(str(error))
        except Exception as error:  # la lectura es opcional: nunca debe cerrar el programa
            self.fallo.emit(f"No se pudo leer la etiqueta: {error}")


def hay_lecturas_en_curso() -> bool:
    return any(lector.isRunning() for lector in _en_curso)
