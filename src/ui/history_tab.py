"""Pestaña "Historial de movimientos": filtros y anulación."""

import sqlite3
from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from src.db.repository import TIPOS_MOVIMIENTO, StockRepository
from src.ui.styles import ALTO_FILA, COLORES_TIPO, ETIQUETAS_TIPO
from src.ui.widgets import (
    Celda,
    a_date,
    con_equivalencia,
    confirmar,
    fecha_visible,
    selector_fecha,
)

COLUMNAS = ("Fecha", "Producto", "Lote", "Tipo", "Cantidad", "Notas", "Acción")
COL_FECHA, COL_PRODUCTO, COL_LOTE, COL_TIPO, COL_CANTIDAD, COL_NOTAS, COL_ACCION = range(7)


def _cantidad_visible(movimiento: dict) -> str:
    signo = "+" if movimiento["cantidad"] > 0 else "−"
    return signo + con_equivalencia(abs(movimiento["cantidad"]), movimiento["tipo_unidad"])


def _descripcion(movimiento: dict) -> str:
    tipo = ETIQUETAS_TIPO[movimiento["tipo"]]
    return f"{tipo} del {fecha_visible(movimiento['fecha'])}"


class HistoryTab(QWidget):
    data_changed = Signal()

    def __init__(self, repo: StockRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo

        self.usar_desde = QCheckBox("Desde:")
        self.desde = selector_fecha(QDate.currentDate().addMonths(-1))
        self.usar_hasta = QCheckBox("Hasta:")
        self.hasta = selector_fecha(QDate.currentDate())
        self.producto = QComboBox()
        self.producto.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.producto.setMinimumContentsLength(20)
        self.tipo = QComboBox()
        self.tipo.addItem("Todos", None)
        for codigo in TIPOS_MOVIMIENTO:
            self.tipo.addItem(ETIQUETAS_TIPO[codigo], codigo)

        barra = QHBoxLayout()
        for casilla, selector in ((self.usar_desde, self.desde), (self.usar_hasta, self.hasta)):
            self._enlazar_fecha(casilla, selector)
            barra.addWidget(casilla)
            barra.addWidget(selector)
        barra.addWidget(QLabel("Producto:"))
        barra.addWidget(self.producto, 1)
        barra.addWidget(QLabel("Tipo:"))
        barra.addWidget(self.tipo)

        self.tabla = self._crear_tabla()
        self.sin_resultados = QLabel()
        self.sin_resultados.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.resumen = QLabel()

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(barra)
        disposicion.addWidget(self.sin_resultados)
        disposicion.addWidget(self.tabla, 1)
        disposicion.addWidget(self.resumen, alignment=Qt.AlignmentFlag.AlignRight)

        self.producto.currentIndexChanged.connect(self._llenar_tabla)
        self.tipo.currentIndexChanged.connect(self._llenar_tabla)
        self.actualizar()

    def _enlazar_fecha(self, casilla: QCheckBox, selector: QDateEdit) -> None:
        selector.setEnabled(False)
        casilla.toggled.connect(selector.setEnabled)
        casilla.toggled.connect(self._llenar_tabla)
        selector.dateChanged.connect(self._llenar_tabla)

    def _crear_tabla(self) -> QTableWidget:
        tabla = QTableWidget(0, len(COLUMNAS))
        tabla.setHorizontalHeaderLabels(COLUMNAS)
        tabla.verticalHeader().setVisible(False)
        tabla.verticalHeader().setDefaultSectionSize(ALTO_FILA)
        tabla.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tabla.setAlternatingRowColors(True)
        encabezado = tabla.horizontalHeader()
        encabezado.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for columna in (COL_PRODUCTO, COL_NOTAS):
            encabezado.setSectionResizeMode(columna, QHeaderView.ResizeMode.Stretch)
        return tabla

    def actualizar(self) -> None:
        """Vuelve a leer productos y movimientos, conservando los filtros."""
        if not self.usar_hasta.isChecked():
            self.hasta.setDate(QDate.currentDate())
        elegido = self.producto.currentData()
        self.producto.blockSignals(True)
        self.producto.clear()
        self.producto.addItem("Todos", None)
        for p in self.repo.listar_productos():
            self.producto.addItem(f"{p['nombre_comercial']} — {p['nombre_tecnico']}", p["id"])
        indice = self.producto.findData(elegido)
        self.producto.setCurrentIndex(max(indice, 0))
        self.producto.blockSignals(False)
        self._llenar_tabla()

    def _llenar_tabla(self) -> None:
        desde = a_date(self.desde) if self.usar_desde.isChecked() else None
        hasta = a_date(self.hasta) if self.usar_hasta.isChecked() else None
        todos = self.repo.listar_movimientos()
        visibles = self.repo.listar_movimientos(
            desde, hasta, self.producto.currentData(), self.tipo.currentData()
        )
        por_id = {m["id"]: m for m in todos}

        self.tabla.setRowCount(0)
        self.tabla.setRowCount(len(visibles))
        for fila, movimiento in enumerate(visibles):
            self._llenar_fila(fila, movimiento, por_id)

        if desde and hasta and desde > hasta:
            mensaje = "La fecha «Desde» es posterior a «Hasta»."
        elif todos:
            mensaje = "No hay movimientos que coincidan con los filtros."
        else:
            mensaje = "Todavía no hay movimientos."
        self.sin_resultados.setText(mensaje)
        self.sin_resultados.setVisible(not visibles)
        self.resumen.setText(f"Movimientos a la vista: {len(visibles)} de {len(todos)}")

    def _llenar_fila(self, fila: int, movimiento: dict, por_id: dict[int, dict]) -> None:
        notas = movimiento["notas"]
        if movimiento["anula_a_id"] is not None:
            compensa = f"Compensa: {_descripcion(por_id[movimiento['anula_a_id']])}."
            notas = f"{compensa} {notas}".strip()
        producto = f"{movimiento['nombre_comercial']} / {movimiento['nombre_tecnico']}"
        celdas = {
            COL_FECHA: Celda(fecha_visible(movimiento["fecha"])),
            COL_PRODUCTO: Celda(producto),
            COL_LOTE: Celda(f"Vto {fecha_visible(movimiento['fecha_vencimiento'])}"),
            COL_TIPO: Celda(ETIQUETAS_TIPO[movimiento["tipo"]]),
            COL_CANTIDAD: Celda(_cantidad_visible(movimiento)),
            COL_NOTAS: Celda(notas),
            COL_ACCION: Celda(""),
        }
        fondo, texto = COLORES_TIPO[movimiento["tipo"]]
        celdas[COL_TIPO].setBackground(QColor(fondo))
        celdas[COL_TIPO].setForeground(QColor(texto))
        celdas[COL_TIPO].setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        celdas[COL_CANTIDAD].setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        celdas[COL_PRODUCTO].setToolTip(producto)
        celdas[COL_NOTAS].setToolTip(notas)
        for columna, celda in celdas.items():
            self.tabla.setItem(fila, columna, celda)

        boton = QPushButton("Anulado" if movimiento["anulado"] else "Anular")
        boton.setObjectName("accionFila")
        boton.setEnabled(not movimiento["anulado"] and movimiento["tipo"] != "ANULACION")
        boton.clicked.connect(lambda _=False, m=movimiento: self.anular(m))
        self.tabla.setCellWidget(fila, COL_ACCION, boton)

    def anular(self, movimiento: dict) -> None:
        if not confirmar(
            self,
            "Anular movimiento",
            f"Va a anular: {_descripcion(movimiento)}\n"
            f"{movimiento['nombre_comercial']}: {_cantidad_visible(movimiento)}\n\n"
            "Se creará un movimiento compensatorio con fecha de hoy. "
            "El historial no se borra.",
            "Anular movimiento",
        ):
            return
        try:
            self.repo.anular_movimiento(movimiento["id"], date.today())
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "No se pudo anular", str(error))
            self.actualizar()
            return
        self.actualizar()
        self.data_changed.emit()
