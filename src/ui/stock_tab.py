"""Pestaña "Stock actual": lotes con semáforo de vencimientos."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from src.core.units import format_stock
from src.db.repository import FILTROS_LOTES, StockRepository, normalizar
from src.ui.dialogs.bulk_dialog import BulkDialog
from src.ui.dialogs.movement_dialog import MovementDialog
from src.ui.dialogs.product_dialog import ProductDialog
from src.ui.styles import ALTO_FILA, COLORES_ESTADO, ETIQUETAS_ESTADO
from src.ui.widgets import DERECHA, IZQUIERDA, Celda, fecha_visible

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


class _SinResaltado(QStyledItemDelegate):
    """Mantiene el color del semáforo aunque la fila esté seleccionada."""

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        option.state &= ~QStyle.StateFlag.State_Selected


class StockTab(QWidget):
    data_changed = Signal()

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
        self.boton_gasto = QPushButton("+ Registrar gasto")
        self.boton_gasto.setObjectName("primario")
        self.boton_gasto.setShortcut("F2")
        self.boton_gasto.setToolTip("Atajo: F2")
        self.boton_varios = QPushButton("Cargar varios gastos")

        barra = QHBoxLayout()
        barra.addWidget(self.buscador, 1)
        barra.addWidget(QLabel("Estado:"))
        barra.addWidget(self.filtro)

        acciones = QHBoxLayout()
        acciones.addWidget(self.boton_gasto)
        acciones.addWidget(self.boton_varios)
        acciones.addStretch()
        acciones.addWidget(self.boton_nuevo)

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
        disposicion.addLayout(acciones)
        disposicion.addLayout(barra)
        disposicion.addWidget(self.sin_resultados)
        disposicion.addWidget(self.tabla, 1)
        disposicion.addLayout(resumen)

        self.buscador.textChanged.connect(self.actualizar)
        self.filtro.currentIndexChanged.connect(self.actualizar)
        self.boton_nuevo.clicked.connect(self.abrir_alta)
        self.boton_gasto.clicked.connect(self.gasto_rapido)
        self.boton_varios.clicked.connect(self.cargar_varios)
        self.tabla.cellDoubleClicked.connect(self._doble_clic)
        self.actualizar()

    def _crear_tabla(self) -> QTableWidget:
        tabla = QTableWidget(0, len(COLUMNAS))
        tabla.setHorizontalHeaderLabels(COLUMNAS)
        tabla.verticalHeader().setVisible(False)
        tabla.verticalHeader().setDefaultSectionSize(ALTO_FILA)
        tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tabla.setItemDelegateForColumn(COL_ESTADO, _SinResaltado(tabla))
        paleta = tabla.palette()
        paleta.setColor(QPalette.ColorRole.Highlight, QColor("#bcd2fb"))
        paleta.setColor(QPalette.ColorRole.HighlightedText, QColor("#000000"))
        tabla.setPalette(paleta)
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

        seleccionado = self.lote_seleccionado()
        self.tabla.setSortingEnabled(False)  # que no se reordene mientras se llena
        self.tabla.setRowCount(0)
        self.tabla.setRowCount(len(visibles))
        for fila, lote in enumerate(visibles):
            self._llenar_fila(fila, lote)
        self.tabla.setSortingEnabled(True)
        self._seleccionar(seleccionado)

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
            COL_COMERCIAL: Celda(lote["nombre_comercial"], normalizar(lote["nombre_comercial"])),
            COL_TECNICO: Celda(lote["nombre_tecnico"], normalizar(lote["nombre_tecnico"])),
            COL_ELABORACION: Celda(
                fecha_visible(lote["fecha_elaboracion"]), lote["fecha_elaboracion"]
            ),
            COL_VENCIMIENTO: Celda(
                fecha_visible(lote["fecha_vencimiento"]), lote["fecha_vencimiento"]
            ),
            COL_ESTADO: Celda(ETIQUETAS_ESTADO[estado], ORDEN_ESTADO[estado]),
            # Volumen y masa no se comparan entre sí: se agrupan por tipo.
            COL_STOCK: Celda(
                format_stock(lote["stock_actual"], lote["tipo_unidad"]),
                (lote["tipo_unidad"], lote["stock_actual"]),
            ),
            COL_ACCION: Celda("", lote["id"]),
        }
        fondo, texto = COLORES_ESTADO[estado]
        celdas[COL_ESTADO].setBackground(QColor(fondo))
        celdas[COL_ESTADO].setForeground(QColor(texto))
        celdas[COL_STOCK].setTextAlignment(DERECHA)
        for columna in (COL_COMERCIAL, COL_TECNICO):
            celdas[columna].setTextAlignment(IZQUIERDA)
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
            self.data_changed.emit()

    # -- Selección -----------------------------------------------------------

    def lote_seleccionado(self) -> int | None:
        filas = self.tabla.selectionModel().selectedRows()
        return self.tabla.item(filas[0].row(), COL_ACCION).clave if filas else None

    def _seleccionar(self, lote_id: int | None) -> None:
        self.tabla.clearSelection()
        for fila in range(self.tabla.rowCount()):
            if self.tabla.item(fila, COL_ACCION).clave == lote_id:
                self.tabla.selectRow(fila)

    def _buscar_lote(self, lote_id: int | None) -> dict | None:
        return next((x for x in self.repo.listar_lotes() if x["id"] == lote_id), None)

    # -- Gastos --------------------------------------------------------------

    def _doble_clic(self, fila: int, _columna: int) -> None:
        lote = self._buscar_lote(self.tabla.item(fila, COL_ACCION).clave)
        if lote and lote["stock_actual"] > 0:
            self.registrar_gasto(lote["id"])

    def gasto_rapido(self) -> None:
        """Botón superior y F2: usa la fila elegida o deja buscar el lote."""
        lote = self._buscar_lote(self.lote_seleccionado())
        if lote and lote["stock_actual"] == 0:
            lote = None
        self._abrir(MovementDialog(self.repo, lote, self, elegir_lote=True))

    def registrar_gasto(self, lote_id: int) -> None:
        self._abrir(MovementDialog(self.repo, self._buscar_lote(lote_id), self))

    def cargar_varios(self) -> None:
        self._abrir(BulkDialog(self.repo, self))

    def _abrir(self, dialogo: QDialog) -> None:
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.actualizar()
            self.data_changed.emit()
