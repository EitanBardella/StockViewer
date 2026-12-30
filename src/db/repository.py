"""Operaciones de stock. Cada escritura es una transacción atómica."""

import sqlite3
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from src.core.units import to_milli_base, validar_tipo
from src.db.database import get_connection, get_default_db_path, init_db

DIAS_POR_VENCER = 30
FILTROS_LOTES = ("TODOS", "ACTIVO", "POR_VENCER", "VENCIDO", "AGOTADO")
TIPOS_MOVIMIENTO = ("INGRESO", "GASTO", "AJUSTE", "ANULACION")


class RepositorioError(ValueError):
    """Error de validación o de regla de negocio."""


class NoEncontradoError(RepositorioError):
    pass


class StockInsuficienteError(RepositorioError):
    pass


class AnulacionError(RepositorioError):
    pass


def _fecha_iso(valor: date | str) -> str:
    """Normaliza una fecha (`date` o 'AAAA-MM-DD') a texto ISO."""
    texto = valor.isoformat() if isinstance(valor, date) else str(valor).strip()
    try:
        normalizada = date.fromisoformat(texto).isoformat()
    except ValueError:
        normalizada = None
    if normalizada != texto:
        raise RepositorioError(f"Fecha no válida: {valor!r} (formato esperado AAAA-MM-DD).")
    return texto


def normalizar(texto: str) -> str:
    """Minúsculas y sin acentos, para que 'acido' encuentre 'Ácido'."""
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _estado_guardado(stock: int, fecha_vencimiento: str) -> str:
    if stock == 0:
        return "AGOTADO"
    return "VENCIDO" if fecha_vencimiento < date.today().isoformat() else "ACTIVO"


class StockRepository:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_default_db_path()
        init_db(self.db_path)

    @contextmanager
    def _conexion(self) -> Iterator[sqlite3.Connection]:
        conn = get_connection(self.db_path)
        try:
            conn.create_function("normalizar", 1, normalizar, deterministic=True)
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _transaccion(self) -> Iterator[sqlite3.Connection]:
        with self._conexion() as conn:
            # IMMEDIATE toma el bloqueo de escritura antes de leer el stock.
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def _consultar(self, sql: str, parametros: tuple | list = ()) -> list[dict]:
        with self._conexion() as conn:
            return [dict(fila) for fila in conn.execute(sql, parametros)]

    # -- Productos -----------------------------------------------------------

    def crear_producto(
        self, nombre_comercial: str, nombre_tecnico: str, tipo_unidad: str, notas: str = ""
    ) -> int:
        with self._transaccion() as conn:
            return self._insertar_producto(
                conn, nombre_comercial, nombre_tecnico, tipo_unidad, notas
            )

    def crear_producto_con_lote(
        self,
        nombre_comercial: str,
        nombre_tecnico: str,
        tipo_unidad: str,
        fecha_elaboracion: date | str,
        fecha_vencimiento: date | str,
        cantidad: float | str,
        unidad: str,
        notas_producto: str = "",
        notas_lote: str = "",
    ) -> int:
        """Crea producto, primer lote e ingreso en una transacción. Devuelve el id del lote."""
        with self._transaccion() as conn:
            producto_id = self._insertar_producto(
                conn, nombre_comercial, nombre_tecnico, tipo_unidad, notas_producto
            )
            return self._insertar_lote(
                conn,
                producto_id,
                fecha_elaboracion,
                fecha_vencimiento,
                cantidad,
                unidad,
                notas_lote,
            )

    def listar_productos(self, busqueda: str = "") -> list[dict]:
        return self._consultar(
            """
            SELECT * FROM productos
            WHERE instr(normalizar(nombre_comercial), normalizar(:q)) > 0
               OR instr(normalizar(nombre_tecnico), normalizar(:q)) > 0
               OR :q = ''
            ORDER BY normalizar(nombre_comercial), id
            """,
            {"q": busqueda.strip()},
        )

    # -- Lotes ---------------------------------------------------------------

    def crear_lote(
        self,
        producto_id: int,
        fecha_elaboracion: date | str,
        fecha_vencimiento: date | str,
        cantidad: float | str,
        unidad: str,
        notas: str = "",
        *,
        fecha_ingreso: date | str | None = None,
    ) -> int:
        """Crea el lote y su movimiento de INGRESO (fecha de hoy si no se indica)."""
        with self._transaccion() as conn:
            return self._insertar_lote(
                conn,
                producto_id,
                fecha_elaboracion,
                fecha_vencimiento,
                cantidad,
                unidad,
                notas,
                fecha_ingreso,
            )

    def listar_lotes(
        self, busqueda: str = "", filtro: str = "TODOS", hoy: date | str | None = None
    ) -> list[dict]:
        """Lotes con su estado vigente a `hoy`, ordenados por vencimiento.

        Un lote vence al día siguiente de su fecha de vencimiento.
        """
        if filtro not in FILTROS_LOTES:
            raise RepositorioError(f"Filtro desconocido: {filtro!r}")
        dia = date.fromisoformat(_fecha_iso(hoy if hoy is not None else date.today()))
        limite = dia + timedelta(days=DIAS_POR_VENCER)
        return self._consultar(
            """
            SELECT * FROM (
                SELECT l.id, l.producto_id, p.nombre_comercial, p.nombre_tecnico,
                       p.tipo_unidad, l.fecha_elaboracion, l.fecha_vencimiento,
                       l.cantidad_inicial, l.stock_actual, l.notas,
                       CASE
                           WHEN l.stock_actual = 0 THEN 'AGOTADO'
                           WHEN l.fecha_vencimiento < :hoy THEN 'VENCIDO'
                           WHEN l.fecha_vencimiento <= :limite THEN 'POR_VENCER'
                           ELSE 'ACTIVO'
                       END AS estado
                FROM lotes l JOIN productos p ON p.id = l.producto_id
                WHERE instr(normalizar(p.nombre_comercial), normalizar(:q)) > 0
                   OR instr(normalizar(p.nombre_tecnico), normalizar(:q)) > 0
                   OR :q = ''
            )
            WHERE :filtro = 'TODOS' OR estado = :filtro
            ORDER BY fecha_vencimiento, id
            """,
            {
                "q": busqueda.strip(),
                "filtro": filtro,
                "hoy": dia.isoformat(),
                "limite": limite.isoformat(),
            },
        )

    # -- Movimientos ---------------------------------------------------------

    def registrar_gasto(
        self,
        lote_id: int,
        fecha: date | str,
        cantidad: float | str,
        unidad: str,
        notas: str = "",
    ) -> int:
        """Descuenta stock. Los lotes vencidos se permiten: la interfaz pide confirmación."""
        with self._transaccion() as conn:
            return self._gastar(conn, lote_id, fecha, cantidad, unidad, notas)

    def registrar_gastos(self, gastos: list[dict]) -> list[int]:
        """Registra varios gastos en una transacción: se guardan todos o ninguno.

        Cada gasto tiene las claves `lote_id`, `fecha`, `cantidad`, `unidad` y `notas`.
        """
        with self._transaccion() as conn:
            ids = []
            for numero, gasto in enumerate(gastos, start=1):
                try:
                    ids.append(self._gastar(conn, **gasto))
                except ValueError as error:
                    raise type(error)(f"Fila {numero}: {error}") from error
            return ids

    def anular_movimiento(self, movimiento_id: int, fecha: date | str, notas: str = "") -> int:
        """Crea un movimiento ANULACION que revierte el original."""
        dia = _fecha_iso(fecha)
        with self._transaccion() as conn:
            original = conn.execute(
                "SELECT * FROM movimientos WHERE id = ?", (movimiento_id,)
            ).fetchone()
            if original is None:
                raise NoEncontradoError(f"No existe el movimiento {movimiento_id}.")
            if original["tipo"] == "ANULACION":
                raise AnulacionError("Una anulación no se puede anular.")
            anulado = conn.execute(
                "SELECT 1 FROM movimientos WHERE anula_a_id = ?", (movimiento_id,)
            ).fetchone()
            if anulado:
                raise AnulacionError("El movimiento ya fue anulado.")

            lote = self._obtener_lote(conn, original["lote_id"])
            nuevo_stock = lote["stock_actual"] - original["cantidad"]
            if nuevo_stock < 0:
                raise AnulacionError(
                    "No se puede anular: el stock quedaría negativo."
                    " Anule antes los gastos del lote."
                )
            anulacion_id = self._insertar_movimiento(
                conn,
                lote["id"],
                "ANULACION",
                dia,
                -original["cantidad"],
                notas,
                anula_a_id=movimiento_id,
            )
            self._actualizar_stock(conn, lote, nuevo_stock)
            return anulacion_id

    def listar_movimientos(
        self,
        fecha_desde: date | str | None = None,
        fecha_hasta: date | str | None = None,
        producto_id: int | None = None,
        tipo: str | None = None,
    ) -> list[dict]:
        """Historial, del más reciente al más antiguo. Las fechas límite se incluyen."""
        condiciones: list[str] = []
        parametros: list = []
        if fecha_desde is not None:
            condiciones.append("m.fecha >= ?")
            parametros.append(_fecha_iso(fecha_desde))
        if fecha_hasta is not None:
            condiciones.append("m.fecha <= ?")
            parametros.append(_fecha_iso(fecha_hasta))
        if producto_id is not None:
            condiciones.append("l.producto_id = ?")
            parametros.append(producto_id)
        if tipo is not None:
            if tipo not in TIPOS_MOVIMIENTO:
                raise RepositorioError(f"Tipo de movimiento desconocido: {tipo!r}")
            condiciones.append("m.tipo = ?")
            parametros.append(tipo)
        where = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""

        filas = self._consultar(
            f"""
            SELECT m.id, m.lote_id, m.tipo, m.fecha, m.cantidad, m.anula_a_id, m.notas,
                   m.creado_en, l.producto_id, l.fecha_vencimiento,
                   p.nombre_comercial, p.nombre_tecnico, p.tipo_unidad,
                   EXISTS (SELECT 1 FROM movimientos a WHERE a.anula_a_id = m.id) AS anulado
            FROM movimientos m
            JOIN lotes l ON l.id = m.lote_id
            JOIN productos p ON p.id = l.producto_id
            {where}
            ORDER BY m.fecha DESC, m.id DESC
            """,
            parametros,
        )
        for fila in filas:
            fila["anulado"] = bool(fila["anulado"])
        return filas

    # -- Auxiliares (se usan dentro de una transacción) ----------------------

    @staticmethod
    def _insertar_producto(
        conn: sqlite3.Connection,
        nombre_comercial: str,
        nombre_tecnico: str,
        tipo_unidad: str,
        notas: str,
    ) -> int:
        comercial, tecnico = nombre_comercial.strip(), nombre_tecnico.strip()
        if not comercial or not tecnico:
            raise RepositorioError("El nombre comercial y el nombre técnico son obligatorios.")
        tipo = validar_tipo(tipo_unidad)
        return conn.execute(
            "INSERT INTO productos (nombre_comercial, nombre_tecnico, tipo_unidad, notas)"
            " VALUES (?, ?, ?, ?)",
            (comercial, tecnico, tipo.value, notas),
        ).lastrowid

    def _insertar_lote(
        self,
        conn: sqlite3.Connection,
        producto_id: int,
        fecha_elaboracion: date | str,
        fecha_vencimiento: date | str,
        cantidad: float | str,
        unidad: str,
        notas: str,
        fecha_ingreso: date | str | None = None,
    ) -> int:
        elaboracion = _fecha_iso(fecha_elaboracion)
        vencimiento = _fecha_iso(fecha_vencimiento)
        if vencimiento < elaboracion:
            raise RepositorioError("El vencimiento no puede ser anterior a la elaboración.")
        ingreso = _fecha_iso(fecha_ingreso if fecha_ingreso is not None else date.today())

        producto = conn.execute(
            "SELECT tipo_unidad FROM productos WHERE id = ?", (producto_id,)
        ).fetchone()
        if producto is None:
            raise NoEncontradoError(f"No existe el producto {producto_id}.")
        milli = to_milli_base(cantidad, unidad, producto["tipo_unidad"])
        lote_id = conn.execute(
            "INSERT INTO lotes (producto_id, fecha_elaboracion, fecha_vencimiento,"
            " cantidad_inicial, stock_actual, estado, notas) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                producto_id,
                elaboracion,
                vencimiento,
                milli,
                milli,
                _estado_guardado(milli, vencimiento),
                notas,
            ),
        ).lastrowid
        self._insertar_movimiento(conn, lote_id, "INGRESO", ingreso, milli)
        return lote_id

    def _gastar(
        self,
        conn: sqlite3.Connection,
        lote_id: int,
        fecha: date | str,
        cantidad: float | str,
        unidad: str,
        notas: str = "",
    ) -> int:
        dia = _fecha_iso(fecha)
        lote = self._obtener_lote(conn, lote_id)
        milli = to_milli_base(cantidad, unidad, lote["tipo_unidad"])
        if milli > lote["stock_actual"]:
            raise StockInsuficienteError("La cantidad supera el stock disponible del lote.")
        movimiento_id = self._insertar_movimiento(conn, lote_id, "GASTO", dia, -milli, notas)
        self._actualizar_stock(conn, lote, lote["stock_actual"] - milli)
        return movimiento_id

    @staticmethod
    def _obtener_lote(conn: sqlite3.Connection, lote_id: int) -> sqlite3.Row:
        lote = conn.execute(
            "SELECT l.*, p.tipo_unidad FROM lotes l"
            " JOIN productos p ON p.id = l.producto_id WHERE l.id = ?",
            (lote_id,),
        ).fetchone()
        if lote is None:
            raise NoEncontradoError(f"No existe el lote {lote_id}.")
        return lote

    @staticmethod
    def _insertar_movimiento(
        conn: sqlite3.Connection,
        lote_id: int,
        tipo: str,
        fecha: str,
        cantidad: int,
        notas: str = "",
        anula_a_id: int | None = None,
    ) -> int:
        return conn.execute(
            "INSERT INTO movimientos (lote_id, tipo, fecha, cantidad, anula_a_id, notas)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (lote_id, tipo, fecha, cantidad, anula_a_id, notas),
        ).lastrowid

    @staticmethod
    def _actualizar_stock(conn: sqlite3.Connection, lote: sqlite3.Row, stock: int) -> None:
        conn.execute(
            "UPDATE lotes SET stock_actual = ?, estado = ? WHERE id = ?",
            (stock, _estado_guardado(stock, lote["fecha_vencimiento"]), lote["id"]),
        )
