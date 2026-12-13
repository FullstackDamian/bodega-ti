"""El icono propio de una categoría es un trazo, y nada más que un trazo."""

from __future__ import annotations

import asyncpg
import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.repositories.categoria_repository import CategoriaRepository
from app.schemas.categoria import CategoriaCreate, CategoriaIconoUpdate

TRAZO = "M1 1L23 1 23 23.5 1 23ZM5 5L5 9 9 9Z"

NO_VALIDOS = {
    "html": 'M1 1Z"/><script>alert(1)</script>',
    "imagen": "data:image/png;base64,iVBORw0KGgo=",
    "direccion": "https://example.com/icono.svg",
    "sin-cerrar": "M1 1L2 2",
    "salto-de-linea": "M1 1L2 2Z\n",
    "vacio": "",
    "enorme": "M" + "1 " * 4000 + "Z",
}


async def test_se_crea_se_cambia_y_se_quita(conexion, agencia):
    repo = CategoriaRepository(conexion)
    creada = await repo.crear("Categoría de prueba", agencia, TRAZO)
    assert creada.icono == TRAZO
    assert (await repo.cambiar_icono(creada.uuid, "M0 0L9 9 0 9Z")).icono == "M0 0L9 9 0 9Z"
    lista = {c.uuid: c.icono for c in await repo.listar(agencia_uuid=agencia)}
    assert lista[creada.uuid] == "M0 0L9 9 0 9Z"
    assert (await repo.cambiar_icono(creada.uuid, None)).icono is None
    assert (await repo.obtener_por_uuid(creada.uuid)).icono is None


async def test_el_icono_es_opcional(conexion, agencia):
    assert (await CategoriaRepository(conexion).crear("Sin icono", agencia)).icono is None


@pytest.mark.parametrize("icono", NO_VALIDOS.values(), ids=NO_VALIDOS.keys())
async def test_ni_la_api_ni_la_base_aceptan_otra_cosa(conexion, agencia, savepoint, icono):
    with pytest.raises(ValidationError):
        CategoriaIconoUpdate(icono=icono)
    with pytest.raises(ValidationError):
        CategoriaCreate(nombre="X", agencia_uuid=agencia, icono=icono)
    # Y si alguien escribe sin pasar por la API, lo para la propia tabla.
    async with savepoint():
        with pytest.raises(asyncpg.CheckViolationError):
            await conexion.execute(
                f"INSERT INTO {settings.DB_SCHEMA}.categoria (nombre, agencia_uuid, icono) "
                "VALUES ('X', $1, $2)",
                agencia,
                icono,
            )
