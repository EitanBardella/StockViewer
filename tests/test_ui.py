"""Pruebas de la interfaz sin pantalla."""

import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from src.db.repository import StockRepository
from src.ui.dialogs.product_dialog import ProductDialog, interpretar_cantidad
from src.ui.main_window import MainWindow
from src.ui.stock_tab import COL_ACCION, COL_COMERCIAL, COL_ESTADO, COL_STOCK, StockTab
from src.ui.styles import aplicar_estilos


@pytest.fixture(scope="module")
def app():
    instancia = QApplication.instance() or QApplication([])
    aplicar_estilos(instancia)
    return instancia


@pytest.fixture
def repo(tmp_path):
    return StockRepository(tmp_path / "stock.db")


@pytest.fixture
def avisos(monkeypatch):
    """Captura los carteles en vez de bloquear el test."""
    mensajes: list[str] = []
    for nombre in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, nombre, lambda *args: mensajes.append(args[2]))
    return mensajes


def agregar(repo, comercial, dias, cantidad="1", unidad="L", tipo="VOLUMEN"):
    hoy = date.today()
    return repo.crear_producto_con_lote(
        comercial,
        "Técnico",
        tipo,
        hoy - timedelta(days=400),
        hoy + timedelta(days=dias),
        cantidad,
        unidad,
    )


def columna(tabla, indice):
    return [tabla.item(fila, indice).text() for fila in range(tabla.rowCount())]


def test_ventana_principal(app, repo):
    ventana = MainWindow(repo)
    assert ventana.windowTitle() == "MuestraStock — Control de Stock de Muestras"
    pestanas = ventana.centralWidget()
    assert [pestanas.tabText(i) for i in range(pestanas.count())] == [
        "Stock actual",
        "Historial de movimientos",
    ]
    assert ventana.stock_tab.tabla.rowCount() == 0
    tabla = ventana.stock_tab.tabla
    tabla.ensurePolished()
    tabla.horizontalHeader().ensurePolished()
    for widget in (app, tabla, tabla.horizontalHeader()):
        assert widget.font().pointSize() >= 11


def test_tabla_busqueda_filtro_y_resumen(app, repo):
    agregar(repo, "Zeta", 200, "1,5")
    agregar(repo, "Ácido", 10, "250", "cm3")
    agregar(repo, "Beta", -5, "2", "kg", "MASA")
    pestana = StockTab(repo)
    tabla = pestana.tabla

    # Por defecto, el vencimiento más próximo arriba.
    assert columna(tabla, COL_COMERCIAL) == ["Beta", "Ácido", "Zeta"]
    assert columna(tabla, COL_ESTADO) == ["Vencido", "Por vencer", "Activo"]
    assert columna(tabla, COL_STOCK) == ["2 kg", "250 cm³", "1,5 L"]
    assert pestana.resumen_por_vencer.text() == "Por vencer: 1"
    assert pestana.resumen_vencidos.text() == "Vencidos: 1"

    tabla.sortItems(COL_COMERCIAL, Qt.SortOrder.AscendingOrder)
    assert columna(tabla, COL_COMERCIAL) == ["Ácido", "Beta", "Zeta"]

    pestana.buscador.setText("acido")
    assert columna(tabla, COL_COMERCIAL) == ["Ácido"]
    assert pestana.resumen_visibles.text() == "Lotes a la vista: 1 de 3"
    assert pestana.resumen_vencidos.text() == "Vencidos: 1"

    pestana.buscador.clear()
    pestana.filtro.setCurrentIndex(pestana.filtro.findData("VENCIDO"))
    assert columna(tabla, COL_COMERCIAL) == ["Beta"]


def test_cada_boton_sigue_a_su_fila_al_ordenar(app, repo, monkeypatch):
    ids = {"Zeta": agregar(repo, "Zeta", 5), "Alfa": agregar(repo, "Alfa", 100)}
    pestana = StockTab(repo)
    pulsados: list[int] = []
    monkeypatch.setattr(pestana, "registrar_gasto", pulsados.append)
    pestana.tabla.sortItems(COL_COMERCIAL, Qt.SortOrder.AscendingOrder)

    for fila in range(pestana.tabla.rowCount()):
        pestana.tabla.cellWidget(fila, COL_ACCION).click()
    assert pulsados == [ids["Alfa"], ids["Zeta"]]


def test_boton_gasto_no_modifica_el_stock(app, repo, avisos):
    agregar(repo, "Alfa", 100)
    pestana = StockTab(repo)
    pestana.tabla.cellWidget(0, COL_ACCION).click()
    assert "No se modificó el stock" in avisos[0]
    assert len(repo.listar_movimientos()) == 1


@pytest.mark.parametrize(
    ("texto", "unidad", "tipo", "esperado"),
    [
        ("1,50", "L", "VOLUMEN", "Se cargarán: 1,5 L (1500 cm³)"),
        ("250", "cm3", "VOLUMEN", "Se cargarán: 250 cm³ (0,25 L)"),
        ("2", "kg", "MASA", "Se cargarán: 2 kg (2000 g)"),
    ],
)
def test_vista_previa(texto, unidad, tipo, esperado):
    assert interpretar_cantidad(texto, unidad, tipo)[:2] == (True, esperado)


def test_vista_previa_avisa_ambiguedad_y_errores():
    valida, mensaje, _ = interpretar_cantidad("1.000", "cm3", "VOLUMEN")
    assert valida and "1 cm³" in mensaje and "no separa miles" in mensaje
    for texto in ("", "1.000,5", "abc", "0,0001", "0", "-2"):
        assert interpretar_cantidad(texto, "cm3", "VOLUMEN")[0] is False


def test_alta_de_producto_nuevo(app, repo, avisos):
    dialogo = ProductDialog(repo)
    assert not dialogo.radio_existente.isEnabled()
    dialogo.nombre_comercial.setText("Talco")
    dialogo.nombre_tecnico.setText("Silicato")
    dialogo.tipo.setCurrentIndex(dialogo.tipo.findData("MASA"))
    assert [dialogo.unidad.itemData(i) for i in range(dialogo.unidad.count())] == ["kg", "g"]
    dialogo.cantidad.setText("1,5")
    assert "1,5 kg" in dialogo.vista_previa.text()
    dialogo.guardar()

    assert avisos == []
    assert dialogo.result() == QDialog.DialogCode.Accepted
    (nuevo,) = repo.listar_lotes()
    assert (nuevo["nombre_comercial"], nuevo["stock_actual"]) == ("Talco", 1_500_000)


def test_alta_de_lote_en_producto_existente(app, repo, avisos):
    repo.crear_producto("Ácido", "Cítrico", "VOLUMEN")
    repo.crear_producto("Talco", "Silicato", "MASA")
    dialogo = ProductDialog(repo)
    dialogo.radio_existente.setChecked(True)
    dialogo.buscar_producto.setText("silic")
    assert dialogo.producto.count() == 1
    dialogo.cantidad.setText("500")
    dialogo.unidad.setCurrentIndex(dialogo.unidad.findData("g"))
    dialogo.guardar()

    assert avisos == []
    (nuevo,) = repo.listar_lotes()
    assert (nuevo["nombre_comercial"], nuevo["stock_actual"]) == ("Talco", 500_000)


@pytest.mark.parametrize(
    ("cantidad", "dias_vencimiento", "tecnico", "esperado"),
    [
        ("abc", 30, "Silicato", "Cantidad no válida"),
        ("1", -1, "Silicato", "anterior a la elaboración"),
        ("1", 30, "", "nombre técnico"),
    ],
)
def test_alta_invalida_no_guarda(app, repo, avisos, cantidad, dias_vencimiento, tecnico, esperado):
    dialogo = ProductDialog(repo)
    dialogo.nombre_comercial.setText("Talco")
    dialogo.nombre_tecnico.setText(tecnico)
    dialogo.cantidad.setText(cantidad)
    dialogo.vencimiento.setDate(QDate.currentDate().addDays(dias_vencimiento))
    dialogo.guardar()

    assert esperado in avisos[0]
    assert dialogo.result() != QDialog.DialogCode.Accepted
    assert repo.listar_productos() == []
