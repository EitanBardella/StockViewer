"""Tema claro de alto contraste y colores del semáforo de vencimientos."""

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

TAMANO_FUENTE = 11
ALTO_FILA = 48

TEXTO = "#1a1a1a"
PRIMARIO = "#1d4ed8"
TEXTO_ERROR = "#b00020"
TEXTO_AVISO = "#8a4b00"
TEXTO_OK = "#14532d"

# estado: (fondo, texto)
COLORES_ESTADO = {
    "ACTIVO": ("#d4edda", "#14532d"),
    "POR_VENCER": ("#ffe08a", "#5c3b00"),
    "VENCIDO": ("#f8c4c4", "#4a0d0d"),
    "AGOTADO": ("#e2e3e5", "#41464b"),
}
ETIQUETAS_ESTADO = {
    "ACTIVO": "Activo",
    "POR_VENCER": "Por vencer",
    "VENCIDO": "Vencido",
    "AGOTADO": "Agotado",
}

# tipo de movimiento: (fondo, texto)
COLORES_TIPO = {
    "INGRESO": ("#d4edda", "#14532d"),
    "GASTO": ("#dbe7ff", "#122a66"),
    "AJUSTE": ("#eadcf8", "#3d1a5c"),
    "ANULACION": ("#e2e3e5", "#41464b"),
}
ETIQUETAS_TIPO = {
    "INGRESO": "Ingreso",
    "GASTO": "Gasto",
    "AJUSTE": "Ajuste",
    "ANULACION": "Anulación",
}

# Sin reglas sobre `QTableWidget::item`: anularían los colores del semáforo.
HOJA_DE_ESTILOS = f"""
/* Windows asigna a tablas y encabezados una fuente propia más chica. */
QTableWidget, QHeaderView {{ font-size: {TAMANO_FUENTE}pt; }}
QLineEdit, QComboBox, QDateEdit {{ padding: 6px 8px; min-height: 24px; }}
QPushButton {{ padding: 9px 18px; min-height: 22px; }}
QPushButton#primario {{
    background: {PRIMARIO}; color: white; font-weight: bold;
    border: 1px solid {PRIMARIO}; border-radius: 5px;
}}
QPushButton#primario:hover {{ background: #1e40af; }}
QPushButton#primario:disabled {{
    background: #d5d8dc; color: #6b7075; border: 1px solid #b8bdc2;
}}
QPushButton#primario:focus {{ border: 2px solid {TEXTO}; }}
QPushButton#accionFila {{ padding: 4px 12px; margin: 5px 8px; }}
QHeaderView::section {{
    background: #e9ecef; color: {TEXTO}; font-weight: bold;
    padding: 10px 8px; border: none; border-right: 1px solid #ced4da;
    border-bottom: 2px solid #adb5bd;
}}
QTableWidget {{ gridline-color: #ced4da; }}
QTabBar::tab {{ padding: 10px 24px; }}
QTabBar::tab:selected {{ font-weight: bold; }}
QGroupBox {{ font-weight: bold; margin-top: 14px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; }}
"""


def _paleta() -> QPalette:
    """Paleta clara fija, para que el modo oscuro de Windows no la altere."""
    paleta = QPalette()
    colores = {
        QPalette.ColorRole.Window: "#f6f7f9",
        QPalette.ColorRole.WindowText: TEXTO,
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#f1f3f5",
        QPalette.ColorRole.Text: TEXTO,
        QPalette.ColorRole.Button: "#eceef1",
        QPalette.ColorRole.ButtonText: TEXTO,
        QPalette.ColorRole.Highlight: PRIMARIO,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#ffffff",
        QPalette.ColorRole.ToolTipText: TEXTO,
        QPalette.ColorRole.PlaceholderText: "#5f6368",
    }
    for rol, color in colores.items():
        paleta.setColor(rol, QColor(color))
    for rol in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        paleta.setColor(QPalette.ColorGroup.Disabled, rol, QColor("#8a8f94"))
    return paleta


def aplicar_estilos(app: QApplication) -> None:
    # Calendario y menús contextuales en español.
    QLocale.setDefault(QLocale(QLocale.Language.Spanish, QLocale.Country.Argentina))
    traductor = QTranslator(app)
    carpeta = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if traductor.load("qtbase_es", carpeta):
        app.installTranslator(traductor)

    app.setStyle("Fusion")
    app.setPalette(_paleta())
    fuente = QFont("Segoe UI")
    fuente.setPointSize(TAMANO_FUENTE)
    app.setFont(fuente)
    app.setStyleSheet(HOJA_DE_ESTILOS)
