"""Andamiaje de la suite.

**Estas pruebas corren contra la base de verdad**, no contra una de mentira.
Es una decisión, no una comodidad: casi todas las reglas de BodegaTI viven
en el `WHERE` de una escritura —índices parciales, `NOT EXISTS`, CTE con
banderas—, y una base falsa o un doble en Python no las ejecutaría. La prueba
comprobaría el andamio en vez del sistema.

**Nada de lo que escriben sobrevive.** Cada test recibe una conexión con una
transacción ya abierta que se revierte al terminar, pase lo que pase. La
fixture `conexion` es de ámbito «function»: dos tests nunca se ven entre sí.

Un test que necesite provocar un error de Postgres —una violación de unicidad,
por ejemplo— debe abrir su propio `savepoint`: en Postgres un error aborta la
transacción entera, y sin punto de retorno se lleva por delante lo que venga
después. Para eso está la fixture `savepoint`.
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import asyncpg
import pytest
import pytest_asyncio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.schemas.usuario import UsuarioEnSesion  # noqa: E402

ESQUEMA = settings.DB_SCHEMA


@pytest_asyncio.fixture
async def conexion() -> AsyncIterator[asyncpg.Connection]:
    """Una conexión con transacción abierta que SIEMPRE se revierte.

    No se usa el pool de la app a propósito: el pool lo levanta el ciclo de
    vida de FastAPI, que aquí no corre. Una conexión suelta deja claro además
    que la transacción es de esta prueba y de nadie más.
    """
    conn = await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=settings.DB_NAME,
        user=settings.DB_USER,
        password=settings.DB_PASSWORD,
    )
    tr = conn.transaction()
    await tr.start()
    try:
        yield conn
    finally:
        await tr.rollback()
        await conn.close()


@pytest.fixture
def savepoint(conexion: asyncpg.Connection) -> Callable[[], object]:
    """Punto de retorno dentro de la transacción de la prueba.

    Postgres aborta la transacción entera ante un error, así que todo lo que
    espere una `UniqueViolationError` tiene que ocurrir dentro de uno:

        async with savepoint():
            with pytest.raises(asyncpg.UniqueViolationError):
                ...
    """

    @asynccontextmanager
    async def _abrir() -> AsyncIterator[None]:
        sp = conexion.transaction()
        await sp.start()
        try:
            yield
        finally:
            await sp.rollback()

    return _abrir


@pytest_asyncio.fixture
async def agencias(conexion: asyncpg.Connection) -> list[str]:
    """Las agencias que hay, en orden estable. Al menos una siempre existe."""
    filas = await conexion.fetch(
        f"SELECT uuid FROM {ESQUEMA}.agencia ORDER BY nombre"
    )
    uuids = [str(f["uuid"]) for f in filas]
    assert uuids, "la base no tiene ni una agencia; el seed no se aplicó"
    return uuids


@pytest_asyncio.fixture
async def agencia(agencias: list[str]) -> str:
    """La agencia con la que se trabaja por defecto."""
    return agencias[0]


@pytest_asyncio.fixture
async def otra_agencia(agencias: list[str]) -> str | None:
    """Una agencia distinta, o None si la base solo tiene una.

    Las pruebas que cruzan agencias se saltan solas cuando esto es None, en vez
    de fallar por un dato que no depende del código.
    """
    return agencias[1] if len(agencias) > 1 else None


@pytest_asyncio.fixture
async def sesion_admin(
    conexion: asyncpg.Connection, agencia: str
) -> UsuarioEnSesion:
    """Un administrador de verdad de la base, para llamar a los endpoints.

    Se toma uno existente en vez de inventarlo: `assert_agencia_propia` y
    `assert_gestion_lider` deciden por la agencia del que pide, y un admin
    inventado con una agencia que no existe daría permisos que no son.
    """
    fila = await conexion.fetchrow(
        f"""
        SELECT u.uuid, u.nombre, u.correo, ro.codigo,
               ro.nombre AS rol_nombre, u.agencia_uuid
        FROM {ESQUEMA}.usuario u
        JOIN {ESQUEMA}.rol ro ON ro.uuid = u.rol_uuid
        WHERE ro.codigo = 'admin'
        ORDER BY u.correo
        LIMIT 1
        """
    )
    assert fila is not None, "la base no tiene ningún usuario con rol admin"
    return UsuarioEnSesion(
        uuid=str(fila["uuid"]),
        nombre=fila["nombre"],
        correo=fila["correo"],
        rol=fila["codigo"],
        rol_nombre=fila["rol_nombre"],
        agencia_uuid=str(fila["agencia_uuid"]) if fila["agencia_uuid"] else agencia,
    )


@pytest_asyncio.fixture
async def censo(conexion: asyncpg.Connection) -> dict[str, int]:
    """Cuántas filas hay antes de la prueba, para comprobar que no quedan restos.

    Se mide DENTRO de la transacción, así que solo delata escrituras hechas
    fuera de ella —que sería el fallo grave: tocar la base del usuario—.
    """
    tablas = ("lider", "cuadrilla", "persona", "asignacion", "solicitud", "usuario")
    return {
        t: await conexion.fetchval(f"SELECT COUNT(*) FROM {ESQUEMA}.{t}")
        for t in tablas
    }
