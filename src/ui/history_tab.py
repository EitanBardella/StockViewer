"""Pestaña "Historial de movimientos" (provisoria hasta la Fase 3)."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class HistoryTab(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        aviso = QLabel("Historial de movimientos — se implementa en Fase 3")
        aviso.setAlignment(Qt.AlignmentFlag.AlignCenter)
        QVBoxLayout(self).addWidget(aviso)
