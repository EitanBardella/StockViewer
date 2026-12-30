"""Ventana principal."""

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
        self.history_tab = HistoryTab()
        pestanas = QTabWidget()
        pestanas.addTab(self.stock_tab, "Stock actual")
        pestanas.addTab(self.history_tab, "Historial de movimientos")
        self.setCentralWidget(pestanas)
