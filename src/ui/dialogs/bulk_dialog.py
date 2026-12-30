"""Carga de varios gastos en una sola operación."""

import sqlite3

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from src.core.units import FACTORES, TipoUnidad, format_stock, to_milli_base
from src.db.repository import StockRepository
from src.ui.dialogs.movement_dialog import interpretar_gasto
from src.ui.styles import ALTO_FILA, TEXTO_AVISO, TEXTO_ERROR
from src.ui.widgets import (
    SIMBOLOS,
    a_date,
    confirmar,
    descripcion_corta_lote,
    descripcion_lote,
    etiqueta_multilinea,
    mostrar_mensaje,
)

COLUMNAS = ("Lote", "Fecha", "Cantidad", "Unidad", "Notas", "Saldo resultante", "")
FILAS_INICIALES = 3


class _ComboSinRueda(QComboBox):
    """La rueda del mouse desplaza la planilla sin cambiar la elección."""

    def wheelEvent(self, event) -> None:
        event.ignore()


class _FechaSinRueda(QDateEdit):
    def wheelEvent(self, event) -> None:
        event.ignore()


class _Fila:
    def __init__(self, lotes: list[dict]) -> None:
        self.lote = _ComboSinRueda()
        for lote in lotes:
            self.lote.addItem(descripcion_corta_lote(lote), lote)
            self.lote.setItemData(
                self.lote.count() - 1, descripcion_lote(lote), Qt.ItemDataRole.ToolTipRole
            )
        self.lote.setPlaceholderText("Elija un lote")
        self.lote.setCurrentIndex(-1)
        self.lote.setMinimumContentsLength(28)
        self.lote.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.fecha = _FechaSinRueda(QDate.currentDate())
        self.fecha.setCalendarPopup(True)
        self.fecha.setDisplayFormat("dd/MM/yyyy")
        self.fecha.setMaximumDate(QDate.currentDate())
        self.cantidad = QLineEdit()
        self.unidad = _ComboSinRueda()
        self.notas = QLineEdit()
        self.saldo = QLabel()
        self.saldo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.quitar = QPushButton("Quitar")
        self.quitar.setObjectName("accionFila")
        self.quitar.setAutoDefault(False)

    def widgets(self) -> tuple[QWidget, ...]:
        return (
            self.lote,
            self.fecha,
            self.cantidad,
            self.unidad,
            self.notas,
            self.saldo,
            self.quitar,
        )

    def vacia(self) -> bool:
        return (
            self.lote.currentData() is None
            and not self.cantidad.text().strip()
            and not self.notas.text().strip()
        )


class BulkDialog(QDialog):
    def __init__(self, repo: StockRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.lotes = [x for x in repo.listar_lotes() if x["stock_actual"] > 0]
        self.filas: list[_Fila] = []
        self.setWindowTitle("Cargar varios gastos")
        self.resize(1180, 480)

        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(COLUMNAS)
        self.tabla.verticalHeader().setDefaultSectionSize(ALTO_FILA)
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        encabezado = self.tabla.horizontalHeader()
        encabezado.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for columna, ancho in enumerate((140, 95, 80, 130, 160, 90), start=1):
            self.tabla.setColumnWidth(columna, ancho)

        agregar = QPushButton("+ Agregar fila")
        cancelar = QPushButton("Cancelar")
        self.boton_confirmar = QPushButton("Confirmar todos")
        self.boton_confirmar.setObjectName("primario")
        for boton in (agregar, cancelar, self.boton_confirmar):
            boton.setAutoDefault(False)
        agregar.clicked.connect(self.agregar_fila)
        cancelar.clicked.connect(self.reject)
        self.boton_confirmar.clicked.connect(self.guardar)

        self.mensaje = etiqueta_multilinea()
        self.mensaje.setMinimumHeight(self.fontMetrics().lineSpacing() * 2)

        botones = QHBoxLayout()
        botones.addWidget(agregar)
        botones.addStretch()
        botones.addWidget(cancelar)
        botones.addWidget(self.boton_confirmar)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.tabla, 1)
        disposicion.addWidget(self.mensaje)
        disposicion.addLayout(botones)

        for _ in range(FILAS_INICIALES):
            self.agregar_fila()

    def agregar_fila(self) -> None:
        fila = _Fila(self.lotes)
        self.filas.append(fila)
        indice = self.tabla.rowCount()
        self.tabla.insertRow(indice)
        for columna, widget in enumerate(fila.widgets()):
            self.tabla.setCellWidget(indice, columna, widget)
        fila.lote.currentIndexChanged.connect(lambda _, f=fila: self._cambiar_lote(f))
        fila.cantidad.textChanged.connect(self._validar)
        fila.notas.textChanged.connect(self._validar)
        fila.unidad.currentIndexChanged.connect(self._validar)
        fila.quitar.clicked.connect(lambda _=False, f=fila: self.quitar_fila(f))
        self._validar()

    def quitar_fila(self, fila: _Fila) -> None:
        indice = self.filas.index(fila)
        del self.filas[indice]
        self.tabla.removeRow(indice)
        self._validar()

    def _cambiar_lote(self, fila: _Fila) -> None:
        lote = fila.lote.currentData()
        fila.unidad.blockSignals(True)
        fila.unidad.clear()
        if lote:
            for unidad in FACTORES[TipoUnidad(lote["tipo_unidad"])]:
                fila.unidad.addItem(SIMBOLOS[unidad], unidad)
            fila.unidad.setCurrentIndex(fila.unidad.count() - 1)
        fila.unidad.blockSignals(False)
        fila.lote.setToolTip(descripcion_lote(lote) if lote else "")
        self._validar()

    def _validar(self) -> None:
        """Calcula el saldo de cada fila, acumulando las que usan el mismo lote."""
        saldos: dict[int, int] = {}
        errores: list[str] = []
        validas = 0
        for numero, fila in enumerate(self.filas, start=1):
            texto, color = "", TEXTO_AVISO
            lote = fila.lote.currentData()
            if not fila.vacia():
                if lote is None:
                    errores.append(f"Fila {numero}: elija un lote.")
                else:
                    stock = saldos.get(lote["id"], lote["stock_actual"])
                    unidad, tipo = fila.unidad.currentData(), lote["tipo_unidad"]
                    valido, mensaje, _ = interpretar_gasto(
                        fila.cantidad.text(), unidad, tipo, stock
                    )
                    if valido:
                        validas += 1
                        saldos[lote["id"]] = stock - to_milli_base(
                            fila.cantidad.text(), unidad, tipo
                        )
                        texto, color = format_stock(saldos[lote["id"]], tipo), "#14532d"
                    else:
                        texto, color = "Revisar", TEXTO_ERROR
                        errores.append(f"Fila {numero}: {mensaje}")
            fila.saldo.setText(texto)
            fila.saldo.setToolTip(texto)
            fila.saldo.setStyleSheet(f"color: {color}; font-weight: bold;")

        if errores:
            mostrar_mensaje(self.mensaje, errores[0], TEXTO_ERROR)
        else:
            mostrar_mensaje(self.mensaje, f"Gastos listos para confirmar: {validas}", "#14532d")
        self.boton_confirmar.setEnabled(validas > 0 and not errores)

    def guardar(self) -> None:
        self._validar()
        if not self.boton_confirmar.isEnabled():
            return
        filas = [f for f in self.filas if not f.vacia()]
        vencidos = [
            f"• {f.lote.currentText()}"
            for f in filas
            if f.lote.currentData()["estado"] == "VENCIDO"
        ]
        if vencidos and not confirmar(
            self,
            "Lotes vencidos",
            "Hay gastos sobre lotes vencidos:\n\n"
            + "\n".join(dict.fromkeys(vencidos))
            + "\n\n¿Registrar todos los gastos de todos modos?",
            "Registrar igual",
        ):
            return
        gastos = [
            {
                "lote_id": f.lote.currentData()["id"],
                "fecha": a_date(f.fecha),
                "cantidad": f.cantidad.text(),
                "unidad": f.unidad.currentData(),
                "notas": f.notas.text().strip(),
            }
            for f in filas
        ]
        try:
            self.repo.registrar_gastos(gastos)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self, "No se registró ningún gasto", f"{error}\n\nNo se guardó nada."
            )
            return
        self.accept()
