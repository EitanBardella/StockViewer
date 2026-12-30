"""Pruebas de la interfaz sin pantalla."""

import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from src.db.repository import StockRepository
from src.ui import history_tab, main_window
from src.ui.dialogs import movement_dialog
from src.ui.dialogs.movement_dialog import MovementDialog
from src.ui.dialogs.product_dialog import ProductDialog, interpretar_cantidad
from src.ui.history_tab import COL_ACCION as H_ACCION
from src.ui.history_tab import COL_CANTIDAD as H_CANTIDAD
from src.ui.history_tab import COL_NOTAS as H_NOTAS
from src.ui.history_tab import COL_PRODUCTO as H_PRODUCTO
from src.ui.history_tab import COL_TIPO as H_TIPO
from src.ui.history_tab import HistoryTab
from src.ui.main_window import MainWindow
from src.ui.stock_tab import COL_ACCION, COL_COMERCIAL, COL_ESTADO, COL_STOCK, StockTab
from src.ui.styles import aplicar_estilos
from src.ui.widgets import confirmar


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


# -- Registrar gasto ----------------------------------------------------------


def lote_unico(repo):
    (lote,) = repo.listar_lotes()
    return lote


def test_gasto_vista_previa_y_registro(app, repo, avisos):
    agregar(repo, "Alfa", 100, "1750", "cm3")
    dialogo = MovementDialog(repo, lote_unico(repo))
    assert dialogo.banner.isHidden()
    assert dialogo.unidad.currentData() == "cm3"
    assert not dialogo.boton_confirmar.isEnabled()

    dialogo.cantidad.setText("250")
    assert dialogo.vista_previa.text() == "Se descontarán: 250 cm³ — Nuevo saldo: 1,5 L"
    assert dialogo.boton_confirmar.isEnabled()
    dialogo.notas.setText("Ensayo 3")
    dialogo.boton_confirmar.click()

    assert avisos == []
    assert dialogo.result() == QDialog.DialogCode.Accepted
    assert lote_unico(repo)["stock_actual"] == 1_500_000
    assert repo.listar_movimientos(tipo="GASTO")[0]["notas"] == "Ensayo 3"


@pytest.mark.parametrize("texto", ["1000,001", "abc", "0", "-1", ""])
def test_gasto_invalido_deshabilita_confirmar(app, repo, texto):
    agregar(repo, "Alfa", 100)
    dialogo = MovementDialog(repo, lote_unico(repo))
    dialogo.cantidad.setText(texto)
    assert not dialogo.boton_confirmar.isEnabled()
    dialogo.guardar()
    assert dialogo.result() != QDialog.DialogCode.Accepted
    assert len(repo.listar_movimientos()) == 1


@pytest.mark.parametrize(("acepta", "stock_final"), [(False, 1_000_000), (True, 900_000)])
def test_gasto_de_lote_vencido_pide_confirmacion(app, repo, monkeypatch, acepta, stock_final):
    agregar(repo, "Alfa", -3)
    preguntas: list[str] = []

    def responder(_padre, _titulo, texto, _si):
        preguntas.append(texto)
        return acepta

    monkeypatch.setattr(movement_dialog, "confirmar", responder)
    dialogo = MovementDialog(repo, lote_unico(repo))
    assert not dialogo.banner.isHidden()
    dialogo.cantidad.setText("100")
    dialogo.guardar()

    assert len(preguntas) == 1
    assert lote_unico(repo)["stock_actual"] == stock_final


# -- Historial y sincronización -----------------------------------------------


@pytest.fixture
def acepta_todo(monkeypatch):
    monkeypatch.setattr(history_tab, "confirmar", lambda *args: True)


def boton(pestana, fila):
    return pestana.tabla.cellWidget(fila, H_ACCION)


def test_historial_muestra_y_filtra(app, repo):
    agregar(repo, "Alfa", 100)
    agregar(repo, "Talco", 100, "2", "kg", "MASA")
    lote_id = repo.listar_lotes("alfa")[0]["id"]
    repo.registrar_gasto(lote_id, date.today() - timedelta(days=60), "250", "cm3", "campo")
    pestana = HistoryTab(repo)
    tabla = pestana.tabla

    assert columna(tabla, H_TIPO) == ["Ingreso", "Ingreso", "Gasto"]
    assert columna(tabla, H_CANTIDAD) == [
        "+2 kg (2000 g)",
        "+1 L (1000 cm³)",
        "−250 cm³ (0,25 L)",
    ]
    assert columna(tabla, H_PRODUCTO)[0] == "Talco / Técnico"

    pestana.tipo.setCurrentIndex(pestana.tipo.findData("GASTO"))
    assert columna(tabla, H_NOTAS) == ["campo"]
    pestana.tipo.setCurrentIndex(0)

    pestana.producto.setCurrentIndex(2)  # Talco
    assert tabla.rowCount() == 1
    pestana.actualizar()  # conserva el filtro
    assert tabla.rowCount() == 1
    pestana.producto.setCurrentIndex(0)

    pestana.usar_desde.setChecked(True)
    assert tabla.rowCount() == 2
    pestana.usar_desde.setChecked(False)
    pestana.usar_hasta.setChecked(True)
    pestana.hasta.setDate(QDate.currentDate().addDays(-1))
    assert columna(tabla, H_TIPO) == ["Gasto"]


def test_anular_actualiza_las_dos_pestanas(app, repo, avisos, acepta_todo):
    agregar(repo, "Alfa", 100)
    repo.registrar_gasto(lote_unico(repo)["id"], date.today(), "250", "cm3")
    ventana = MainWindow(repo)
    stock, historial = ventana.stock_tab, ventana.history_tab
    assert columna(stock.tabla, COL_STOCK) == ["750 cm³"]

    boton(historial, 0).click()  # el gasto es el más reciente

    assert avisos == []
    assert columna(stock.tabla, COL_STOCK) == ["1 L"]
    assert columna(historial.tabla, H_TIPO) == ["Anulación", "Gasto", "Ingreso"]
    assert columna(historial.tabla, H_NOTAS)[0].startswith("Compensa: Gasto del")
    assert [(boton(historial, f).text(), boton(historial, f).isEnabled()) for f in range(3)] == [
        ("Anular", False),
        ("Anulado", False),
        ("Anular", True),
    ]


def test_anular_ingreso_con_gastos_muestra_el_motivo(app, repo, avisos, acepta_todo):
    agregar(repo, "Alfa", 100)
    repo.registrar_gasto(lote_unico(repo)["id"], date.today(), "250", "cm3")
    pestana = HistoryTab(repo)
    boton(pestana, 1).click()
    assert "Anule antes los gastos" in avisos[0]
    assert len(repo.listar_movimientos()) == 2


def test_anular_cancelado_no_cambia_nada(app, repo, monkeypatch):
    agregar(repo, "Alfa", 100)
    monkeypatch.setattr(history_tab, "confirmar", lambda *args: False)
    boton(HistoryTab(repo), 0).click()
    assert len(repo.listar_movimientos()) == 1


def test_gasto_desde_stock_actualiza_el_historial(app, repo, monkeypatch):
    agregar(repo, "Alfa", 100)
    ventana = MainWindow(repo)

    def completar(dialogo):
        dialogo.cantidad.setText("100")
        dialogo.guardar()
        return dialogo.result()

    monkeypatch.setattr(MovementDialog, "exec", completar)
    ventana.stock_tab.tabla.cellWidget(0, COL_ACCION).click()

    assert columna(ventana.stock_tab.tabla, COL_STOCK) == ["900 cm³"]
    assert columna(ventana.history_tab.tabla, H_TIPO) == ["Gasto", "Ingreso"]


def test_refresca_solo_si_cambio_el_dia(app, repo, monkeypatch):
    ventana = MainWindow(repo)
    llamadas: list[bool] = []
    monkeypatch.setattr(ventana.stock_tab, "actualizar", lambda: llamadas.append(True))
    pestanas = ventana.centralWidget()

    pestanas.setCurrentIndex(1)
    assert llamadas == []
    ventana._dia = date.today() - timedelta(days=1)
    pestanas.setCurrentIndex(0)
    assert llamadas == [True]


@pytest.mark.parametrize(("pulsar", "esperado"), [("Sí, anular", True), ("Cancelar", False)])
def test_cartel_de_confirmacion(app, pulsar, esperado):
    def responder():
        caja = app.activeModalWidget()
        assert caja.defaultButton().text() == "Cancelar"
        next(b for b in caja.buttons() if b.text() == pulsar).click()

    QTimer.singleShot(0, responder)
    assert confirmar(None, "Título", "¿Seguro?", "Sí, anular") is esperado


# -- Exportación y copia de seguridad -----------------------------------------


@pytest.mark.parametrize(
    ("falla", "esperado"), [(None, "Se guardó en"), (PermissionError, "abierto en Excel")]
)
def test_boton_exportar(app, repo, avisos, monkeypatch, tmp_path, falla, esperado):
    destino = tmp_path / "salida.xlsx"
    propuestas: list[str] = []

    def elegir(_padre, _titulo, propuesta, _filtro):
        propuestas.append(propuesta)
        return str(destino), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", elegir)
    if falla:

        def fallar(*args):
            raise falla

        monkeypatch.setattr(main_window, "export_to_excel", fallar)
    ventana = MainWindow(repo)  # la referencia evita que Qt destruya la ventana
    ventana.boton_exportar.click()

    assert propuestas[0].endswith(f"MuestraStock_{date.today().isoformat()}.xlsx")
    assert esperado in avisos[0]
    assert destino.exists() is (falla is None)


@pytest.mark.parametrize("hubo_cambios", [False, True])
def test_copia_al_cerrar_solo_si_hubo_cambios(app, repo, hubo_cambios):
    agregar(repo, "Alfa", 100)
    ventana = MainWindow(repo)
    if hubo_cambios:
        ventana.stock_tab.data_changed.emit()
    ventana.close()
    assert (repo.db_path.parent / "backups").exists() is hubo_cambios
