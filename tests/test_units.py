import pytest

from src.core.units import UnidadError, format_stock, from_milli_base, to_milli_base


@pytest.mark.parametrize(
    ("cantidad", "unidad", "tipo", "esperado"),
    [
        (1, "cm3", "VOLUMEN", 1_000),
        (1, "L", "VOLUMEN", 1_000_000),
        (1, "g", "MASA", 1_000),
        (1, "kg", "MASA", 1_000_000),
        ("0,25", "L", "VOLUMEN", 250_000),
        ("0.25", "L", "VOLUMEN", 250_000),
        (" 333,333 ", "cm3", "VOLUMEN", 333_333),
        (".5", "g", "MASA", 500),
        (0.1 + 0.2, "cm3", "VOLUMEN", 300),
    ],
)
def test_to_milli_base(cantidad, unidad, tipo, esperado):
    assert to_milli_base(cantidad, unidad, tipo) == esperado


@pytest.mark.parametrize(
    "cantidad",
    ["", "abc", "-1", -0.5, 0, "0", "1.000,5", "1,2,3", "1e3", float("nan"), float("inf"), True],
)
def test_cantidades_invalidas(cantidad):
    with pytest.raises(UnidadError):
        to_milli_base(cantidad, "cm3", "VOLUMEN")


def test_cero_permitido_si_se_pide():
    assert to_milli_base("0", "g", "MASA", permitir_cero=True) == 0


@pytest.mark.parametrize("cantidad", ["0,0001", 0.0004, "1.0000001"])
def test_no_redondea_en_silencio(cantidad):
    with pytest.raises(UnidadError, match="precisión"):
        to_milli_base(cantidad, "cm3", "VOLUMEN")


@pytest.mark.parametrize(
    ("unidad", "tipo"),
    [("g", "VOLUMEN"), ("kg", "VOLUMEN"), ("L", "MASA"), ("cm3", "MASA"), ("ml", "VOLUMEN")],
)
def test_no_mezcla_volumen_y_masa(unidad, tipo):
    with pytest.raises(UnidadError):
        to_milli_base(1, unidad, tipo)
    with pytest.raises(UnidadError):
        from_milli_base(1_000, unidad, tipo)


def test_tipo_desconocido():
    with pytest.raises(UnidadError):
        to_milli_base(1, "g", "LONGITUD")


def test_from_milli_base():
    assert from_milli_base(1_500_000, "L", "VOLUMEN") == 1.5
    assert from_milli_base(1_500_000, "cm3", "VOLUMEN") == 1500
    assert from_milli_base(2_500_000, "kg", "MASA") == 2.5
    assert from_milli_base(500, "g", "MASA") == 0.5


@pytest.mark.parametrize(
    ("valor", "tipo", "esperado"),
    [
        (0, "VOLUMEN", "0 cm³"),
        (250_000, "VOLUMEN", "250 cm³"),
        (999_999, "VOLUMEN", "999,999 cm³"),
        (1_000_000, "VOLUMEN", "1 L"),
        (1_500_000, "VOLUMEN", "1,5 L"),
        (100_000_000, "VOLUMEN", "100 L"),
        (500, "MASA", "0,5 g"),
        (2_250_000, "MASA", "2,25 kg"),
        (-1_500_000, "MASA", "-1,5 kg"),
    ],
)
def test_format_stock(valor, tipo, esperado):
    assert format_stock(valor, tipo) == esperado
