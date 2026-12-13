"""Sugerencias y resolución de direcciones vía Photon (OpenStreetMap).

La BD solo guarda texto (`bodega.direccion`). Las coordenadas viven aquí
y en el frontend para vista previa / mapa dinámico.
"""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.parse
import urllib.request

from app.schemas.ubicacion import SugerenciaDireccion, Ubicacion

logger = logging.getLogger("bodega_ti")

_PHOTON_URL = "https://photon.komoot.io/api/"
_BIAS_LAT = "-33.4489"
_BIAS_LON = "-70.6693"
_USER_AGENT = "BodegaTI/1.0 (sugerencias de direccion de bodega)"


def _etiqueta_photon(props: dict) -> str:
    via = " ".join(
        part for part in (props.get("housenumber"), props.get("street") or props.get("name")) if part
    ).strip()
    partes = [
        via,
        props.get("district"),
        props.get("city") or props.get("town") or props.get("village"),
        props.get("county"),
        props.get("state"),
        props.get("country"),
    ]
    vistos: set[str] = set()
    ordenadas: list[str] = []
    for parte in partes:
        if not parte:
            continue
        clave = str(parte).strip()
        if not clave or clave.lower() in vistos:
            continue
        vistos.add(clave.lower())
        ordenadas.append(clave)
    return ", ".join(ordenadas)


def _coords_de_feature(feature: dict) -> tuple[float, float] | None:
    geom = feature.get("geometry") or {}
    coords = geom.get("coordinates")
    if not coords or len(coords) < 2:
        return None
    lon, lat = float(coords[0]), float(coords[1])
    return lat, lon


def _feature_a_sugerencia(feature: dict) -> SugerenciaDireccion | None:
    props = feature.get("properties") or {}
    etiqueta = _etiqueta_photon(props)
    if not etiqueta:
        return None
    coords = _coords_de_feature(feature)
    if coords is None:
        return SugerenciaDireccion(etiqueta=etiqueta)
    lat, lon = coords
    return SugerenciaDireccion(etiqueta=etiqueta, latitud=lat, longitud=lon)


def _fetch_photon(query: str, *, limit: int = 6) -> list[dict]:
    params = urllib.parse.urlencode(
        {
            "q": query,
            "limit": str(limit),
            "lat": _BIAS_LAT,
            "lon": _BIAS_LON,
        }
    )
    request = urllib.request.Request(
        f"{_PHOTON_URL}?{params}",
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=6) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return list(payload.get("features") or [])


def _buscar_photon(query: str) -> list[SugerenciaDireccion]:
    sugerencias: list[SugerenciaDireccion] = []
    vistos: set[str] = set()
    for feature in _fetch_photon(query):
        sugerencia = _feature_a_sugerencia(feature)
        if sugerencia is None:
            continue
        clave = sugerencia.etiqueta.lower()
        if clave in vistos:
            continue
        vistos.add(clave)
        sugerencias.append(sugerencia)
    return sugerencias


def _resolver_photon(query: str) -> Ubicacion | None:
    for feature in _fetch_photon(query, limit=1):
        coords = _coords_de_feature(feature)
        if coords is None:
            continue
        lat, lon = coords
        return Ubicacion(etiqueta=query.strip(), latitud=lat, longitud=lon)
    return None


async def sugerir_direcciones(query: str) -> list[SugerenciaDireccion]:
    texto = query.strip()
    if len(texto) < 3:
        return []
    try:
        return await asyncio.to_thread(_buscar_photon, texto)
    except Exception:
        logger.warning("No se pudieron obtener sugerencias de dirección.", exc_info=True)
        return []


async def resolver_direccion(query: str) -> Ubicacion | None:
    texto = query.strip()
    if len(texto) < 3:
        return None
    try:
        return await asyncio.to_thread(_resolver_photon, texto)
    except Exception:
        logger.warning("No se pudo resolver la dirección.", exc_info=True)
        return None
