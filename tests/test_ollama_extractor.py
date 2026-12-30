"""Ollama se simula: estas pruebas no usan la red."""

import io
import json
import urllib.error
import urllib.request

import pytest
from PySide6.QtGui import QColor, QImage

from src.services.ollama_extractor import OllamaError, extract_label_from_image

COMPLETO = {
    "nombre_comercial": "Limpiador  Plus",
    "nombre_tecnico": "Ácido cítrico",
    "fecha_elaboracion": "2026-03-01",
    "fecha_vencimiento": "2028-03-01",
    "cantidad": 500,
    "unidad": "cm3",
}


@pytest.fixture
def foto(tmp_path):
    imagen = QImage(2400, 1200, QImage.Format.Format_RGB32)
    imagen.fill(QColor("white"))
    ruta = tmp_path / "etiqueta.png"
    assert imagen.save(str(ruta))
    return ruta


def simular(monkeypatch, responder):
    """Reemplaza la conexión HTTP; devuelve la lista de pedidos enviados."""
    pedidos: list[dict] = []

    class Abridor:
        def open(self, pedido, timeout):
            pedidos.append({"url": pedido.full_url, "cuerpo": json.loads(pedido.data)})
            return responder()

    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Abridor())
    return pedidos


def respuesta(contenido):
    texto = contenido if isinstance(contenido, str) else json.dumps(contenido)
    return lambda: io.BytesIO(json.dumps({"message": {"content": texto}}).encode())


def lanzar(error):
    def responder():
        raise error

    return responder


def test_json_valido(monkeypatch, foto):
    pedidos = simular(monkeypatch, respuesta(COMPLETO))
    datos = extract_label_from_image(foto, "otro-modelo")
    assert datos == COMPLETO | {"nombre_comercial": "Limpiador Plus"}

    (pedido,) = pedidos
    assert pedido["url"] == "http://localhost:11434/api/chat"
    assert pedido["cuerpo"]["model"] == "otro-modelo"
    assert pedido["cuerpo"]["stream"] is False
    assert pedido["cuerpo"]["messages"][0]["images"][0].startswith("/9j/")  # JPEG


def test_campos_faltantes_o_invalidos_quedan_en_nulo(monkeypatch, foto):
    simular(
        monkeypatch,
        respuesta(
            {
                "nombre_comercial": " ",
                "fecha_elaboracion": "01/03/2026",
                "fecha_vencimiento": "2028-02-30",
                "cantidad": -5,
                "unidad": "ml",
            }
        ),
    )
    assert set(extract_label_from_image(foto).values()) == {None}


@pytest.mark.parametrize(
    ("responder", "mensaje"),
    [
        (lanzar(urllib.error.URLError(ConnectionRefusedError())), "No se pudo conectar"),
        (lanzar(urllib.error.URLError(TimeoutError())), "tardó demasiado"),
        (lanzar(TimeoutError()), "tardó demasiado"),
        (
            lanzar(
                urllib.error.HTTPError(
                    "u", 404, "x", {}, io.BytesIO(b'{"error":"model \'m\' not found"}')
                )
            ),
            "ollama pull qwen2.5vl:7b",
        ),
        (lanzar(urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO(b"falla"))), "500"),
        (respuesta("no es json"), "datos legibles"),
        (respuesta("[1, 2]"), "datos legibles"),
    ],
)
def test_errores_con_mensaje_claro(monkeypatch, foto, responder, mensaje):
    simular(monkeypatch, responder)
    with pytest.raises(OllamaError, match=mensaje):
        extract_label_from_image(foto)


def test_imagen_ilegible(tmp_path):
    ruta = tmp_path / "rota.jpg"
    ruta.write_bytes(b"no soy una imagen")
    with pytest.raises(OllamaError, match="No se pudo abrir"):
        extract_label_from_image(ruta)
