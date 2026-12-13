"""Iconos propios de las categorías: un PNG pequeño por categoría, en disco.

Van con el resto de imágenes (`images/`), no en la base. Cuál tiene cada
categoría se sabe mirando su carpeta, así que no hay columna que mantener.

Solo se acepta PNG: el navegador convierte ahí cualquier formato, SVG incluido.
Guardar el SVG tal cual sería servir un fichero que puede llevar código.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import struct
from pathlib import Path
from uuid import UUID

from app.core.exceptions import AppError
from app.services.devolucion_storage import images_root

_PREFIJO = "data:image/png;base64,"
_FIRMA_PNG = b"\x89PNG\r\n\x1a\n"
_MAX_BYTES = 100 * 1024
_MAX_LADO = 256


def _carpeta(categoria_uuid: str) -> Path:
    # Pasar por UUID impide salir de la carpeta con un «../».
    return images_root() / "categorias" / str(UUID(str(categoria_uuid)))


def ruta_publica(categoria_uuid: str) -> str | None:
    """Ruta web del icono, o None si la categoría usa el de siempre."""
    carpeta = _carpeta(categoria_uuid)
    icono = next(iter(sorted(carpeta.glob("*.png"))), None) if carpeta.is_dir() else None
    return f"images/categorias/{carpeta.name}/{icono.name}" if icono else None


def guardar(categoria_uuid: str, imagen: str) -> str:
    contenido = _leer_png(imagen)
    carpeta = _carpeta(categoria_uuid)
    carpeta.mkdir(parents=True, exist_ok=True)
    # El nombre sale del contenido: al cambiar el icono cambia la dirección, y
    # el navegador no puede enseñar el anterior desde su caché.
    destino = carpeta / f"{hashlib.sha256(contenido).hexdigest()[:16]}.png"
    destino.write_bytes(contenido)
    for viejo in carpeta.glob("*.png"):
        if viejo != destino:
            viejo.unlink(missing_ok=True)
    return f"images/categorias/{carpeta.name}/{destino.name}"


def quitar(categoria_uuid: str) -> None:
    for icono in _carpeta(categoria_uuid).glob("*.png"):
        icono.unlink(missing_ok=True)


def _leer_png(imagen: str) -> bytes:
    if not imagen.startswith(_PREFIJO):
        raise AppError("El icono tiene que ser una imagen PNG.")
    try:
        contenido = base64.b64decode(imagen[len(_PREFIJO) :], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError("No se pudo leer el icono.") from exc
    if len(contenido) > _MAX_BYTES:
        raise AppError(f"El icono supera el máximo de {_MAX_BYTES // 1024} KB.")
    # Se mira el contenido, no lo que dice ser: firma y medidas de la cabecera.
    if len(contenido) < 24 or not contenido.startswith(_FIRMA_PNG):
        raise AppError("El icono tiene que ser una imagen PNG.")
    ancho, alto = struct.unpack(">II", contenido[16:24])
    if not (0 < ancho <= _MAX_LADO and 0 < alto <= _MAX_LADO):
        raise AppError(f"El icono puede medir como mucho {_MAX_LADO}×{_MAX_LADO} píxeles.")
    return contenido
