"""Pestaña "Stock actual": lotes con semáforo de vencimientos."""

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.core.units import format_stock
from src.db.repository import FILTROS_LOTES, StockRepository, normalizar
from src.ui.dialogs.product_dialog import ProductDialog
from src.ui.styles import ALTO_FILA, COLORES_ESTADO, ETIQUETAS_ESTADO

COLUMNAS = (
    "Nombre Comercial",
    "Nombre Técnico",
    "Elaboración",
    "Vencimiento",
    "Estado",
    "Stock Actual",
    "Acción",
)
COL_COMERCIAL, COL_TECNICO, COL_ELABORACION, COL_VENCIMIENTO = range(4)
COL_ESTADO, COL_STOCK, COL_ACCION = range(4, 7)
# Lo más urgente primero.
ORDEN_ESTADO = {"VENCIDO": 0, "POR_VENCER": 1, "ACTIVO": 2, "AGOTADO": 3}


class _Celda(QTableWidgetItem):
    """Celda que se ordena por una clave propia y no por el texto visible."""

    def __init__(self, texto: str, clave) -> None:
        super().__init__(texto)
        self.clave = clave
        self.setFlags(Qt.ItemFlag.ItemIsEnabled)

    def __lt__(self, otra: QTableWidgetItem) -> bool:
        return self.clave < otra.clave


def _fecha_visible(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


class StockTab(QWidget):
    def __init__(self, repo: StockRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo

        self.buscador = QLineEdit()
        self.buscador.setPlaceholderText("Buscar por nombre comercial o técnico")
        self.buscador.setClearButtonEnabled(True)
        self.filtro = QComboBox()
        for codigo in FILTROS_LOTES:
            self.filtro.addItem(ETIQUETAS_ESTADO.get(codigo, "Todos"), codigo)
        self.boton_nuevo = QPushButton("+ Nueva muestra / lote")
        self.boton_nuevo.setObjectName("primario")

        barra = QHBoxLayout()
        barra.addWidget(self.buscador, 1)
        barra.addWidget(QLabel("Estado:"))
        barra.addWidget(self.filtro)
        barra.addWidget(self.boton_nuevo)

        self.tabla = self._crear_tabla()
        self.sin_resultados = QLabel()
        self.sin_resultados.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.resumen_por_vencer = QLabel()
        self.resumen_vencidos = QLabel()
        self.resumen_visibles = QLabel()
        resumen = QHBoxLayout()
        for etiqueta, estado in (
            (self.resumen_por_vencer, "POR_VENCER"),
            (self.resumen_vencidos, "VENCIDO"),
        ):
            fondo, texto = COLORES_ESTADO[estado]
            etiqueta.setStyleSheet(
                f"background: {fondo}; color: {texto}; font-weight: bold;"
                " padding: 6px 12px; border-radius: 4px;"
            )
            resumen.addWidget(etiqueta)
        resumen.addStretch()
        resumen.addWidget(self.resumen_visibles)

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(barra)
        disposicion.addWidget(self.sin_resultados)
        disposicion.addWidget(self.tabla, 1)
        disposicion.addLayout(resumen)

        self.buscador.textChanged.connect(self.actualizar)
        self.filtro.currentIndexChanged.connect(self.actualizar)
        self.boton_nuevo.clicked.connect(self.abrir_alta)
        self.actualizar()

    def _crear_tabla(self) -> QTableWidget:
        tabla = QTableWidget(0, len(COLUMNAS))
        tabla.setHorizontalHeaderLabels(COLUMNAS)
        tabla.verticalHeader().setVisible(False)
        tabla.verticalHeader().setDefaultSectionSize(ALTO_FILA)
        # Sin selección: taparía el color del estado.
        tabla.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tabla.setAlternatingRowColors(True)

        encabezado = tabla.horizontalHeader()
        encabezado.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for columna in (COL_COMERCIAL, COL_TECNICO):
            encabezado.setSectionResizeMode(columna, QHeaderView.ResizeMode.Stretch)
        # Orden inicial: el vencimiento más próximo arriba.
        encabezado.setSortIndicator(COL_VENCIMIENTO, Qt.SortOrder.AscendingOrder)
        tabla.setSortingEnabled(True)
        return tabla

    def actualizar(self) -> None:
        todos = self.repo.listar_lotes()
        filtro = self.filtro.currentData()
        visibles = self.repo.listar_lotes(self.buscador.text(), filtro)

        self.tabla.setSortingEnabled(False)  # que no se reordene mientras se llena
        self.tabla.setRowCount(0)
        self.tabla.setRowCount(len(visibles))
        for fila, lote in enumerate(visibles):
            self._llenar_fila(fila, lote)
        self.tabla.setSortingEnabled(True)

        self.sin_resultados.setText(
            "No hay lotes que coincidan con la búsqueda o el filtro."
            if todos
            else "Todavía no hay muestras cargadas. Use «+ Nueva muestra / lote»."
        )
        self.sin_resultados.setVisible(not visibles)

        def contar(estado: str) -> int:
            return sum(1 for lote in todos if lote["estado"] == estado)

        self.resumen_por_vencer.setText(f"Por vencer: {contar('POR_VENCER')}")
        self.resumen_vencidos.setText(f"Vencidos: {contar('VENCIDO')}")
        self.resumen_visibles.setText(f"Lotes a la vista: {len(visibles)} de {len(todos)}")

    def _llenar_fila(self, fila: int, lote: dict) -> None:
        estado = lote["estado"]
        celdas = {
            COL_COMERCIAL: _Celda(lote["nombre_comercial"], normalizar(lote["nombre_comercial"])),
            COL_TECNICO: _Celda(lote["nombre_tecnico"], normalizar(lote["nombre_tecnico"])),
            COL_ELABORACION: _Celda(
                _fecha_visible(lote["fecha_elaboracion"]), lote["fecha_elaboracion"]
            ),
            COL_VENCIMIENTO: _Celda(
                _fecha_visible(lote["fecha_vencimiento"]), lote["fecha_vencimiento"]
            ),
            COL_ESTADO: _Celda(ETIQUETAS_ESTADO[estado], ORDEN_ESTADO[estado]),
            # Volumen y masa no se comparan entre sí: se agrupan por tipo.
            COL_STOCK: _Celda(
                format_stock(lote["stock_actual"], lote["tipo_unidad"]),
                (lote["tipo_unidad"], lote["stock_actual"]),
            ),
            COL_ACCION: _Celda("", lote["id"]),
        }
        fondo, texto = COLORES_ESTADO[estado]
        celdas[COL_ESTADO].setBackground(QColor(fondo))
        celdas[COL_ESTADO].setForeground(QColor(texto))
        celdas[COL_ESTADO].setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        celdas[COL_STOCK].setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        for columna in (COL_COMERCIAL, COL_TECNICO):
            celdas[columna].setToolTip(lote["notas"] or celdas[columna].text())
        for columna, celda in celdas.items():
            self.tabla.setItem(fila, columna, celda)

        boton = QPushButton("Registrar gasto")
        boton.setObjectName("accionFila")
        boton.setEnabled(lote["stock_actual"] > 0)
        boton.clicked.connect(lambda _=False, lote_id=lote["id"]: self.registrar_gasto(lote_id))
        self.tabla.setCellWidget(fila, COL_ACCION, boton)

    def abrir_alta(self) -> None:
        if ProductDialog(self.repo, self).exec() == QDialog.DialogCode.Accepted:
            # Se quitan los filtros para que el lote nuevo quede a la vista.
            self.buscador.clear()
            self.filtro.setCurrentIndex(0)
            self.actualizar()

    def registrar_gasto(self, lote_id: int) -> None:
        """Provisorio hasta la Fase 3."""
        QMessageBox.information(
            self,
            "Registrar gasto",
            "El registro de gastos todavía no está disponible. No se modificó el stock.",
        )
