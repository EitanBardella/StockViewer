import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pytest

from src.core.backup import create_backup
from src.core.units import UnidadError
from src.db.database import get_connection, get_default_db_path, init_db
from src.db.repository import (
    AnulacionError,
    NoEncontradoError,
    RepositorioError,
    StockInsuficienteError,
    StockRepository,
)
from src.services.respaldo import respaldo_automatico

HOY = date(2026, 6, 15)


@pytest.fixture
def repo(tmp_path):
    return StockRepository(tmp_path / "datos" / "stock.db")


@pytest.fixture
def producto(repo):
    return repo.crear_producto("Ácido Limpiador", "Ácido cítrico 10%", "VOLUMEN")


def nuevo_lote(repo, producto_id, cantidad="1", unidad="L", vencimiento="2027-01-01"):
    return repo.crear_lote(
        producto_id, "2026-01-01", vencimiento, cantidad, unidad, fecha_ingreso="2026-01-02"
    )


def lote(repo, lote_id):
    return next(x for x in repo.listar_lotes(hoy=HOY) if x["id"] == lote_id)


# -- Base de datos ------------------------------------------------------------


def test_ruta_por_defecto(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert get_default_db_path() == tmp_path / "MuestraStock" / "stock_muestras.db"


def test_conexion_configurada(tmp_path):
    ruta = tmp_path / "nueva" / "carpeta" / "stock.db"
    init_db(ruta)
    init_db(ruta)  # repetible
    with closing(get_connection(ruta)) as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.row_factory is sqlite3.Row


@pytest.mark.parametrize("sql", ["DELETE FROM movimientos", "UPDATE movimientos SET cantidad = 1"])
def test_historial_inmutable(repo, producto, sql):
    nuevo_lote(repo, producto)
    with closing(get_connection(repo.db_path)) as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


# -- Productos y lotes --------------------------------------------------------


def test_crear_y_buscar_producto(repo, producto):
    repo.crear_producto("Talco", "Silicato de magnesio", "MASA")
    assert [p["id"] for p in repo.listar_productos("acido")] == [producto]
    assert [p["id"] for p in repo.listar_productos("CÍTRICO")] == [producto]
    # Los comodines de SQL se buscan como texto literal.
    assert [p["id"] for p in repo.listar_productos("%")] == [producto]
    assert repo.listar_productos("_") == []
    assert len(repo.listar_productos()) == 2


@pytest.mark.parametrize(
    ("comercial", "tecnico", "tipo"),
    [("", "x", "MASA"), ("x", "  ", "MASA"), ("x", "y", "OTRO")],
)
def test_producto_invalido(repo, comercial, tecnico, tipo):
    with pytest.raises(ValueError):
        repo.crear_producto(comercial, tecnico, tipo)


def test_crear_lote_registra_ingreso(repo, producto):
    lote_id = nuevo_lote(repo, producto)
    datos = lote(repo, lote_id)
    assert datos["stock_actual"] == datos["cantidad_inicial"] == 1_000_000
    assert datos["nombre_comercial"] == "Ácido Limpiador"
    assert datos["tipo_unidad"] == "VOLUMEN"

    (ingreso,) = repo.listar_movimientos()
    assert (ingreso["tipo"], ingreso["cantidad"], ingreso["fecha"]) == (
        "INGRESO",
        1_000_000,
        "2026-01-02",
    )
    assert ingreso["anulado"] is False


@pytest.mark.parametrize(
    ("elaboracion", "vencimiento", "cantidad", "unidad"),
    [
        ("2026-05-01", "2026-04-01", "1", "L"),
        ("01/05/2026", "2027-01-01", "1", "L"),
        ("2026-02-30", "2027-01-01", "1", "L"),
        ("2026-01-01", "2027-01-01", "0", "L"),
        ("2026-01-01", "2027-01-01", "1", "kg"),
    ],
)
def test_lote_invalido_no_deja_restos(repo, producto, elaboracion, vencimiento, cantidad, unidad):
    with pytest.raises(ValueError):
        repo.crear_lote(producto, elaboracion, vencimiento, cantidad, unidad)
    assert repo.listar_lotes() == []
    assert repo.listar_movimientos() == []


def test_lote_de_producto_inexistente(repo):
    with pytest.raises(NoEncontradoError):
        nuevo_lote(repo, 999)


def test_estados_y_filtros(repo, producto):
    vencido = nuevo_lote(repo, producto, vencimiento="2026-06-14")
    vence_hoy = nuevo_lote(repo, producto, vencimiento="2026-06-15")
    en_30 = nuevo_lote(repo, producto, vencimiento="2026-07-15")
    en_31 = nuevo_lote(repo, producto, vencimiento="2026-07-16")
    agotado = nuevo_lote(repo, producto, vencimiento="2026-06-01")
    repo.registrar_gasto(agotado, HOY, "1", "L")

    def ids(filtro):
        return [x["id"] for x in repo.listar_lotes(filtro=filtro, hoy=HOY)]

    assert ids("VENCIDO") == [vencido]
    assert ids("POR_VENCER") == [vence_hoy, en_30]
    assert ids("ACTIVO") == [en_31]
    assert ids("AGOTADO") == [agotado]
    assert len(ids("TODOS")) == 5
    assert repo.listar_lotes(busqueda="inexistente", hoy=HOY) == []
    with pytest.raises(RepositorioError):
        ids("OTRO")


def test_producto_con_lote_es_atomico(repo):
    datos = ("Talco", "Silicato", "MASA", "2026-01-01", "2027-01-01")
    with pytest.raises(UnidadError):
        repo.crear_producto_con_lote(*datos, "1", "L")
    assert repo.listar_productos() == []

    lote_id = repo.crear_producto_con_lote(*datos, "2", "kg")
    assert lote(repo, lote_id)["stock_actual"] == 2_000_000
    assert len(repo.listar_movimientos()) == 1


# -- Gastos -------------------------------------------------------------------


def test_gasto_normal(repo, producto):
    lote_id = nuevo_lote(repo, producto)
    repo.registrar_gasto(lote_id, HOY, "250", "cm3", "ensayo")
    assert lote(repo, lote_id)["stock_actual"] == 750_000
    gasto = repo.listar_movimientos(tipo="GASTO")[0]
    assert (gasto["cantidad"], gasto["notas"]) == (-250_000, "ensayo")


@pytest.mark.parametrize(
    ("inicial", "unidad_inicial", "gasto", "unidad", "veces"),
    [("999,999", "cm3", "333,333", "cm3", 3), ("0,75", "L", "0,25", "L", 3)],
)
def test_sin_errores_de_redondeo(repo, producto, inicial, unidad_inicial, gasto, unidad, veces):
    lote_id = nuevo_lote(repo, producto, inicial, unidad_inicial)
    for _ in range(veces):
        repo.registrar_gasto(lote_id, HOY, gasto, unidad)
    datos = lote(repo, lote_id)
    assert (datos["stock_actual"], datos["estado"]) == (0, "AGOTADO")


def test_gasto_insuficiente_no_cambia_nada(repo, producto):
    lote_id = nuevo_lote(repo, producto)
    with pytest.raises(StockInsuficienteError):
        repo.registrar_gasto(lote_id, HOY, "1000,001", "cm3")
    assert lote(repo, lote_id)["stock_actual"] == 1_000_000
    assert len(repo.listar_movimientos()) == 1


def test_gasto_con_unidad_de_otro_tipo(repo, producto):
    lote_id = nuevo_lote(repo, producto)
    with pytest.raises(UnidadError):
        repo.registrar_gasto(lote_id, HOY, "1", "g")


def test_gasto_sobre_lote_inexistente(repo):
    with pytest.raises(NoEncontradoError):
        repo.registrar_gasto(999, HOY, "1", "L")


def test_gasto_sobre_lote_vencido(repo, producto):
    lote_id = nuevo_lote(repo, producto, vencimiento="2026-02-01")
    repo.registrar_gasto(lote_id, HOY, "0,4", "L")
    datos = lote(repo, lote_id)
    assert (datos["stock_actual"], datos["estado"]) == (600_000, "VENCIDO")


# -- Anulaciones --------------------------------------------------------------


def test_anular_gasto(repo, producto):
    lote_id = nuevo_lote(repo, producto)
    gasto = repo.registrar_gasto(lote_id, HOY, "1", "L")
    anulacion = repo.anular_movimiento(gasto, HOY, "error de carga")

    datos = lote(repo, lote_id)
    assert (datos["stock_actual"], datos["estado"]) == (1_000_000, "ACTIVO")

    movimientos = {m["id"]: m for m in repo.listar_movimientos()}
    assert len(movimientos) == 3  # no se borra nada
    assert movimientos[gasto]["anulado"] is True
    assert movimientos[anulacion]["anula_a_id"] == gasto
    assert movimientos[anulacion]["cantidad"] == 1_000_000


def test_no_se_anula_dos_veces(repo, producto):
    lote_id = nuevo_lote(repo, producto)
    gasto = repo.registrar_gasto(lote_id, HOY, "100", "cm3")
    anulacion = repo.anular_movimiento(gasto, HOY)
    with pytest.raises(AnulacionError, match="ya fue anulado"):
        repo.anular_movimiento(gasto, HOY)
    with pytest.raises(AnulacionError):
        repo.anular_movimiento(anulacion, HOY)
    assert lote(repo, lote_id)["stock_actual"] == 1_000_000


def test_anular_ingreso_exige_anular_antes_los_gastos(repo, producto):
    lote_id = nuevo_lote(repo, producto)
    gasto = repo.registrar_gasto(lote_id, HOY, "100", "cm3")
    ingreso = repo.listar_movimientos(tipo="INGRESO")[0]["id"]
    with pytest.raises(AnulacionError, match="negativo"):
        repo.anular_movimiento(ingreso, HOY)

    repo.anular_movimiento(gasto, HOY)
    repo.anular_movimiento(ingreso, HOY)
    assert lote(repo, lote_id)["stock_actual"] == 0


def test_anular_inexistente(repo):
    with pytest.raises(NoEncontradoError):
        repo.anular_movimiento(999, HOY)


def test_filtros_de_movimientos(repo, producto):
    otro = repo.crear_producto("Talco", "Silicato de magnesio", "MASA")
    lote_id = nuevo_lote(repo, producto)
    nuevo_lote(repo, otro, "1", "kg")
    repo.registrar_gasto(lote_id, "2026-03-10", "1", "cm3")

    assert [m["fecha"] for m in repo.listar_movimientos()] == [
        "2026-03-10",
        "2026-01-02",
        "2026-01-02",
    ]
    assert len(repo.listar_movimientos(producto_id=otro)) == 1
    assert len(repo.listar_movimientos(fecha_desde="2026-03-10")) == 1
    assert len(repo.listar_movimientos(fecha_hasta="2026-01-02")) == 2
    assert len(repo.listar_movimientos(tipo="GASTO", producto_id=producto)) == 1
    with pytest.raises(RepositorioError):
        repo.listar_movimientos(tipo="OTRO")


# -- Backups ------------------------------------------------------------------


def test_backup_contiene_los_datos(repo, producto):
    # Una conexión abierta mantiene los cambios en el archivo -wal.
    with closing(get_connection(repo.db_path)) as abierta:
        abierta.execute("SELECT 1 FROM productos").fetchall()
        nuevo_lote(repo, producto)
        copia = create_backup(repo.db_path)

    assert copia.parent == repo.db_path.parent / "backups"
    with closing(sqlite3.connect(copia)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT stock_actual FROM lotes").fetchone()[0] == 1_000_000
    assert [p.name for p in copia.parent.iterdir()] == [copia.name]


def test_backup_uno_por_dia_se_actualiza(repo, producto):
    primera = create_backup(repo.db_path, today=HOY)
    nuevo_lote(repo, producto)
    segunda = create_backup(repo.db_path, today=HOY)

    assert primera == segunda
    assert segunda.name == "stock_2026-06-15.db"
    assert [p.name for p in segunda.parent.iterdir()] == [segunda.name]
    with closing(sqlite3.connect(segunda)) as conn:
        assert conn.execute("SELECT count(*) FROM lotes").fetchone()[0] == 1


def test_backup_conserva_los_ultimos_30_dias_de_uso(repo, tmp_path):
    carpeta = tmp_path / "copias"
    carpeta.mkdir()
    ajeno = carpeta / "stock_manual.db"
    ajeno.write_bytes(b"")

    creados = [
        create_backup(repo.db_path, carpeta, today=HOY + timedelta(days=i)) for i in range(32)
    ]
    assert sorted(carpeta.iterdir()) == sorted([*creados[-30:], ajeno])

    # Tras meses sin usar el programa no se borra todo lo anterior.
    create_backup(repo.db_path, carpeta, today=HOY + timedelta(days=200))
    assert len(list(carpeta.iterdir())) == 31


def test_backup_fallido_no_pisa_la_copia_del_dia(repo):
    copia = create_backup(repo.db_path, today=HOY)
    contenido = copia.read_bytes()
    repo.db_path.write_bytes(b"esto no es una base" * 100)
    for extra in ("-wal", "-shm"):
        repo.db_path.with_name(repo.db_path.name + extra).unlink(missing_ok=True)

    with pytest.raises(sqlite3.Error):
        create_backup(repo.db_path, today=HOY)
    assert copia.read_bytes() == contenido
    assert [p.name for p in copia.parent.iterdir()] == [copia.name]


def test_respaldo_automatico(repo, producto):
    carpeta = repo.db_path.parent / "backups"
    assert respaldo_automatico(repo) is None
    assert not carpeta.exists()  # sin movimientos no se copia

    nuevo_lote(repo, producto)
    assert respaldo_automatico(repo) is None
    assert len(list(carpeta.iterdir())) == 1


def test_respaldo_automatico_informa_el_error(repo, producto):
    nuevo_lote(repo, producto)
    (repo.db_path.parent / "backups").write_text("ocupa el lugar de la carpeta")
    assert "No se pudo" in respaldo_automatico(repo)


def test_backup_de_base_inexistente(tmp_path):
    with pytest.raises(FileNotFoundError):
        create_backup(tmp_path / "no_existe.db")
    assert not (tmp_path / "no_existe.db").exists()
