"""Alta de una muestra: producto nuevo con su primer lote, o lote de un producto existente."""

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from src.core.config import cargar_config
from src.core.units import FACTORES, TipoUnidad, to_milli_base
from src.db.repository import StockRepository
from src.services.ollama_extractor import MODELO_POR_DEFECTO
from src.ui.lector_etiquetas import LectorEtiqueta
from src.ui.styles import TEXTO_AVISO, TEXTO_ERROR, TEXTO_OK
from src.ui.widgets import (
    SIMBOLOS,
    a_date,
    aviso_de_miles,
    con_equivalencia,
    etiqueta_multilinea,
    mostrar_mensaje,
    selector_fecha,
)

NOMBRES_TIPO = {TipoUnidad.VOLUMEN: "Volumen", TipoUnidad.MASA: "Masa"}


def interpretar_cantidad(texto: str, unidad: str, tipo_unidad: str) -> tuple[bool, str, str]:
    """Devuelve (es_válida, mensaje, color) para la vista previa."""
    if not texto.strip():
        return False, "Escriba la cantidad.", TEXTO_AVISO
    try:
        milli = to_milli_base(texto, unidad, tipo_unidad)
    except ValueError as error:
        return False, f"{error} Use coma para los decimales, sin separar los miles.", TEXTO_ERROR

    mensaje = f"Se cargarán: {con_equivalencia(milli, tipo_unidad)}"
    aviso = aviso_de_miles(texto)
    if aviso:
        return True, f"{mensaje}\n{aviso}", TEXTO_AVISO
    return True, mensaje, TEXTO_OK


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
        self.boton_foto = QPushButton("Leer foto de etiqueta (IA)")
        self.boton_foto.setAutoDefault(False)
        self.boton_foto.clicked.connect(self.elegir_foto)
        modos.addWidget(self.boton_foto)
        self.estado_lectura = etiqueta_multilinea()
        self.estado_lectura.hide()
        self._campos_al_leer: dict = {}

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(modos)
        disposicion.addWidget(self.estado_lectura)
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
        self.elaboracion = selector_fecha(hoy)
        self.vencimiento = selector_fecha(hoy.addYears(1))
        self.aviso_fechas = etiqueta_multilinea()
        self.cantidad = QLineEdit()
        self.cantidad.setPlaceholderText("Ejemplo: 1,5")
        self.unidad = QComboBox()
        self.vista_previa = etiqueta_multilinea()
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
            mostrar_mensaje(self.vista_previa, "Elija un producto.", TEXTO_AVISO)
            return
        _, mensaje, color = interpretar_cantidad(self.cantidad.text(), unidad, tipo)
        mostrar_mensaje(self.vista_previa, mensaje, color)

    def _actualizar_fechas(self) -> None:
        elaboracion, vencimiento = a_date(self.elaboracion), a_date(self.vencimiento)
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
        mostrar_mensaje(self.aviso_fechas, mensaje, color)

    # -- Lectura de etiqueta (opcional) --------------------------------------

    def elegir_foto(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Foto de la etiqueta", "", "Imágenes (*.jpg *.jpeg *.png *.webp)"
        )
        if ruta:
            self.leer_foto(Path(ruta))

    def leer_foto(self, ruta: Path) -> None:
        modelo = cargar_config(self.repo.db_path.parent).get("modelo_ollama")
        self.boton_foto.setEnabled(False)
        # Lo que se escriba mientras se lee la foto no se sobrescribe.
        self._campos_al_leer = self._valores_actuales()
        self._informar(
            "Leyendo la etiqueta… puede tardar varios minutos. Puede seguir escribiendo.",
            TEXTO_AVISO,
        )
        self._lector = LectorEtiqueta(ruta, modelo or MODELO_POR_DEFECTO)
        self._lector.leido.connect(self.aplicar_lectura)
        self._lector.fallo.connect(self.mostrar_fallo)
        self._lector.start()

    def _informar(self, mensaje: str, color: str) -> None:
        mostrar_mensaje(self.estado_lectura, mensaje, color)
        self.estado_lectura.show()

    def mostrar_fallo(self, mensaje: str) -> None:
        self.boton_foto.setEnabled(True)
        self._informar(mensaje, TEXTO_ERROR)

    def _valores_actuales(self) -> dict:
        return {
            "nombre_comercial": self.nombre_comercial.text(),
            "nombre_tecnico": self.nombre_tecnico.text(),
            "fecha_elaboracion": self.elaboracion.date(),
            "fecha_vencimiento": self.vencimiento.date(),
            "cantidad": self.cantidad.text(),
        }

    def _sin_tocar(self, campo: str) -> bool:
        actual = self._valores_actuales()[campo]
        return self._campos_al_leer.get(campo, actual) == actual

    def aplicar_lectura(self, datos: dict) -> None:
        """Completa solo lo detectado; el usuario revisa y corrige antes de guardar."""
        self.boton_foto.setEnabled(True)
        leidos: list[str] = []
        faltan: list[str] = []

        if self._producto_nuevo():
            for campo, caja, nombre in (
                ("nombre_comercial", self.nombre_comercial, "nombre comercial"),
                ("nombre_tecnico", self.nombre_tecnico, "nombre técnico"),
            ):
                if datos.get(campo) and self._sin_tocar(campo):
                    caja.setText(datos[campo])
                    leidos.append(nombre)
                elif not datos.get(campo):
                    faltan.append(nombre)

        for campo, selector, nombre in (
            ("fecha_elaboracion", self.elaboracion, "elaboración"),
            ("fecha_vencimiento", self.vencimiento, "vencimiento"),
        ):
            if datos.get(campo) and self._sin_tocar(campo):
                selector.setDate(QDate.fromString(datos[campo], "yyyy-MM-dd"))
                leidos.append(nombre)
            elif not datos.get(campo):
                faltan.append(nombre)

        if self._aplicar_cantidad(datos.get("cantidad"), datos.get("unidad")):
            leidos.append("cantidad")
        else:
            faltan.append("cantidad")

        mensaje = "Revise todo antes de guardar."
        if leidos:
            mensaje += f" Leído: {', '.join(leidos)}."
        if faltan:
            mensaje += f" Sin leer, complete a mano: {', '.join(faltan)}."
        self._informar(mensaje, TEXTO_AVISO)

    def _aplicar_cantidad(self, cantidad: float | None, unidad: str | None) -> bool:
        # Sin unidad no se carga: el número podría tomarse en la unidad equivocada.
        if cantidad is None or unidad is None or not self._sin_tocar("cantidad"):
            return False
        tipo = next(t for t, unidades in FACTORES.items() if unidad in unidades)
        if self._producto_nuevo():
            self.tipo.setCurrentIndex(self.tipo.findData(tipo.value))
        elif self._tipo_actual() != tipo.value:
            return False
        texto = format(Decimal(str(cantidad)).normalize(), "f").replace(".", ",")
        self.unidad.setCurrentIndex(self.unidad.findData(unidad))
        self.cantidad.setText(texto)
        return True

    # -- Guardado ------------------------------------------------------------

    def _error_de_formulario(self) -> str | None:
        if self._producto_nuevo():
            if not self.nombre_comercial.text().strip():
                return "Falta el nombre comercial."
            if not self.nombre_tecnico.text().strip():
                return "Falta el nombre técnico."
        elif self._tipo_actual() is None:
            return "Elija un producto de la lista."
        if a_date(self.vencimiento) < a_date(self.elaboracion):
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

        fechas = (a_date(self.elaboracion), a_date(self.vencimiento))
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
