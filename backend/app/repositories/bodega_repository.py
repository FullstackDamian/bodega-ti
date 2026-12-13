from app.repositories.base import BaseRepository
from app.schemas.bodega import BodegaResponse


class BodegaRepository(BaseRepository):
    async def listar(self, agencia_uuid: str | None = None) -> list[BodegaResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT uuid, nombre, agencia_uuid, activa, direccion
            FROM {self.SCHEMA}.bodega
            WHERE ($1::uuid IS NULL OR agencia_uuid = $1::uuid)
            ORDER BY nombre
            """,
            agencia_uuid,
        )
        return [BodegaResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, bodega_uuid: str) -> BodegaResponse | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT uuid, nombre, agencia_uuid, activa, direccion
            FROM {self.SCHEMA}.bodega
            WHERE uuid = $1
            """,
            bodega_uuid,
        )
        return BodegaResponse(**self._to_dict(row)) if row else None

    async def crear(
        self,
        nombre: str,
        agencia_uuid: str,
        activa: bool = True,
        direccion: str | None = None,
    ) -> BodegaResponse:
        row = await self.conn.fetchrow(
            f"""
            INSERT INTO {self.SCHEMA}.bodega (nombre, agencia_uuid, activa, direccion)
            VALUES ($1, $2, $3, $4)
            RETURNING uuid, nombre, agencia_uuid, activa, direccion
            """,
            nombre,
            agencia_uuid,
            activa,
            direccion,
        )
        return BodegaResponse(**self._to_dict(row))

    async def actualizar(
        self,
        bodega_uuid: str,
        nombre: str,
        agencia_uuid: str,
        activa: bool,
        direccion: str | None = None,
    ) -> BodegaResponse | None:
        row = await self.conn.fetchrow(
            f"""
            UPDATE {self.SCHEMA}.bodega
            SET nombre = $2, agencia_uuid = $3, activa = $4, direccion = $5
            WHERE uuid = $1
            RETURNING uuid, nombre, agencia_uuid, activa, direccion
            """,
            bodega_uuid,
            nombre,
            agencia_uuid,
            activa,
            direccion,
        )
        return BodegaResponse(**self._to_dict(row)) if row else None
