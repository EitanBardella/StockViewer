"""Piezas de interfaz compartidas entre pestañas y diálogos."""

import re
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDateEdit, QLabel, QMessageBox, QTableWidgetItem, QWidget

from src.core.units import FACTORES, TipoUnidad, format_numero

SIMBOLOS = {"L": "L", "cm3": "cm³", "kg": "kg", "g": "g"}
# "1.000" o "12.500": quien escribe puede haber querido separar miles.
_PARECE_MILES = re.compile(r"\s*[1-9]\d{0,2}\.\d{3}\s*")


def aviso_de_miles(texto: str) -> str | None:
    if _PARECE_MILES.fullmatch(texto):
        return "Atención: el punto es decimal, no separa miles."
    return None


def con_equivalencia(valor_milli: int, tipo_unidad: str) -> str:
    """`1,5 L (1500 cm³)` o `250 cm³ (0,25 L)`: primero la unidad más legible."""
    grande, chica = FACTORES[TipoUnidad(tipo_unidad)]
    if abs(valor_milli) < FACTORES[TipoUnidad(tipo_unidad)][grande]:
        grande, chica = chica, grande
    principal, secundaria = (
        f"{format_numero(valor_milli, u, tipo_unidad)} {SIMBOLOS[u]}" for u in (grande, chica)
    )
    return f"{principal} ({secundaria})"


def fecha_visible(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def selector_fecha(fecha: QDate) -> QDateEdit:
    selector = QDateEdit(fecha)
    selector.setCalendarPopup(True)
    selector.setDisplayFormat("dd/MM/yyyy")
    return selector


def a_date(selector: QDateEdit) -> date:
    return selector.date().toPython()


def etiqueta_multilinea() -> QLabel:
    etiqueta = QLabel()
    etiqueta.setWordWrap(True)
    return etiqueta


def mostrar_mensaje(etiqueta: QLabel, mensaje: str, color: str) -> None:
    etiqueta.setText(mensaje)
    etiqueta.setStyleSheet(f"color: {color}; font-weight: bold;")


def confirmar(padre: QWidget, titulo: str, texto: str, texto_si: str) -> bool:
    """Pregunta antes de una acción. Por defecto queda elegido «Cancelar»."""
    caja = QMessageBox(QMessageBox.Icon.Warning, titulo, texto, parent=padre)
    si = caja.addButton(texto_si, QMessageBox.ButtonRole.AcceptRole)
    no = caja.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
    caja.setDefaultButton(no)
    caja.setEscapeButton(no)
    caja.exec()
    return caja.clickedButton() is si


class Celda(QTableWidgetItem):
    """Celda de solo lectura que se ordena por una clave propia y no por el texto."""

    def __init__(self, texto: str, clave=None) -> None:
        super().__init__(texto)
        self.clave = texto if clave is None else clave
        self.setFlags(Qt.ItemFlag.ItemIsEnabled)

    def __lt__(self, otra: QTableWidgetItem) -> bool:
        return self.clave < otra.clave
