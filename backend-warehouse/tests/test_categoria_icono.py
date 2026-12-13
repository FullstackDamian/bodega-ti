"""El icono propio de una categoría: qué se acepta y qué queda en disco."""

from __future__ import annotations

import base64
import struct
from uuid import uuid4

import pytest

from app.core.exceptions import AppError
from app.services import categoria_icono_storage as iconos


def _png(ancho: int = 128, alto: int = 128, relleno: bytes = b"") -> str:
    """Solo la cabecera, que es lo que se comprueba."""
    datos = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", ancho, alto) + relleno
    return "data:image/png;base64," + base64.b64encode(datos).decode()


@pytest.fixture(autouse=True)
def carpeta(tmp_path, monkeypatch):
    monkeypatch.setattr(iconos, "images_root", lambda: tmp_path)
    return tmp_path


def test_guardar_cambiar_y_quitar(carpeta):
    uuid = str(uuid4())
    assert iconos.ruta_publica(uuid) is None
    primera = iconos.guardar(uuid, _png())
    assert iconos.ruta_publica(uuid) == primera
    assert (carpeta / primera.removeprefix("images/")).is_file()

    segunda = iconos.guardar(uuid, _png(relleno=b"otro"))
    assert segunda != primera, "si la ruta no cambia, el navegador enseña el viejo"
    assert len(list(carpeta.rglob("*.png"))) == 1

    iconos.quitar(uuid)
    assert iconos.ruta_publica(uuid) is None


@pytest.mark.parametrize(
    "imagen",
    [
        "data:image/svg+xml;base64,PHN2Zy8+",
        "data:image/png;base64,PHN2Zy8+",
        "data:image/png;base64,no-es-base64",
        _png(ancho=4000),
        _png(alto=0),
        _png(relleno=b"x" * 110_000),
    ],
    ids=["svg", "png-falso", "ilegible", "enorme", "sin-alto", "pesado"],
)
def test_lo_que_no_es_un_png_pequeno_no_se_guarda(carpeta, imagen):
    uuid = str(uuid4())
    with pytest.raises(AppError):
        iconos.guardar(uuid, imagen)
    assert iconos.ruta_publica(uuid) is None


def test_no_se_puede_escribir_fuera_de_su_carpeta():
    with pytest.raises(ValueError):
        iconos.guardar("../../fuera", _png())
