"""Persistencia de fotos de devolución en carpeta del frontend (public/images).

No se guardan en BD: solo archivos en disco, servidos por Angular como estáticos.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import AppError

_DATA_URL_RE = re.compile(
    r"^data:(image/(?:jpeg|jpg|png|webp|gif));base64,(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_EXT_OK = {"jpeg": "jpg", "jpg": "jpg", "png": "png", "webp": "webp", "gif": "gif"}


def images_root() -> Path:
    """Raíz `.../public/images` del frontend."""
    root = Path(settings.DEVOLUCION_IMAGES_DIR)
    if not root.is_absolute():
        root = (Path.cwd() / root).resolve()
    else:
        root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def carpeta_devolucion(linea_uuid: str) -> Path:
    dest = images_root() / "devoluciones" / linea_uuid
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def listar_rutas_publicas_devolucion(linea_uuid: str) -> list[str]:
    """Rutas web bajo /images/... para las fotos existentes de la línea."""
    dest = images_root() / "devoluciones" / linea_uuid
    if not dest.is_dir():
        return []
    rutas: list[str] = []
    for path in sorted(dest.iterdir()):
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            rutas.append(f"images/devoluciones/{linea_uuid}/{path.name}")
    return rutas


def guardar_imagenes_devolucion(linea_uuid: str, imagenes: list[str]) -> list[str]:
    """Decodifica data URLs y guarda en public/images/devoluciones/<linea_uuid>/.

    Devuelve rutas públicas (sin slash inicial), p. ej. ``images/devoluciones/<uuid>/01.jpg``.
    Sin imágenes: limpia la carpeta y retorna lista vacía (evidencia opcional).
    """
    if len(imagenes) > 5:
        raise AppError("Máximo 5 imágenes por devolución.")

    dest = carpeta_devolucion(linea_uuid)

    for old in dest.glob("*"):
        if old.is_file():
            old.unlink(missing_ok=True)

    if not imagenes:
        return []

    rutas: list[str] = []
    max_bytes = int(settings.UPLOAD_MAX_BYTES)

    for i, raw in enumerate(imagenes, start=1):
        match = _DATA_URL_RE.match((raw or "").strip())
        if not match:
            raise AppError(
                f"La imagen {i} no es un data URL de imagen válido (jpeg/png/webp/gif)."
            )
        mime_sub = match.group(1).split("/", 1)[-1].lower()
        ext = _EXT_OK.get(mime_sub)
        if not ext:
            raise AppError(f"Formato de imagen no permitido en la foto {i}.")

        try:
            payload = base64.b64decode(match.group(2), validate=False)
        except Exception as exc:  # noqa: BLE001
            raise AppError(f"No se pudo decodificar la imagen {i}.") from exc

        if not payload:
            raise AppError(f"La imagen {i} está vacía.")
        if len(payload) > max_bytes:
            raise AppError(
                f"La imagen {i} supera el máximo de {max_bytes // (1024 * 1024)} MB."
            )

        nombre = f"{i:02d}.{ext}"
        (dest / nombre).write_bytes(payload)
        rutas.append(f"images/devoluciones/{linea_uuid}/{nombre}")

    return rutas
