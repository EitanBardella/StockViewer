from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from src.db.repository import StockRepository
from src.services.excel_export import COLUMNAS_MOVIMIENTOS, COLUMNAS_STOCK, export_to_excel


@pytest.fixture
def repo(tmp_path):
    return StockRepository(tmp_path / "stock.db")


def filas(hoja):
    return [list(f) for f in hoja.iter_rows(min_row=2, values_only=True)]


def test_exporta_stock_movimientos_y_anulacion(repo, tmp_path):
    lote = repo.crear_producto_con_lote(
        "Ácido",
        "Cítrico",
        "VOLUMEN",
        "2026-01-01",
        "2099-03-05",
        "1,75",
        "L",
        notas_lote="=1+1",
    )
    gasto = repo.registrar_gasto(lote, date.today(), "250", "cm3", "campo\x07 norte")
    repo.anular_movimiento(gasto, date.today())

    destino = export_to_excel(repo, tmp_path / "salida")
    assert destino == tmp_path / "salida.xlsx"
    libro = load_workbook(destino)
    assert libro.sheetnames == ["Stock actual", "Movimientos"]

    stock, movimientos = libro["Stock actual"], libro["Movimientos"]
    for hoja, columnas in ((stock, COLUMNAS_STOCK), (movimientos, COLUMNAS_MOVIMIENTOS)):
        assert [c.value for c in hoja[1]] == list(columnas)
        assert all(c.font.bold for c in hoja[1])
        assert hoja.freeze_panes == "A2"
        assert hoja.auto_filter.ref == hoja.dimensions

    assert filas(stock) == [
        [
            "Ácido",
            "Cítrico",
            "Volumen",
            datetime(2026, 1, 1),
            datetime(2099, 3, 5),
            "Activo",
            "1,75 L",
            "=1+1",
        ]
    ]
    assert stock["H2"].data_type == "s"  # texto, no fórmula
    assert stock["D2"].number_format == "DD/MM/YYYY"

    datos = filas(movimientos)
    assert [(f[4], f[5], f[6]) for f in datos] == [
        ("Anulación", "+250 cm³ (0,25 L)", "Compensa a otro"),
        ("Gasto", "−250 cm³ (0,25 L)", "Anulado"),
        ("Ingreso", "+1,75 L (1750 cm³)", "Vigente"),
    ]
    assert datos[1][7] == "campo norte"


def test_exporta_base_vacia(repo, tmp_path):
    libro = load_workbook(export_to_excel(repo, tmp_path / "vacio.xlsx"))
    assert filas(libro["Stock actual"]) == filas(libro["Movimientos"]) == []


def test_destino_no_reemplazable_no_deja_temporales(repo, tmp_path):
    destino = tmp_path / "ocupado.xlsx"
    destino.mkdir()
    with pytest.raises(OSError):
        export_to_excel(repo, destino)
    assert not (tmp_path / "ocupado.xlsx.tmp").exists()
