"""Gestión del pool de conexiones a Postgres (asyncpg puro, sin ORM).

Criterios:
- Un solo pool para toda la vida de la app (se crea en el lifespan de FastAPI).
- Si el pool se satura, se degrada a un 503 controlado en vez de colgar
  la petición indefinidamente.
- search_path se fija al esquema del proyecto en cada conexión nueva.
"""

import asyncio
import logging

import asyncpg
from fastapi import HTTPException

from app.core.config import settings

logger = logging.getLogger("bodega_ti")

_ACQUIRE_TIMEOUT = 5  # segundos — no dejar una request colgada esperando conexión

_pool: asyncpg.Pool | None = None


async def _set_search_path(connection: asyncpg.Connection) -> None:
    await connection.execute(f"SET search_path TO {settings.DB_SCHEMA}")


async def crear_pool() -> None:
    global _pool
    _pool = await asyncpg.create_pool(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=settings.DB_NAME,
        user=settings.DB_USER,
        password=settings.DB_PASSWORD,
        min_size=settings.DB_POOL_MIN_SIZE,
        max_size=settings.DB_POOL_MAX_SIZE,
        init=_set_search_path,
    )
    logger.info("Pool de conexiones creado (min=%s, max=%s)", settings.DB_POOL_MIN_SIZE, settings.DB_POOL_MAX_SIZE)


async def cerrar_pool() -> None:
    if _pool is not None:
        await _pool.close()
        logger.info("Pool de conexiones cerrado")


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("El pool de conexiones no se ha inicializado.")
    return _pool


async def get_connection():
    """Dependency de FastAPI: entrega una conexión, o 503 si el pool está saturado."""
    pool = get_pool()
    try:
        async with asyncio.timeout(_ACQUIRE_TIMEOUT):
            async with pool.acquire() as connection:
                yield connection
    except TimeoutError:
        logger.warning("Timeout esperando conexión disponible del pool")
        raise HTTPException(status_code=503, detail="Servicio temporalmente saturado, intenta de nuevo.")
