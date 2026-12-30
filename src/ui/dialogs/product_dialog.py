"""Alta de una muestra: producto nuevo con su primer lote, o lote de un producto existente."""

import re
import sqlite3
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from src.core.units import FACTORES, TipoUnidad, format_numero, to_milli_base
from src.db.repository import StockRepository
from src.ui.styles import TEXTO_AVISO, TEXTO_ERROR, TEXTO_OK

SIMBOLOS = {"L": "L", "cm3": "cm³", "kg": "kg", "g": "g"}
NOMBRES_TIPO = {TipoUnidad.VOLUMEN: "Volumen", TipoUnidad.MASA: "Masa"}
# "1.000" o "12.500": quien escribe puede haber querido separar miles.
_PARECE_MILES = re.compile(r"\s*[1-9]\d{0,2}\.\d{3}\s*")


def interpretar_cantidad(texto: str, unidad: str, tipo_unidad: str) -> tuple[bool, str, str]:
    """Devuelve (es_válida, mensaje, color) para la vista previa."""
    if not texto.strip():
        return False, "Escriba la cantidad.", TEXTO_AVISO
    try:
        milli = to_milli_base(texto, unidad, tipo_unidad)
    except ValueError as error:
        return False, f"{error} Use coma para los decimales, sin separar los miles.", TEXTO_ERROR

    grande, chica = FACTORES[TipoUnidad(tipo_unidad)]
    if milli < FACTORES[TipoUnidad(tipo_unidad)][grande]:
        grande, chica = chica, grande
    principal, secundaria = (
        f"{format_numero(milli, u, tipo_unidad)} {SIMBOLOS[u]}" for u in (grande, chica)
    )
    mensaje = f"Se cargarán: {principal} ({secundaria})"
    if _PARECE_MILES.fullmatch(texto):
        aviso = "Atención: el punto es decimal, no separa miles."
        return True, f"{mensaje}\n{aviso}", TEXTO_AVISO
    return True, mensaje, TEXTO_OK


def _selector_fecha(fecha: QDate) -> QDateEdit:
    selector = QDateEdit(fecha)
    selector.setCalendarPopup(True)
    selector.setDisplayFormat("dd/MM/yyyy")
    return selector


def _a_date(selector: QDateEdit) -> date:
    return selector.date().toPython()


def _etiqueta() -> QLabel:
    etiqueta = QLabel()
    etiqueta.setWordWrap(True)
    return etiqueta


def _mostrar(etiqueta: QLabel, mensaje: str, color: str) -> None:
    etiqueta.setText(mensaje)
    etiqueta.setStyleSheet(f"color: {color}; font-weight: bold;")


class ProductDialog(QDialog):
    def __init__(self, repo: StockRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Nueva muestra / lote")
        self.setMinimumWidth(620)

        self.radio_nuevo = QRadioButton("Producto nuevo")
        self.radio_existente = QRadioButton("Lote nuevo de un producto existente")
        grupo = QButtonGroup(self)
        modos = QHBoxLayout()
        for radio in (self.radio_nuevo, self.radio_existente):
            grupo.addButton(radio)
            modos.addWidget(radio)
        modos.addStretch()

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(modos)
        disposicion.addWidget(self._crear_grupo_nuevo())
        disposicion.addWidget(self._crear_grupo_existente())
        disposicion.addWidget(self._crear_grupo_lote())
        disposicion.addLayout(self._crear_botones())

        self.radio_nuevo.toggled.connect(self._cambiar_modo)
        hay_productos = bool(self.repo.listar_productos())
        self.radio_existente.setEnabled(hay_productos)
        self.radio_nuevo.setChecked(True)
        self._filtrar_productos("")
        self._cambiar_modo()
        self._actualizar_fechas()

    # -- Construcción --------------------------------------------------------

    def _crear_grupo_nuevo(self) -> QGroupBox:
        self.grupo_nuevo = QGroupBox("Producto")
        self.nombre_comercial = QLineEdit()
        self.nombre_tecnico = QLineEdit()
        self.tipo = QComboBox()
        for tipo, nombre in NOMBRES_TIPO.items():
            unidades = " / ".join(SIMBOLOS[u] for u in FACTORES[tipo])
            self.tipo.addItem(f"{nombre} ({unidades})", tipo.value)
        self.notas_producto = QLineEdit()
        self.notas_producto.setPlaceholderText("Opcional")

        formulario = QFormLayout(self.grupo_nuevo)
        formulario.addRow("Nombre comercial:", self.nombre_comercial)
        formulario.addRow("Nombre técnico:", self.nombre_tecnico)
        formulario.addRow("Tipo:", self.tipo)
        formulario.addRow("Notas:", self.notas_producto)
        self.tipo.currentIndexChanged.connect(self._actualizar_unidades)
        return self.grupo_nuevo

    def _crear_grupo_existente(self) -> QGroupBox:
        self.grupo_existente = QGroupBox("Producto")
        self.buscar_producto = QLineEdit()
        self.buscar_producto.setPlaceholderText("Escriba parte del nombre comercial o técnico")
        self.producto = QComboBox()
        formulario = QFormLayout(self.grupo_existente)
        formulario.addRow("Buscar:", self.buscar_producto)
        formulario.addRow("Producto:", self.producto)
        self.buscar_producto.textChanged.connect(self._filtrar_productos)
        self.producto.currentIndexChanged.connect(self._actualizar_unidades)
        return self.grupo_existente

    def _crear_grupo_lote(self) -> QGroupBox:
        grupo = QGroupBox("Lote")
        hoy = QDate.currentDate()
        self.elaboracion = _selector_fecha(hoy)
        self.vencimiento = _selector_fecha(hoy.addYears(1))
        self.aviso_fechas = _etiqueta()
        self.cantidad = QLineEdit()
        self.cantidad.setPlaceholderText("Ejemplo: 1,5")
        self.unidad = QComboBox()
        self.vista_previa = _etiqueta()
        self.vista_previa.setMinimumHeight(self.fontMetrics().lineSpacing() * 3)
        self.notas_lote = QLineEdit()
        self.notas_lote.setPlaceholderText("Opcional")

        fila_cantidad = QHBoxLayout()
        fila_cantidad.addWidget(self.cantidad, 1)
        fila_cantidad.addWidget(self.unidad)

        formulario = QFormLayout(grupo)
        formulario.addRow("Fecha de elaboración:", self.elaboracion)
        formulario.addRow("Fecha de vencimiento:", self.vencimiento)
        formulario.addRow("", self.aviso_fechas)
        formulario.addRow("Cantidad inicial:", fila_cantidad)
        formulario.addRow("", self.vista_previa)
        formulario.addRow("Notas:", self.notas_lote)

        self.elaboracion.dateChanged.connect(self._actualizar_fechas)
        self.vencimiento.dateChanged.connect(self._actualizar_fechas)
        self.cantidad.textChanged.connect(self._actualizar_vista_previa)
        self.unidad.currentIndexChanged.connect(self._actualizar_vista_previa)
        return grupo

    def _crear_botones(self) -> QHBoxLayout:
        cancelar = QPushButton("Cancelar")
        self.boton_guardar = QPushButton("Guardar")
        self.boton_guardar.setObjectName("primario")
        # Enter dentro de un campo no debe guardar sin querer.
        for boton in (cancelar, self.boton_guardar):
            boton.setAutoDefault(False)
        cancelar.clicked.connect(self.reject)
        self.boton_guardar.clicked.connect(self.guardar)

        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cancelar)
        fila.addWidget(self.boton_guardar)
        return fila

    # -- Reacciones ----------------------------------------------------------

    def _producto_nuevo(self) -> bool:
        return self.radio_nuevo.isChecked()

    def _tipo_actual(self) -> str | None:
        if self._producto_nuevo():
            return self.tipo.currentData()
        datos = self.producto.currentData()
        return datos[1] if datos else None

    def _cambiar_modo(self) -> None:
        self.grupo_nuevo.setVisible(self._producto_nuevo())
        self.grupo_existente.setVisible(not self._producto_nuevo())
        self._actualizar_unidades()
        self.adjustSize()

    def _filtrar_productos(self, texto: str) -> None:
        self.producto.clear()
        for p in self.repo.listar_productos(texto):
            tipo = NOMBRES_TIPO[TipoUnidad(p["tipo_unidad"])]
            self.producto.addItem(
                f"{p['nombre_comercial']} — {p['nombre_tecnico']} ({tipo})",
                (p["id"], p["tipo_unidad"]),
            )

    def _actualizar_unidades(self) -> None:
        if not hasattr(self, "unidad"):  # todavía se está construyendo el diálogo
            return
        tipo = self._tipo_actual()
        unidades = list(FACTORES[TipoUnidad(tipo)]) if tipo else []
        anterior = self.unidad.currentData()
        self.unidad.clear()
        for unidad in unidades:
            self.unidad.addItem(SIMBOLOS[unidad], unidad)
        if anterior in unidades:
            self.unidad.setCurrentIndex(unidades.index(anterior))
        self._actualizar_vista_previa()

    def _actualizar_vista_previa(self) -> None:
        tipo, unidad = self._tipo_actual(), self.unidad.currentData()
        if not tipo or not unidad:
            _mostrar(self.vista_previa, "Elija un producto.", TEXTO_AVISO)
            return
        _, mensaje, color = interpretar_cantidad(self.cantidad.text(), unidad, tipo)
        _mostrar(self.vista_previa, mensaje, color)

    def _actualizar_fechas(self) -> None:
        elaboracion, vencimiento = _a_date(self.elaboracion), _a_date(self.vencimiento)
        dias = (vencimiento - date.today()).days
        if vencimiento < elaboracion:
            mensaje, color = "El vencimiento es anterior a la elaboración.", TEXTO_ERROR
        elif dias < 0:
            mensaje, color = "Atención: este lote ya está vencido.", TEXTO_AVISO
        elif dias == 0:
            mensaje, color = "Vence hoy.", TEXTO_AVISO
        else:
            mensaje = f"Vence en {dias} {'día' if dias == 1 else 'días'}."
            color = TEXTO_AVISO if dias <= 30 else TEXTO_OK
        _mostrar(self.aviso_fechas, mensaje, color)

    # -- Guardado ------------------------------------------------------------

    def _error_de_formulario(self) -> str | None:
        if self._producto_nuevo():
            if not self.nombre_comercial.text().strip():
                return "Falta el nombre comercial."
            if not self.nombre_tecnico.text().strip():
                return "Falta el nombre técnico."
        elif self._tipo_actual() is None:
            return "Elija un producto de la lista."
        if _a_date(self.vencimiento) < _a_date(self.elaboracion):
            return "El vencimiento no puede ser anterior a la elaboración."
        valida, mensaje, _ = interpretar_cantidad(
            self.cantidad.text(), self.unidad.currentData(), self._tipo_actual()
        )
        return None if valida else mensaje

    def guardar(self) -> None:
        error = self._error_de_formulario()
        if error:
            QMessageBox.warning(self, "Revise los datos", error)
            return

        fechas = (_a_date(self.elaboracion), _a_date(self.vencimiento))
        cantidad = (self.cantidad.text(), self.unidad.currentData())
        notas_lote = self.notas_lote.text().strip()
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            if self._producto_nuevo():
                self.repo.crear_producto_con_lote(
                    self.nombre_comercial.text(),
                    self.nombre_tecnico.text(),
                    self.tipo.currentData(),
                    *fechas,
                    *cantidad,
                    notas_producto=self.notas_producto.text().strip(),
                    notas_lote=notas_lote,
                )
            else:
                producto_id, _ = self.producto.currentData()
                self.repo.crear_lote(producto_id, *fechas, *cantidad, notas_lote)
        except (ValueError, sqlite3.Error) as error_guardado:
            QMessageBox.critical(self, "No se pudo guardar", str(error_guardado))
            return
        finally:
            self.unsetCursor()
        self.accept()
