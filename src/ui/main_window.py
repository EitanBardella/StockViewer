"""Ventana principal."""

import sqlite3
from datetime import date
from pathlib import Path

from PySide6.QtCore import QEvent, QStandardPaths
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QWidget,
)

from src.db.repository import StockRepository
from src.services.excel_export import export_to_excel
from src.services.respaldo import respaldo_automatico
from src.ui.excel_vivo import ExcelVivo
from src.ui.history_tab import HistoryTab
from src.ui.stock_tab import StockTab


class MainWindow(QMainWindow):
    def __init__(self, repo: StockRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self._hubo_cambios = False
        self.setWindowTitle("MuestraStock — Control de Stock de Muestras")
        self.resize(1150, 700)

        self.stock_tab = StockTab(repo)
        self.history_tab = HistoryTab(repo)
        pestanas = QTabWidget()
        pestanas.addTab(self.stock_tab, "Stock actual")
        pestanas.addTab(self.history_tab, "Historial de movimientos")
        self.boton_exportar = QPushButton("Exportar a Excel")
        self.boton_exportar.setObjectName("accionBarra")
        self.boton_exportar.clicked.connect(self.exportar)
        pestanas.setCornerWidget(self.boton_exportar)
        self.setCentralWidget(pestanas)

        self.excel_vivo = ExcelVivo(repo)
        self.statusBar().addWidget(self.excel_vivo)

        for pestana in (self.stock_tab, self.history_tab):
            pestana.data_changed.connect(self._registrar_cambio)

        self.stock_tab.data_changed.connect(self.history_tab.actualizar)
        self.history_tab.data_changed.connect(self.stock_tab.actualizar)
        # Día con el que se calcularon los estados de vencimiento en pantalla.
        self._dia = date.today()
        pestanas.currentChanged.connect(self.refrescar_si_cambio_el_dia)

    def _registrar_cambio(self) -> None:
        self._hubo_cambios = True

    def exportar(self) -> None:
        documentos = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        propuesta = Path(documentos) / f"MuestraStock_{date.today().isoformat()}.xlsx"
        elegida, _ = QFileDialog.getSaveFileName(
            self, "Exportar a Excel", str(propuesta), "Libro de Excel (*.xlsx)"
        )
        if not elegida:
            return
        try:
            destino = export_to_excel(self.repo, Path(elegida))
        except PermissionError:
            QMessageBox.warning(
                self,
                "No se pudo exportar",
                "No se puede escribir el archivo. Si está abierto en Excel, ciérrelo y vuelva "
                f"a intentar, o elija otro nombre o carpeta.\n\n{elegida}",
            )
        except (OSError, sqlite3.Error) as error:
            QMessageBox.warning(self, "No se pudo exportar", f"Ocurrió un error:\n{error}")
        else:
            QMessageBox.information(self, "Exportación lista", f"Se guardó en:\n{destino}")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._hubo_cambios:
            error = respaldo_automatico(self.repo)
            if error:
                QMessageBox.warning(self, "Copia de seguridad", error)
        aviso = self.excel_vivo.actualizar_archivo()
        if aviso:
            QMessageBox.warning(self, "Stock_Actual.xlsx", aviso)
        super().closeEvent(event)

    def refrescar_si_cambio_el_dia(self) -> None:
        if date.today() != self._dia:
            self._dia = date.today()
            self.stock_tab.actualizar()
            self.history_tab.actualizar()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.refrescar_si_cambio_el_dia()
