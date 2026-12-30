# MuestraStock

## Propósito

Aplicación de escritorio local-first para controlar el stock de muestras: productos con nombre
comercial y técnico, lotes con fecha de elaboración y vencimiento, stock en Litros, cm3 o g,
descuento automático e historial de movimientos.

## Usuario objetivo

- Trabaja en Windows, sin conexión a internet: ninguna función puede depender de la red.
- Necesita una interfaz clara, en español, con fuentes legibles y controles grandes.

## Stack

- Python >= 3.11
- PySide6 (interfaz)
- SQLite, vía el módulo estándar `sqlite3` (datos)
- openpyxl (exportación a Excel)
- PyInstaller (empaquetado para Windows)
- Ollama local, **opcional**, para leer fotos de etiquetas (solo `localhost`; la carga manual
  funciona siempre y el usuario revisa todo antes de guardar)

## Estructura

- `main.py`: punto de entrada.
- `src/core/`: unidades y conversiones, backups.
- `src/db/`: conexión, esquema y repositorio.
- `src/services/`: exportación a Excel y copia de seguridad automática.
- `src/ui/`: ventana principal, pestañas, diálogos y estilos.
- `tests/`: pruebas con pytest.

## Reglas de arquitectura

1. Todo stock y todo movimiento se guarda como **INTEGER en milésimas de la unidad base**
   (**cm3** para VOLUMEN, **g** para MASA): 1 cm3 = 1000, 1 g = 1000, 1 L = 1_000_000,
   1 kg = 1_000_000. La conversión ocurre solo al ingresar o mostrar datos
   (`src/core/units.py`). No se usan `float` para calcular stock ni se convierte entre
   VOLUMEN y MASA.
2. **No se borran movimientos.** Las correcciones se hacen por anulación transaccional: la
   anulación y el ajuste de stock ocurren en una misma transacción.
3. La lógica de negocio (`src/core`, `src/db`) está separada de la interfaz (`src/ui`):
   `core` y `db` no importan PySide6 ni nada de `src/ui`; la interfaz no ejecuta SQL.
4. `movimientos.cantidad` tiene signo (es la variación aplicada al lote).

## Datos

- App empaquetada: base en `%LOCALAPPDATA%\MuestraStock\stock_muestras.db` y copias en
  `%LOCALAPPDATA%\MuestraStock\backups\`.
- `get_connection`, `init_db` y `StockRepository` aceptan una ruta explícita; en desarrollo y
  tests se usa siempre una, para no tocar los datos reales.
- `schema.sql` debe incluirse como archivo de datos al empaquetar con PyInstaller.

## Copias de seguridad

Una por día (`stock_muestras_AAAA-MM-DD.db`): se crea o actualiza al abrir y, si hubo cambios,
al cerrar. Se conservan las 30 más recientes. Sin movimientos no se copia. Para restaurar:
cerrar la app, borrar `stock_muestras.db-wal` y `-shm` si existen, y reemplazar
`stock_muestras.db` por la copia elegida.

## Empaquetado

```powershell
.\.venv\Scripts\pyinstaller.exe muestrastock.spec --noconfirm
```

Genera `dist\MuestraStock\`: hay que distribuir la carpeta completa, no solo el `.exe`.

## Preferencias

`config.json`, junto a la base: `excel_vivo_activo`, `excel_vivo_ruta` y `modelo_ollama`
(opcional; por defecto `qwen2.5vl:7b`). El Excel vivo se sobrescribe en cada cierre, salvo que
no haya movimientos y el archivo ya exista.

## Lotes vencidos

No se bloquea el descuento: el repositorio permite el gasto si alcanza el stock. La interfaz
marca el lote y pide confirmación. Un lote está vencido desde el día siguiente a su fecha de
vencimiento; `POR_VENCER` abarca de hoy a 30 días.

## Ejecutar

```powershell
.\.venv\Scripts\python.exe main.py
```

`tests/test_ui.py` prueba la interfaz sin pantalla (`QT_QPA_PLATFORM=offscreen`).

## Verificación

Instalación del entorno de desarrollo (una vez, requiere internet):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Antes de dar un cambio por terminado:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

Con el entorno activado equivalen a `pytest` y `ruff check .`.
