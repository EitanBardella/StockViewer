"""Registro de un gasto sobre un lote."""

import sqlite3

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core.units import FACTORES, TipoUnidad, format_stock, to_milli_base
from src.db.repository import StockRepository
from src.ui.styles import COLORES_ESTADO, TEXTO_AVISO, TEXTO_ERROR, TEXTO_OK
from src.ui.widgets import (
    SIMBOLOS,
    a_date,
    aviso_de_miles,
    confirmar,
    descripcion_lote,
    etiqueta_multilinea,
    fecha_visible,
    mostrar_mensaje,
    selector_fecha,
)


def interpretar_gasto(
    texto: str, unidad: str, tipo_unidad: str, stock: int
) -> tuple[bool, str, str]:
    """Devuelve (es_válido, mensaje, color) para la vista previa."""
    if not texto.strip():
        return False, "Escriba la cantidad a descontar.", TEXTO_AVISO
    try:
        milli = to_milli_base(texto, unidad, tipo_unidad)
    except ValueError as error:
        return False, f"{error} Use coma para los decimales, sin separar los miles.", TEXTO_ERROR

    pedido = format_stock(milli, tipo_unidad)
    if milli > stock:
        disponible = format_stock(stock, tipo_unidad)
        mensaje = f"No alcanza: quiere descontar {pedido} y hay {disponible}."
        return False, mensaje, TEXTO_ERROR
    mensaje = f"Se descontarán: {pedido} — Nuevo saldo: {format_stock(stock - milli, tipo_unidad)}"
    aviso = aviso_de_miles(texto)
    if aviso:
        return True, f"{mensaje}\n{aviso}", TEXTO_AVISO
    return True, mensaje, TEXTO_OK


class MovementDialog(QDialog):
    def __init__(
        self,
        repo: StockRepository,
        lote: dict | None = None,
        parent: QWidget | None = None,
        *,
        elegir_lote: bool = False,
    ) -> None:
        """`lote` es una fila de `StockRepository.listar_lotes`.

        Con `elegir_lote` (o sin lote) se muestra un buscador para elegirlo o cambiarlo.
        """
        super().__init__(parent)
        self.repo = repo
        self.lote: dict | None = None
        self.setWindowTitle("Registrar gasto")
        self.setMinimumWidth(600)

        disposicion = QVBoxLayout(self)
        self.selector = None
        if elegir_lote or lote is None:
            disposicion.addLayout(self._crear_selector())
        disposicion.addLayout(self._crear_encabezado())

        fondo, texto = COLORES_ESTADO["VENCIDO"]
        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(
            f"background: {fondo}; color: {texto}; font-weight: bold;"
            f" border: 2px solid {TEXTO_ERROR}; border-radius: 4px; padding: 10px;"
        )
        disposicion.addWidget(self.banner)

        self.fecha = selector_fecha(QDate.currentDate())
        self.fecha.setMaximumDate(QDate.currentDate())
        self.cantidad = QLineEdit()
        self.cantidad.setPlaceholderText("Ejemplo: 250")
        self.unidad = QComboBox()
        self.vista_previa = etiqueta_multilinea()
        self.vista_previa.setMinimumHeight(self.fontMetrics().lineSpacing() * 3)
        self.notas = QLineEdit()
        self.notas.setPlaceholderText("Opcional: campo, lote o ensayo donde se usó")

        fila_cantidad = QHBoxLayout()
        fila_cantidad.addWidget(self.cantidad, 1)
        fila_cantidad.addWidget(self.unidad)

        formulario = QFormLayout()
        formulario.addRow("Fecha del gasto:", self.fecha)
        formulario.addRow("Cantidad a descontar:", fila_cantidad)
        formulario.addRow("", self.vista_previa)
        formulario.addRow("Notas:", self.notas)
        disposicion.addLayout(formulario)
        disposicion.addLayout(self._crear_botones())

        self.cantidad.textChanged.connect(self._actualizar_vista_previa)
        self.unidad.currentIndexChanged.connect(self._actualizar_vista_previa)
        self._usar_lote(lote)
        if self.selector is not None:
            self._filtrar_lotes("", lote["id"] if lote else None)
        (self.cantidad if lote else self.buscador).setFocus()

    # -- Construcción --------------------------------------------------------

    def _crear_selector(self) -> QFormLayout:
        self.buscador = QLineEdit()
        self.buscador.setPlaceholderText("Escriba parte del nombre comercial o técnico")
        self.selector = QComboBox()
        formulario = QFormLayout()
        formulario.addRow("Buscar:", self.buscador)
        formulario.addRow("Lote:", self.selector)
        self.buscador.textChanged.connect(lambda texto: self._filtrar_lotes(texto))
        self.selector.currentIndexChanged.connect(
            lambda _: self._usar_lote(self.selector.currentData())
        )
        return formulario

    def _crear_encabezado(self) -> QFormLayout:
        encabezado = QFormLayout()
        self.datos: list[QLabel] = []
        for titulo in ("Nombre comercial:", "Nombre técnico:", "Vencimiento:", "Stock actual:"):
            etiqueta = QLabel()
            etiqueta.setTextFormat(Qt.TextFormat.PlainText)
            etiqueta.setWordWrap(True)
            etiqueta.setStyleSheet("font-weight: bold;")
            encabezado.addRow(titulo, etiqueta)
            self.datos.append(etiqueta)
        return encabezado

    def _crear_botones(self) -> QHBoxLayout:
        cancelar = QPushButton("Cancelar")
        self.boton_confirmar = QPushButton("Confirmar gasto")
        self.boton_confirmar.setObjectName("primario")
        # Enter dentro de un campo no debe registrar sin querer.
        for boton in (cancelar, self.boton_confirmar):
            boton.setAutoDefault(False)
        cancelar.clicked.connect(self.reject)
        self.boton_confirmar.clicked.connect(self.guardar)

        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cancelar)
        fila.addWidget(self.boton_confirmar)
        return fila

    # -- Reacciones ----------------------------------------------------------

    def _filtrar_lotes(self, texto: str, preferido: int | None = None) -> None:
        if preferido is None and self.lote:
            preferido = self.lote["id"]
        lotes = [x for x in self.repo.listar_lotes(texto) if x["stock_actual"] > 0]
        self.selector.blockSignals(True)
        self.selector.clear()
        for lote in lotes:
            self.selector.addItem(descripcion_lote(lote), lote)
        # Sin elección previa no se propone ninguno, salvo que la búsqueda deje uno solo.
        indice = next((i for i, x in enumerate(lotes) if x["id"] == preferido), -1)
        if indice < 0 and len(lotes) == 1 and texto.strip():
            indice = 0
        self.selector.setCurrentIndex(indice)
        self.selector.setPlaceholderText("Elija un lote" if lotes else "No hay lotes con stock")
        self.selector.blockSignals(False)
        self._usar_lote(self.selector.currentData())

    def _usar_lote(self, lote: dict | None) -> None:
        self.lote = lote
        if lote:
            valores = (
                lote["nombre_comercial"],
                lote["nombre_tecnico"],
                fecha_visible(lote["fecha_vencimiento"]),
                format_stock(lote["stock_actual"], lote["tipo_unidad"]),
            )
        else:
            valores = ("—",) * len(self.datos)
        for etiqueta, valor in zip(self.datos, valores, strict=True):
            etiqueta.setText(valor)

        self.vencido = bool(lote) and lote["estado"] == "VENCIDO"
        if self.vencido:
            self.banner.setText(
                f"⚠ LOTE VENCIDO el {fecha_visible(lote['fecha_vencimiento'])}."
                " Verifique antes de usarlo."
            )
        self.banner.setVisible(self.vencido)

        unidades = list(FACTORES[TipoUnidad(lote["tipo_unidad"])]) if lote else []
        if unidades != [self.unidad.itemData(i) for i in range(self.unidad.count())]:
            self.unidad.blockSignals(True)
            self.unidad.clear()
            for unidad in unidades:
                self.unidad.addItem(SIMBOLOS[unidad], unidad)
            # Los gastos suelen ser chicos: se propone cm³ o g.
            self.unidad.setCurrentIndex(len(unidades) - 1)
            self.unidad.blockSignals(False)
        self._actualizar_vista_previa()

    def _interpretar(self) -> tuple[bool, str, str]:
        if not self.lote:
            return False, "Elija un lote.", TEXTO_AVISO
        return interpretar_gasto(
            self.cantidad.text(),
            self.unidad.currentData(),
            self.lote["tipo_unidad"],
            self.lote["stock_actual"],
        )

    def _actualizar_vista_previa(self) -> None:
        if not hasattr(self, "boton_confirmar"):  # todavía se está construyendo
            return
        valido, mensaje, color = self._interpretar()
        mostrar_mensaje(self.vista_previa, mensaje, color)
        self.boton_confirmar.setEnabled(valido)

    def guardar(self) -> None:
        valido, mensaje, _ = self._interpretar()
        if not valido:
            return
        if self.vencido and not confirmar(
            self,
            "Lote vencido",
            f"Este lote venció el {fecha_visible(self.lote['fecha_vencimiento'])}.\n\n"
            f"{mensaje}\n\n¿Registrar el gasto de todos modos?",
            "Registrar igual",
        ):
            return
        try:
            self.repo.registrar_gasto(
                self.lote["id"],
                a_date(self.fecha),
                self.cantidad.text(),
                self.unidad.currentData(),
                self.notas.text().strip(),
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(self, "No se pudo registrar el gasto", str(error))
            return
        self.accept()
