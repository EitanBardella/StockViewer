"""Exportación del stock y los movimientos a Excel."""

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from src.core.etiquetas import ETIQUETAS_ESTADO, ETIQUETAS_TIPO, ETIQUETAS_UNIDAD
from src.core.units import con_equivalencia, format_stock
from src.db.repository import StockRepository

COLUMNAS_STOCK = (
    "Nombre Comercial",
    "Nombre Técnico",
    "Tipo Unidad",
    "Elaboración",
    "Vencimiento",
    "Estado",
    "Stock Actual",
    "Notas",
)
COLUMNAS_MOVIMIENTOS = (
    "Fecha",
    "Nombre Comercial",
    "Nombre Técnico",
    "Vto Lote",
    "Tipo",
    "Cantidad",
    "Estado Anulación",
    "Notas",
)
FORMATO_FECHA = "DD/MM/YYYY"
ANCHO_MAXIMO = 50


def _filas_stock(repo: StockRepository) -> list[list]:
    return [
        [
            lote["nombre_comercial"],
            lote["nombre_tecnico"],
            ETIQUETAS_UNIDAD[lote["tipo_unidad"]],
            date.fromisoformat(lote["fecha_elaboracion"]),
            date.fromisoformat(lote["fecha_vencimiento"]),
            ETIQUETAS_ESTADO[lote["estado"]],
            format_stock(lote["stock_actual"], lote["tipo_unidad"]),
            lote["notas"],
        ]
        for lote in repo.listar_lotes()
    ]


def _estado_anulacion(movimiento: dict) -> str:
    if movimiento["tipo"] == "ANULACION":
        return "Compensa a otro"
    return "Anulado" if movimiento["anulado"] else "Vigente"


def _filas_movimientos(repo: StockRepository) -> list[list]:
    filas = []
    for m in repo.listar_movimientos():
        signo = "+" if m["cantidad"] > 0 else "−"
        filas.append(
            [
                date.fromisoformat(m["fecha"]),
                m["nombre_comercial"],
                m["nombre_tecnico"],
                date.fromisoformat(m["fecha_vencimiento"]),
                ETIQUETAS_TIPO[m["tipo"]],
                signo + con_equivalencia(abs(m["cantidad"]), m["tipo_unidad"]),
                _estado_anulacion(m),
                m["notas"],
            ]
        )
    return filas


def _llenar_hoja(hoja: Worksheet, columnas: tuple[str, ...], filas: list[list]) -> None:
    hoja.append(columnas)
    for fila in filas:
        hoja.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in fila])

    for fila in hoja.iter_rows(min_row=2):
        for celda in fila:
            celda.alignment = Alignment(vertical="top", wrap_text=True)
            if isinstance(celda.value, date):
                celda.number_format = FORMATO_FECHA
            elif isinstance(celda.value, str):
                # Un texto que empieza con "=" no debe interpretarse como fórmula.
                celda.data_type = "s"

    for celda in hoja[1]:
        celda.font = Font(bold=True)
        celda.fill = PatternFill("solid", fgColor="DDE6F5")
        celda.alignment = Alignment(horizontal="center", vertical="center")

    for indice, titulo in enumerate(columnas, start=1):
        largos = [len(titulo)]
        for fila in filas:
            valor = fila[indice - 1]
            largos.append(10 if isinstance(valor, date) else len(str(valor)))
        # El margen deja lugar para el botón de filtro.
        ancho = min(max(largos) + 4, ANCHO_MAXIMO)
        hoja.column_dimensions[get_column_letter(indice)].width = ancho

    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    # Impresión: apaisada, todas las columnas en el ancho y encabezado en cada página.
    hoja.print_title_rows = "1:1"
    hoja.page_setup.orientation = "landscape"
    hoja.page_setup.paperSize = hoja.PAPERSIZE_A4
    hoja.sheet_properties.pageSetUpPr.fitToPage = True
    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 0


def export_to_excel(repo: StockRepository, output_path: Path) -> Path:
    """Escribe el archivo y devuelve su ruta. Agrega `.xlsx` si falta.

    Lanza `PermissionError` si el destino está abierto en otro programa.
    """
    destino = Path(output_path)
    if destino.suffix.lower() != ".xlsx":
        destino = destino.with_name(destino.name + ".xlsx")

    libro = Workbook()
    hoja_stock = libro.active
    hoja_stock.title = "Stock actual"
    _llenar_hoja(hoja_stock, COLUMNAS_STOCK, _filas_stock(repo))
    _llenar_hoja(libro.create_sheet("Movimientos"), COLUMNAS_MOVIMIENTOS, _filas_movimientos(repo))

    # Temporal y reemplazo: un fallo no deja un Excel a medias.
    temporal = destino.with_name(destino.name + ".tmp")
    try:
        libro.save(temporal)
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)
    return destino
