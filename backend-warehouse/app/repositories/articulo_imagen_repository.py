"""La foto de cada artículo, ya comprimida por el navegador."""

import asyncpg

from app.repositories.base import BaseRepository


def url_imagen(articulo_uuid: object, version: str | None) -> str | None:
    """La versión cambia con el contenido, así que cada URL se puede cachear."""
    if not version:
        return None
    return f"/api/v1/articulos/{articulo_uuid}/imagen?v={version[:12]}"


class ArticuloImagenRepository(BaseRepository):
    async def obtener(self, articulo_uuid: str) -> asyncpg.Record | None:
        return await self.conn.fetchrow(
            f"""
            SELECT a.agencia_uuid, img.contenido
            FROM {self.SCHEMA}.articulo_imagen img
            JOIN {self.SCHEMA}.articulo a ON a.uuid = img.articulo_uuid
            WHERE img.articulo_uuid = $1
            """,
            articulo_uuid,
        )

    async def guardar(self, articulo_uuid: str, contenido: bytes) -> str:
        """Crea o reemplaza la foto. Devuelve su versión."""
        return await self.conn.fetchval(
            f"""
            INSERT INTO {self.SCHEMA}.articulo_imagen (articulo_uuid, contenido)
            VALUES ($1, $2)
            ON CONFLICT (articulo_uuid) DO UPDATE SET contenido = EXCLUDED.contenido
            RETURNING version
            """,
            articulo_uuid,
            contenido,
        )

    async def quitar(self, articulo_uuid: str) -> None:
        await self.conn.execute(
            f"DELETE FROM {self.SCHEMA}.articulo_imagen WHERE articulo_uuid = $1",
            articulo_uuid,
        )
