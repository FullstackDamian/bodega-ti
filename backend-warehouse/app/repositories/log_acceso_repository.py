import asyncio
import json
import logging

from app.db.db_manager import get_pool
from app.repositories.base import BaseRepository

logger = logging.getLogger("bodega_ti")


class LogAccesoRepository(BaseRepository):
    async def registrar(
        self,
        usuario_correo: str,
        accion: str,
        detalles: dict | None = None,
    ) -> None:
        await self.conn.execute(
            f"""
            INSERT INTO {self.SCHEMA}.log_acceso (usuario_correo, accion, detalles)
            VALUES ($1, $2, $3::jsonb)
            """,
            usuario_correo,
            accion,
            json.dumps(detalles) if detalles is not None else None,
        )
    @staticmethod
    def registrar_en_background(
        usuario_correo: str,
        accion: str,
        detalles: dict | None = None,
    ) -> None:
        asyncio.create_task(
            LogAccesoRepository._persist(usuario_correo, accion, detalles)
        )

    @staticmethod
    async def _persist(
        usuario_correo: str,
        accion: str,
        detalles: dict | None,
    ) -> None:
        try:
            pool = get_pool()
            async with pool.acquire() as conn:
                await LogAccesoRepository(conn).registrar(
                    usuario_correo, accion, detalles
                )
        except Exception:
            logger.exception("No se pudo registrar log de acceso: %s", accion)
