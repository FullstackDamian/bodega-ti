from app.repositories.base import BaseRepository
from app.schemas.estado_inicial_articulo import EstadoInicialArticuloResponse


class EstadoInicialArticuloRepository(BaseRepository):
    async def listar(self) -> list[EstadoInicialArticuloResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT uuid_estado_inicial_articulo AS uuid,
                   estado_inicial_articulo AS nombre,
                   color,
                   texto_color
            FROM {self.SCHEMA}.estado_inicial_articulo
            ORDER BY estado_inicial_articulo
            """
        )
        return [EstadoInicialArticuloResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(
        self, estado_inicial_uuid: str
    ) -> EstadoInicialArticuloResponse | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT uuid_estado_inicial_articulo AS uuid,
                   estado_inicial_articulo AS nombre,
                   color,
                   texto_color
            FROM {self.SCHEMA}.estado_inicial_articulo
            WHERE uuid_estado_inicial_articulo = $1
            """,
            estado_inicial_uuid,
        )
        return EstadoInicialArticuloResponse(**self._to_dict(row)) if row else None
