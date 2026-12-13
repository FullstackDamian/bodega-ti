from app.repositories.base import BaseRepository
from app.schemas.estado import EstadoResponse

_SELECT = "uuid_estado AS uuid, estado, codigo, color, texto_color"


class EstadoRepository(BaseRepository):
    async def listar(self) -> list[EstadoResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT {_SELECT}
            FROM {self.SCHEMA}.estado
            ORDER BY estado
            """
        )
        return [EstadoResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, estado_uuid: str) -> EstadoResponse | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT {_SELECT}
            FROM {self.SCHEMA}.estado
            WHERE uuid_estado = $1
            """,
            estado_uuid,
        )
        return EstadoResponse(**self._to_dict(row)) if row else None

    async def obtener_por_codigo(self, codigo: str) -> EstadoResponse | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT {_SELECT}
            FROM {self.SCHEMA}.estado
            WHERE codigo = $1
            """,
            codigo,
        )
        return EstadoResponse(**self._to_dict(row)) if row else None
