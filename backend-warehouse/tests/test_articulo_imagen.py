"""La foto de un artículo: poco peso, formato conocido y solo para su agencia."""

from __future__ import annotations

import base64

import asyncpg
import pytest

from app.api.v1.endpoints import articulo as EP
from app.core.config import settings
from app.core.exceptions import AppError, RecursoNoEncontradoError
from app.repositories.articulo_imagen_repository import ArticuloImagenRepository
from app.repositories.articulo_repository import ArticuloRepository
from app.schemas.articulo import ArticuloUpdate
from app.services.articulo_imagen import MAX_BYTES, decodificar

WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x01" * 40


def data_url(contenido: bytes) -> str:
    return "data:image/webp;base64," + base64.b64encode(contenido).decode()


async def _un_articulo(conexion, agencia):
    articulos = await ArticuloRepository(conexion).listar(agencia_uuid=agencia)
    if not articulos:
        pytest.skip("La agencia no tiene artículos.")
    return articulos[0]


async def _guardar(conexion, sesion, articulo, imagen):
    datos = articulo.model_dump(include=set(ArticuloUpdate.model_fields))
    payload = ArticuloUpdate(**datos, imagen=imagen)
    return await EP.actualizar_articulo(articulo.uuid, payload, conexion, sesion)


async def test_se_pone_se_conserva_se_cambia_y_se_quita(conexion, agencia, sesion_admin):
    articulo = await _un_articulo(conexion, agencia)
    puesta = await _guardar(conexion, sesion_admin, articulo, data_url(WEBP))
    assert puesta.imagen_url

    # Editar el artículo sin tocar la foto la deja como estaba.
    igual = await _guardar(conexion, sesion_admin, articulo, None)
    assert igual.imagen_url == puesta.imagen_url

    foto = await EP.obtener_imagen_articulo(articulo.uuid, conexion, sesion_admin)
    assert (foto.body, foto.media_type) == (WEBP, "image/webp")
    assert "immutable" in foto.headers["cache-control"]

    # Otra foto es otra URL: si no, el navegador seguiría enseñando la vieja.
    otra = await _guardar(conexion, sesion_admin, articulo, data_url(JPEG))
    assert otra.imagen_url != puesta.imagen_url
    repo = ArticuloRepository(conexion)
    for lista in (
        {a.uuid: a.imagen_url for a in await repo.listar(agencia_uuid=agencia)},
        {a.articulo_uuid: a.imagen_url for a in await repo.listar_busqueda(agencia)},
    ):
        assert lista[articulo.uuid] == otra.imagen_url

    assert (await _guardar(conexion, sesion_admin, articulo, "")).imagen_url is None
    with pytest.raises(RecursoNoEncontradoError):
        await EP.obtener_imagen_articulo(articulo.uuid, conexion, sesion_admin)


async def test_otra_agencia_no_puede_verla(conexion, agencia, otra_agencia, sesion_admin):
    if otra_agencia is None:
        pytest.skip("Hace falta una segunda agencia.")
    articulo = await _un_articulo(conexion, agencia)
    await ArticuloImagenRepository(conexion).guardar(articulo.uuid, WEBP)
    ajeno = sesion_admin.model_copy(
        update={"rol": "bodeguero", "agencia_uuid": otra_agencia}
    )
    with pytest.raises(AppError) as caso:
        await EP.obtener_imagen_articulo(articulo.uuid, conexion, ajeno)
    assert caso.value.status_code == 403


@pytest.mark.parametrize(
    "contenido",
    [b"", b"<svg onload=alert(1)>", b"\x89PNG\r\n", WEBP + b"\x00" * MAX_BYTES],
    ids=["vacio", "svg", "png", "enorme"],
)
async def test_ni_la_api_ni_la_base_aceptan_otra_cosa(
    conexion, agencia, savepoint, contenido
):
    with pytest.raises(AppError):
        decodificar(data_url(contenido))
    articulo = await _un_articulo(conexion, agencia)
    async with savepoint():
        with pytest.raises(asyncpg.CheckViolationError):
            await conexion.execute(
                f"INSERT INTO {settings.DB_SCHEMA}.articulo_imagen "
                "(articulo_uuid, contenido) VALUES ($1, $2)",
                articulo.uuid,
                contenido,
            )
