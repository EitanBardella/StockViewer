"""Piezas de interfaz compartidas entre pestañas y diálogos."""

import re
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDateEdit, QLabel, QMessageBox, QTableWidgetItem, QWidget

from src.core.units import SIMBOLOS, con_equivalencia, format_stock

__all__ = ["SIMBOLOS", "con_equivalencia"]
# "1.000" o "12.500": quien escribe puede haber querido separar miles.
_PARECE_MILES = re.compile(r"\s*[1-9]\d{0,2}\.\d{3}\s*")


def aviso_de_miles(texto: str) -> str | None:
    if _PARECE_MILES.fullmatch(texto):
        return "Atención: el punto es decimal, no separa miles."
    return None


def fecha_visible(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def descripcion_lote(lote: dict) -> str:
    """Texto para elegir un lote en una lista."""
    vencido = " [VENCIDO]" if lote["estado"] == "VENCIDO" else ""
    return (
        f"{lote['nombre_comercial']} — {lote['nombre_tecnico']} · "
        f"Vto {fecha_visible(lote['fecha_vencimiento'])} · "
        f"quedan {format_stock(lote['stock_actual'], lote['tipo_unidad'])} · "
        f"lote {lote['id']}{vencido}"
    )


def descripcion_corta_lote(lote: dict) -> str:
    """Para columnas angostas: lo que distingue un lote de otro."""
    vencido = " [VENCIDO]" if lote["estado"] == "VENCIDO" else ""
    return (
        f"{lote['nombre_comercial']} · Vto {fecha_visible(lote['fecha_vencimiento'])} · "
        f"lote {lote['id']}{vencido}"
    )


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


IZQUIERDA = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
CENTRO = Qt.AlignmentFlag.AlignCenter
DERECHA = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class Celda(QTableWidgetItem):
    """Celda de solo lectura, centrada, que puede ordenarse por una clave propia."""

    def __init__(self, texto: str, clave=None) -> None:
        super().__init__(texto)
        self.clave = texto if clave is None else clave
        self.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        self.setTextAlignment(CENTRO)

    def __lt__(self, otra: QTableWidgetItem) -> bool:
        return self.clave < otra.clave
