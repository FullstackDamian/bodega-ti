"""Qué se acepta como foto de un artículo.

El navegador ya la manda reducida. Aquí se comprueba, porque a la API se le
puede escribir sin pasar por la pantalla.
"""

import base64
import binascii

from app.core.exceptions import AppError

# Igual que el CHECK de `articulo_imagen` y que `MAX_BYTES_FOTO` en la pantalla.
MAX_BYTES = 40_000


def tipo_de_imagen(contenido: bytes) -> str | None:
    """Se mira el contenido, no lo que diga quien lo envía."""
    if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
        return "image/webp"
    if contenido[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return None


def decodificar(data_url: str) -> bytes:
    _, _, datos = data_url.partition(";base64,")
    try:
        contenido = base64.b64decode(datos, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError("No se pudo leer la foto del artículo.") from exc
    if tipo_de_imagen(contenido) is None:
        raise AppError("La foto del artículo debe ser WebP o JPEG.")
    if len(contenido) > MAX_BYTES:
        raise AppError(f"La foto del artículo supera los {MAX_BYTES // 1000} KB.")
    return contenido
