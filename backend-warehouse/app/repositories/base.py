"""Repository base — utilidades compartidas por todos los repositorios.

_parallel_fetch ejecuta varias consultas en paralelo: una sola
conexión asyncpg no puede correr dos queries a la vez, así que si se
necesitan varias consultas independientes, se saca una conexión distinta
del pool para cada una y se corren con asyncio.gather.
"""

import asyncio
import uuid

import asyncpg

from app.core.config import settings
from app.db.db_manager import get_pool


class BaseRepository:
    SCHEMA = settings.DB_SCHEMA  # se usa para calificar tablas explícitamente en el SQL

    def __init__(self, conn: asyncpg.Connection):
        self.conn = conn

    @staticmethod
    def _to_dict(record: asyncpg.Record) -> dict:
        """Convierte un Record a dict, y cualquier UUID a string —
        asyncpg devuelve las columnas uuid como objetos uuid.UUID,
        pero nuestros schemas Pydantic esperan string."""
        return {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in dict(record).items()}

    @staticmethod
    async def _parallel_fetch(*queries_con_params: tuple[str, tuple]) -> list[list[asyncpg.Record]]:
        """Cada tupla es (query, params). Se resuelven todas en paralelo,
        cada una con su propia conexión del pool."""
        pool = get_pool()

        async def _run(query: str, params: tuple):
            async with pool.acquire() as conn:
                return await conn.fetch(query, *params)

        return await asyncio.gather(*[_run(q, p) for q, p in queries_con_params])
