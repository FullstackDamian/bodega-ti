from app.repositories.base import BaseRepository
from app.schemas.agencia import AgenciaResponse


class AgenciaRepository(BaseRepository):
    async def listar(self) -> list[AgenciaResponse]:
        rows = await self.conn.fetch(
            f"SELECT uuid, nombre, codigo, activa FROM {self.SCHEMA}.agencia ORDER BY nombre"
        )
        return [AgenciaResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, agencia_uuid: str) -> AgenciaResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT uuid, nombre, codigo, activa FROM {self.SCHEMA}.agencia WHERE uuid = $1",
            agencia_uuid,
        )
        return AgenciaResponse(**self._to_dict(row)) if row else None

    async def crear(self, nombre: str, codigo: str, activa: bool) -> AgenciaResponse:
        row = await self.conn.fetchrow(
            f"""
            INSERT INTO {self.SCHEMA}.agencia (nombre, codigo, activa)
            VALUES ($1, $2, $3)
            RETURNING uuid, nombre, codigo, activa
            """,
            nombre,
            codigo,
            activa,
        )
        return AgenciaResponse(**self._to_dict(row))

    async def actualizar(
        self, agencia_uuid: str, nombre: str, codigo: str, activa: bool
    ) -> AgenciaResponse | None:
        row = await self.conn.fetchrow(
            f"""
            UPDATE {self.SCHEMA}.agencia
            SET nombre = $2, codigo = $3, activa = $4
            WHERE uuid = $1
            RETURNING uuid, nombre, codigo, activa
            """,
            agencia_uuid,
            nombre,
            codigo,
            activa,
        )
        return AgenciaResponse(**self._to_dict(row)) if row else None
