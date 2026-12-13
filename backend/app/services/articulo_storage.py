"""Fotos opcionales de artículo en public/images/articulos/<uuid>/ (sin columna BD)."""

from __future__ import annotations

import base64
import re
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import AppError
from app.services.devolucion_storage import images_root

_DATA_URL_RE = re.compile(
    r"^data:(image/(?:jpeg|jpg|png|webp|gif));base64,(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_EXT_OK = {"jpeg": "jpg", "jpg": "jpg", "png": "png", "webp": "webp", "gif": "gif"}
_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif")


def carpeta_articulo(articulo_uuid: str) -> Path:
    dest = images_root() / "articulos" / articulo_uuid
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def url_imagen_articulo(articulo_uuid: str) -> str | None:
    """URL pública si existe al menos una foto del artículo."""
    dest = images_root() / "articulos" / articulo_uuid
    if not dest.is_dir():
        return None
    for path in sorted(dest.iterdir()):
        if path.is_file() and path.suffix.lower() in _EXTS:
            # ?t=mtime evita caché 404 de ng serve tras subir la foto.
            stamp = int(path.stat().st_mtime)
            return f"/images/articulos/{articulo_uuid}/{path.name}?t={stamp}"
    return None


def guardar_imagen_articulo(articulo_uuid: str, data_url: str) -> str:
    """Guarda una foto (data URL). Reemplaza las anteriores del artículo."""
    match = _DATA_URL_RE.match((data_url or "").strip())
    if not match:
        raise AppError("La imagen del artículo no es un data URL válido (jpeg/png/webp/gif).")

    mime_sub = match.group(1).split("/", 1)[-1].lower()
    ext = _EXT_OK.get(mime_sub)
    if not ext:
        raise AppError("Formato de imagen no permitido.")

    try:
        payload = base64.b64decode(match.group(2), validate=False)
    except Exception as exc:  # noqa: BLE001
        raise AppError("No se pudo decodificar la imagen del artículo.") from exc

    if not payload:
        raise AppError("La imagen del artículo está vacía.")
    max_bytes = int(settings.UPLOAD_MAX_BYTES)
    if len(payload) > max_bytes:
        raise AppError(
            f"La imagen supera el máximo de {max_bytes // (1024 * 1024)} MB."
        )

    dest = carpeta_articulo(articulo_uuid)
    for old in dest.glob("*"):
        if old.is_file():
            old.unlink(missing_ok=True)

    nombre = f"01.{ext}"
    out = dest / nombre
    out.write_bytes(payload)
    stamp = int(out.stat().st_mtime)
    return f"/images/articulos/{articulo_uuid}/{nombre}?t={stamp}"


def eliminar_imagen_articulo(articulo_uuid: str) -> None:
    dest = images_root() / "articulos" / articulo_uuid
    if not dest.is_dir():
        return
    for old in dest.glob("*"):
        if old.is_file():
            old.unlink(missing_ok=True)
