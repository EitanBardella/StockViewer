"""Ventana principal."""

from datetime import date

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QMainWindow, QTabWidget, QWidget

from src.db.repository import StockRepository
from src.ui.history_tab import HistoryTab
from src.ui.stock_tab import StockTab


class MainWindow(QMainWindow):
    def __init__(self, repo: StockRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("MuestraStock — Control de Stock de Muestras")
        self.resize(1150, 700)

        self.stock_tab = StockTab(repo)
        self.history_tab = HistoryTab(repo)
        pestanas = QTabWidget()
        pestanas.addTab(self.stock_tab, "Stock actual")
        pestanas.addTab(self.history_tab, "Historial de movimientos")
        self.setCentralWidget(pestanas)

        self.stock_tab.data_changed.connect(self.history_tab.actualizar)
        self.history_tab.data_changed.connect(self.stock_tab.actualizar)
        # Día con el que se calcularon los estados de vencimiento en pantalla.
        self._dia = date.today()
        pestanas.currentChanged.connect(self.refrescar_si_cambio_el_dia)

    def refrescar_si_cambio_el_dia(self) -> None:
        if date.today() != self._dia:
            self._dia = date.today()
            self.stock_tab.actualizar()
            self.history_tab.actualizar()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.refrescar_si_cambio_el_dia()
