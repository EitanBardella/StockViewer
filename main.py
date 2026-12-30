"""Punto de entrada de MuestraStock."""

import os
import sqlite3
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from src.db.database import get_default_db_path, init_db
from src.db.repository import StockRepository
from src.services.respaldo import respaldo_automatico
from src.ui.lector_etiquetas import hay_lecturas_en_curso
from src.ui.main_window import MainWindow
from src.ui.styles import aplicar_estilos


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("MuestraStock")
    aplicar_estilos(app)

    ruta = get_default_db_path()
    try:
        init_db(ruta)
        repo = StockRepository(ruta)
    except (OSError, sqlite3.Error) as error:
        QMessageBox.critical(
            None, "MuestraStock", f"No se pudo abrir la base de datos:\n{ruta}\n\n{error}"
        )
        return 1

    error_respaldo = respaldo_automatico(repo)
    ventana = MainWindow(repo)
    ventana.show()
    if error_respaldo:
        QMessageBox.warning(ventana, "Copia de seguridad", error_respaldo)
    codigo = app.exec()
    if hay_lecturas_en_curso():
        # La consulta a Ollama no se puede interrumpir. Todo lo demás ya se guardó.
        os._exit(codigo)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
