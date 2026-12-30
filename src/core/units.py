"""Unidades de medida y conversiones.

Las cantidades se guardan como enteros en milésimas de la unidad base (cm3 o g).
Las conversiones usan `Decimal` para no introducir errores de redondeo.
"""

import re
from decimal import Decimal
from enum import StrEnum


class TipoUnidad(StrEnum):
    VOLUMEN = "VOLUMEN"
    MASA = "MASA"


class UnidadError(ValueError):
    """Unidad, tipo de unidad o cantidad no válidos."""


# Milésimas de unidad base que equivalen a 1 de cada unidad.
FACTORES: dict[TipoUnidad, dict[str, int]] = {
    TipoUnidad.VOLUMEN: {"L": 1_000_000, "cm3": 1_000},
    TipoUnidad.MASA: {"kg": 1_000_000, "g": 1_000},
}

SIMBOLOS = {"L": "L", "cm3": "cm³", "kg": "kg", "g": "g"}

_MAX_ENTERO_SQLITE = 2**63 - 1
# Margen para el ruido binario de un float (p. ej. 0.1 + 0.2).
_TOLERANCIA_FLOAT = Decimal("0.000001")
# Un solo separador decimal (coma o punto); no se admiten separadores de miles.
_PATRON_NUMERO = re.compile(r"-?(\d+([.,]\d*)?|[.,]\d+)")


def validar_tipo(tipo_unidad: str) -> TipoUnidad:
    try:
        return TipoUnidad(tipo_unidad)
    except ValueError:
        raise UnidadError(f"Tipo de unidad desconocido: {tipo_unidad!r}") from None


def _factor(unidad: str, tipo_unidad: str) -> int:
    tipo = validar_tipo(tipo_unidad)
    try:
        return FACTORES[tipo][unidad]
    except KeyError:
        validas = ", ".join(FACTORES[tipo])
        raise UnidadError(
            f"La unidad {unidad!r} no corresponde a {tipo.value}. Unidades válidas: {validas}."
        ) from None


def _a_decimal(cantidad: float | str) -> Decimal:
    if isinstance(cantidad, str):
        texto = cantidad.strip()
        if not _PATRON_NUMERO.fullmatch(texto):
            raise UnidadError(f"Cantidad no válida: {cantidad!r}")
        return Decimal(texto.replace(",", "."))
    if isinstance(cantidad, bool) or not isinstance(cantidad, (int, float)):
        raise UnidadError(f"Cantidad no válida: {cantidad!r}")
    numero = Decimal(str(cantidad))
    if not numero.is_finite():
        raise UnidadError(f"Cantidad no válida: {cantidad!r}")
    return numero


def to_milli_base(
    cantidad: float | str,
    unidad: str,
    tipo_unidad: str,
    *,
    permitir_cero: bool = False,
) -> int:
    """Convierte una cantidad ingresada a milésimas de la unidad base."""
    factor = _factor(unidad, tipo_unidad)
    numero = _a_decimal(cantidad)
    if numero < 0:
        raise UnidadError("La cantidad no puede ser negativa.")

    milli = numero * factor
    entero = milli.to_integral_value()
    if milli != entero:
        es_ruido = isinstance(cantidad, float) and abs(milli - entero) < _TOLERANCIA_FLOAT
        if not es_ruido:
            raise UnidadError(
                f"{cantidad} {unidad} tiene más precisión que la admitida (milésima de cm3 o de g)."
            )
    if entero == 0 and not permitir_cero:
        raise UnidadError("La cantidad debe ser mayor que cero.")
    if entero > _MAX_ENTERO_SQLITE:
        raise UnidadError("La cantidad es demasiado grande.")
    return int(entero)


def from_milli_base(valor: int, unidad: str, tipo_unidad: str) -> float:
    """Convierte milésimas de unidad base a la unidad pedida (solo para mostrar)."""
    return valor / _factor(unidad, tipo_unidad)


def format_numero(valor_milli: int, unidad: str, tipo_unidad: str) -> str:
    """El valor expresado en `unidad`, sin ceros sobrantes y con coma decimal."""
    numero = format(Decimal(valor_milli) / _factor(unidad, tipo_unidad), "f")
    if "." in numero:
        numero = numero.rstrip("0").rstrip(".")
    return numero.replace(".", ",")


def format_stock(valor_milli: int, tipo_unidad: str) -> str:
    """Texto legible: `1,5 L`, `250 cm³`, `2 kg`, `0,5 g`."""
    tipo = validar_tipo(tipo_unidad)
    grande, chica, simbolo_chico = (
        ("L", "cm3", "cm³") if tipo is TipoUnidad.VOLUMEN else ("kg", "g", "g")
    )
    if abs(valor_milli) >= FACTORES[tipo][grande]:
        unidad, simbolo = grande, grande
    else:
        unidad, simbolo = chica, simbolo_chico

    return f"{format_numero(valor_milli, unidad, tipo)} {simbolo}"


def con_equivalencia(valor_milli: int, tipo_unidad: str) -> str:
    """`1,5 L (1500 cm³)` o `250 cm³ (0,25 L)`: primero la unidad más legible."""
    grande, chica = FACTORES[TipoUnidad(tipo_unidad)]
    if abs(valor_milli) < FACTORES[TipoUnidad(tipo_unidad)][grande]:
        grande, chica = chica, grande
    principal, secundaria = (
        f"{format_numero(valor_milli, u, tipo_unidad)} {SIMBOLOS[u]}" for u in (grande, chica)
    )
    return f"{principal} ({secundaria})"
