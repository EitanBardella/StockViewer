"""Opción "Actualizar Stock_Actual.xlsx al cerrar"."""

from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QWidget,
)

from src.core.config import cargar_config, guardar_config
from src.db.repository import StockRepository
from src.services.excel_export import export_to_excel

CLAVE_ACTIVO = "excel_vivo_activo"
CLAVE_RUTA = "excel_vivo_ruta"


class ExcelVivo(QWidget):
    """Casilla y botón de la barra inferior; recuerda la elección en `config.json`."""

    def __init__(self, repo: StockRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.carpeta_config = repo.db_path.parent

        self.casilla = QCheckBox("Actualizar Stock_Actual.xlsx al cerrar")
        self.boton_destino = QPushButton("Cambiar destino…")
        self.boton_destino.setObjectName("accionBarra")
        fila = QHBoxLayout(self)
        fila.setContentsMargins(8, 0, 0, 0)
        fila.addWidget(self.casilla)
        fila.addWidget(self.boton_destino)

        config = cargar_config(self.carpeta_config)
        self.ruta = str(config.get(CLAVE_RUTA) or "")
        self.casilla.setChecked(bool(config.get(CLAVE_ACTIVO)) and bool(self.ruta))
        self._mostrar_ruta()
        self.casilla.toggled.connect(self._cambiar_activo)
        self.boton_destino.clicked.connect(self.elegir_destino)

    def _mostrar_ruta(self) -> None:
        texto = self.ruta or "Sin destino elegido"
        self.casilla.setToolTip(texto)
        self.boton_destino.setToolTip(texto)
        self.boton_destino.setVisible(bool(self.ruta))

    def _guardar(self) -> None:
        try:
            guardar_config(
                self.carpeta_config,
                {CLAVE_ACTIVO: self.casilla.isChecked(), CLAVE_RUTA: self.ruta},
            )
        except OSError as error:
            QMessageBox.warning(
                self, "Configuración", f"No se pudo guardar la preferencia:\n{error}"
            )

    def _cambiar_activo(self, activo: bool) -> None:
        if activo and not self.ruta and not self.elegir_destino():
            self.casilla.setChecked(False)
            return
        self._guardar()

    def elegir_destino(self) -> bool:
        propuesta = self.ruta or str(
            Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
            / "Stock_Actual.xlsx"
        )
        elegida, _ = QFileDialog.getSaveFileName(
            self, "Archivo a actualizar al cerrar", propuesta, "Libro de Excel (*.xlsx)"
        )
        if not elegida:
            return False
        ruta = Path(elegida)
        if ruta.suffix.lower() != ".xlsx":
            ruta = ruta.with_name(ruta.name + ".xlsx")
        self.ruta = str(ruta)
        self._mostrar_ruta()
        self._guardar()
        return True

    def actualizar_archivo(self) -> str | None:
        """Se llama al cerrar. Devuelve un aviso si no se pudo; nunca lanza el error."""
        if not self.casilla.isChecked():
            return None
        destino = Path(self.ruta)
        try:
            # Una base vacía (recién creada o perdida) no pisa un Excel con datos.
            if destino.exists() and not self.repo.listar_movimientos():
                return None
            if not destino.parent.is_dir():
                return f"No se encontró la carpeta:\n{destino.parent}\n\nNo se actualizó el Excel."
            export_to_excel(self.repo, destino)
        except PermissionError:
            return (
                "No se pudo actualizar el Excel. Si está abierto, ciérrelo; se actualizará"
                f" la próxima vez que cierre el programa.\n\n{destino}"
            )
        except Exception as error:  # el cierre del programa no puede fallar por esto
            return f"No se pudo actualizar el Excel:\n{error}"
        return None
