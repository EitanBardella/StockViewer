"""Gastos rápidos y múltiples, Excel vivo, lectura de etiquetas y alineaciones."""

import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from src.core.config import cargar_config, guardar_config
from src.db.repository import StockInsuficienteError, StockRepository
from src.ui import lector_etiquetas, stock_tab
from src.ui.dialogs import bulk_dialog
from src.ui.dialogs.bulk_dialog import BulkDialog
from src.ui.dialogs.movement_dialog import MovementDialog
from src.ui.dialogs.product_dialog import ProductDialog
from src.ui.history_tab import HistoryTab
from src.ui.main_window import MainWindow
from src.ui.styles import aplicar_estilos
from src.ui.widgets import CENTRO, DERECHA, IZQUIERDA


@pytest.fixture(scope="module")
def app():
    instancia = QApplication.instance() or QApplication([])
    aplicar_estilos(instancia)
    return instancia


@pytest.fixture
def repo(tmp_path):
    return StockRepository(tmp_path / "datos" / "stock.db")


@pytest.fixture
def avisos(monkeypatch):
    mensajes: list[str] = []
    for nombre in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, nombre, lambda *args: mensajes.append(args[2]))
    return mensajes


def agregar(repo, nombre, dias=100, cantidad="1", unidad="L", tipo="VOLUMEN"):
    hoy = date.today()
    return repo.crear_producto_con_lote(
        nombre,
        "Técnico",
        tipo,
        hoy - timedelta(days=400),
        hoy + timedelta(days=dias),
        cantidad,
        unidad,
    )


def stocks(repo):
    return {x["nombre_comercial"]: x["stock_actual"] for x in repo.listar_lotes()}


# -- Alineación ----------------------------------------------------------------


def test_alineaciones(app, repo):
    agregar(repo, "Alfa")
    ventana = MainWindow(repo)
    for tabla, izquierda, derecha in (
        (ventana.stock_tab.tabla, {0, 1}, {5}),
        (ventana.history_tab.tabla, {1, 5}, {4}),
    ):
        for columna in range(tabla.columnCount()):
            esperada = (
                IZQUIERDA if columna in izquierda else DERECHA if columna in derecha else CENTRO
            )
            assert tabla.item(0, columna).textAlignment() == esperada, columna
        assert tabla.horizontalHeader().defaultAlignment() & Qt.AlignmentFlag.AlignHCenter


# -- Gasto rápido ---------------------------------------------------------------


@pytest.fixture
def abiertos(monkeypatch):
    """Registra los diálogos de gasto que abre la pestaña, sin mostrarlos."""
    dialogos: list[MovementDialog] = []

    def no_mostrar(dialogo):
        dialogos.append(dialogo)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(stock_tab.MovementDialog, "exec", no_mostrar)
    return dialogos


def test_boton_superior_usa_la_fila_elegida_o_deja_buscar(app, repo, abiertos):
    agregar(repo, "Alfa", 10)
    beta = agregar(repo, "Beta", 20)
    pestana = stock_tab.StockTab(repo)
    assert pestana.boton_gasto.shortcut().toString() == "F2"

    pestana.boton_gasto.click()
    assert abiertos[-1].lote is None
    assert abiertos[-1].selector.count() == 2
    assert not abiertos[-1].boton_confirmar.isEnabled()

    pestana.tabla.selectRow(1)
    pestana.actualizar()  # la selección se conserva
    assert pestana.lote_seleccionado() == beta
    pestana.boton_gasto.click()
    assert abiertos[-1].lote["id"] == beta
    assert abiertos[-1].selector.currentData()["id"] == beta


def test_doble_clic_abre_salvo_agotado(app, repo, abiertos):
    agotado = agregar(repo, "Alfa", 10)
    repo.registrar_gasto(agotado, date.today(), "1", "L")
    beta = agregar(repo, "Beta", 20)
    pestana = stock_tab.StockTab(repo)

    pestana.tabla.cellDoubleClicked.emit(0, 0)
    assert abiertos == []
    pestana.tabla.cellDoubleClicked.emit(1, 0)
    assert abiertos[-1].lote["id"] == beta
    assert abiertos[-1].selector is None

    pestana.tabla.selectRow(0)  # agotado: el botón superior deja elegir otro
    pestana.boton_gasto.click()
    assert abiertos[-1].lote is None


def test_selector_de_lote(app, repo, avisos):
    agregar(repo, "Ácido")
    talco = agregar(repo, "Talco", cantidad="2", unidad="kg", tipo="MASA")
    dialogo = MovementDialog(repo, elegir_lote=True)
    dialogo.buscador.setText("talc")
    assert dialogo.lote["id"] == talco
    assert dialogo.unidad.currentData() == "g"
    dialogo.cantidad.setText("500")
    dialogo.guardar()
    assert avisos == []
    assert stocks(repo) == {"Ácido": 1_000_000, "Talco": 1_500_000}


# -- Varios gastos ---------------------------------------------------------------


def completar(dialogo, fila, nombre, cantidad):
    selector = dialogo.filas[fila].lote
    indice = next(i for i in range(selector.count()) if selector.itemText(i).startswith(nombre))
    selector.setCurrentIndex(indice)
    dialogo.filas[fila].cantidad.setText(cantidad)


def test_varios_gastos_acumulan_el_saldo(app, repo, avisos):
    agregar(repo, "Alfa")
    agregar(repo, "Talco", cantidad="2", unidad="kg", tipo="MASA")
    dialogo = BulkDialog(repo)
    assert not dialogo.boton_confirmar.isEnabled()

    completar(dialogo, 0, "Alfa", "600")
    completar(dialogo, 1, "Alfa", "600")
    assert dialogo.filas[0].saldo.text() == "400 cm³"
    assert dialogo.filas[1].saldo.text() == "Revisar"
    assert not dialogo.boton_confirmar.isEnabled()

    dialogo.filas[1].cantidad.setText("400")
    assert dialogo.filas[1].saldo.text() == "0 cm³"
    completar(dialogo, 2, "Talco", "250")
    dialogo.guardar()

    assert avisos == []
    assert dialogo.result() == QDialog.DialogCode.Accepted
    assert stocks(repo) == {"Alfa": 0, "Talco": 1_750_000}
    assert len(repo.listar_movimientos(tipo="GASTO")) == 3


def test_varios_gastos_son_todo_o_nada(repo):
    lote = agregar(repo, "Alfa")
    base = {"lote_id": lote, "fecha": date.today(), "unidad": "cm3", "notas": ""}
    with pytest.raises(StockInsuficienteError, match="Fila 2"):
        repo.registrar_gastos([base | {"cantidad": "600"}, base | {"cantidad": "600"}])
    assert stocks(repo) == {"Alfa": 1_000_000}
    assert repo.listar_movimientos(tipo="GASTO") == []


def test_quitar_fila_y_lote_vencido(app, repo, monkeypatch):
    agregar(repo, "Viejo", -3)
    respuestas = iter([False, True])
    monkeypatch.setattr(bulk_dialog, "confirmar", lambda *args: next(respuestas))
    dialogo = BulkDialog(repo)
    completar(dialogo, 1, "Viejo", "100")
    dialogo.quitar_fila(dialogo.filas[0])
    assert dialogo.tabla.rowCount() == len(dialogo.filas) == 2

    dialogo.guardar()
    assert stocks(repo) == {"Viejo": 1_000_000}
    dialogo.guardar()
    assert stocks(repo) == {"Viejo": 900_000}


# -- Excel vivo -------------------------------------------------------------------


def test_config_tolera_archivo_danado(tmp_path):
    assert cargar_config(tmp_path) == {}
    (tmp_path / "config.json").write_text("{roto", encoding="utf-8")
    assert cargar_config(tmp_path) == {}
    guardar_config(tmp_path, {"a": 1})
    guardar_config(tmp_path, {"b": "ñ"})
    assert cargar_config(tmp_path) == {"a": 1, "b": "ñ"}


def elegir_archivo(monkeypatch, ruta):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(ruta), ""))


def test_excel_vivo_se_recuerda_y_actualiza_al_cerrar(app, repo, avisos, monkeypatch, tmp_path):
    agregar(repo, "Alfa")
    destino = tmp_path / "Stock_Actual.xlsx"
    elegir_archivo(monkeypatch, destino)
    ventana = MainWindow(repo)
    ventana.excel_vivo.casilla.setChecked(True)
    assert cargar_config(repo.db_path.parent)["excel_vivo_ruta"] == str(destino)
    ventana.close()
    assert load_workbook(destino)["Stock actual"]["A2"].value == "Alfa"

    agregar(repo, "Beta")
    otra = MainWindow(repo)
    assert otra.excel_vivo.casilla.isChecked()
    otra.close()
    assert load_workbook(destino)["Stock actual"].max_row == 3
    assert avisos == []


def test_excel_vivo_cancelar_eleccion_no_lo_activa(app, repo, monkeypatch):
    elegir_archivo(monkeypatch, "")
    ventana = MainWindow(repo)
    ventana.excel_vivo.casilla.setChecked(True)
    assert not ventana.excel_vivo.casilla.isChecked()


@pytest.mark.parametrize("problema", ["sin_carpeta", "abierto"])
def test_excel_vivo_avisa_sin_romper_el_cierre(app, repo, avisos, monkeypatch, tmp_path, problema):
    agregar(repo, "Alfa")
    destino = tmp_path / ("no_existe" if problema == "sin_carpeta" else "") / "s.xlsx"
    elegir_archivo(monkeypatch, destino)
    if problema == "abierto":

        def fallar(*args):
            raise PermissionError

        monkeypatch.setattr("src.ui.excel_vivo.export_to_excel", fallar)
    ventana = MainWindow(repo)
    ventana.excel_vivo.casilla.setChecked(True)
    assert ventana.close()
    assert ("carpeta" if problema == "sin_carpeta" else "abierto") in avisos[0]


def test_excel_vivo_base_vacia_no_pisa_el_archivo(app, repo, monkeypatch, tmp_path):
    destino = tmp_path / "s.xlsx"
    destino.write_bytes(b"datos anteriores")
    elegir_archivo(monkeypatch, destino)
    ventana = MainWindow(repo)
    ventana.excel_vivo.casilla.setChecked(True)
    ventana.close()
    assert destino.read_bytes() == b"datos anteriores"


# -- Lectura de etiquetas -----------------------------------------------------------

LEIDO = {
    "nombre_comercial": "Talco X",
    "nombre_tecnico": "Silicato",
    "fecha_elaboracion": "2026-02-01",
    "fecha_vencimiento": None,
    "cantidad": 1.5,
    "unidad": "kg",
}


def test_lectura_completa_solo_lo_detectado(app, repo):
    dialogo = ProductDialog(repo)
    vencimiento = dialogo.vencimiento.date()
    dialogo.aplicar_lectura(LEIDO)

    assert dialogo.nombre_comercial.text() == "Talco X"
    assert dialogo.tipo.currentData() == "MASA"
    assert (dialogo.cantidad.text(), dialogo.unidad.currentData()) == ("1,5", "kg")
    assert dialogo.elaboracion.date() == QDate(2026, 2, 1)
    assert dialogo.vencimiento.date() == vencimiento
    assert "complete a mano: vencimiento" in dialogo.estado_lectura.text()
    assert repo.listar_productos() == []  # no guarda nada solo


def test_lectura_no_mezcla_tipos_en_producto_existente(app, repo):
    repo.crear_producto("Ácido", "Cítrico", "VOLUMEN")
    dialogo = ProductDialog(repo)
    dialogo.radio_existente.setChecked(True)
    dialogo.aplicar_lectura(LEIDO)
    assert dialogo.cantidad.text() == ""
    assert dialogo.unidad.currentData() == "L"


def test_lectura_en_segundo_plano(app, repo, monkeypatch, tmp_path):
    guardar_config(repo.db_path.parent, {"modelo_ollama": "mi-modelo"})
    modelos: list[str] = []

    def leer(_ruta, modelo):
        modelos.append(modelo)
        return LEIDO

    monkeypatch.setattr(lector_etiquetas, "extract_label_from_image", leer)
    dialogo = ProductDialog(repo)
    dialogo.leer_foto(tmp_path / "x.jpg")
    assert not dialogo.boton_foto.isEnabled()
    dialogo.nombre_tecnico.setText("escrito a mano")
    assert dialogo._lector.wait(5000)
    app.processEvents()

    assert modelos == ["mi-modelo"]
    assert dialogo.boton_foto.isEnabled()
    assert dialogo.nombre_comercial.text() == "Talco X"
    assert dialogo.nombre_tecnico.text() == "escrito a mano"


def test_fallo_de_lectura_no_rompe(app, repo, monkeypatch, tmp_path):
    def fallar(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(lector_etiquetas, "extract_label_from_image", fallar)
    dialogo = ProductDialog(repo)
    dialogo.leer_foto(tmp_path / "x.jpg")
    assert dialogo._lector.wait(5000)
    app.processEvents()
    assert dialogo.boton_foto.isEnabled()
    assert "boom" in dialogo.estado_lectura.text()


def test_historial_sigue_sin_seleccion(app, repo):
    assert HistoryTab(repo).tabla.selectionMode().name == "NoSelection"
