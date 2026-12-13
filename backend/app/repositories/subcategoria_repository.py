from app.repositories.base import BaseRepository
from app.schemas.subcategoria import SubcategoriaResponse


class SubcategoriaRepository(BaseRepository):
    async def listar(
        self,
        categoria_uuid: str | None = None,
        agencia_uuid: str | None = None,
    ) -> list[SubcategoriaResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT sc.uuid, sc.nombre, sc.categoria_uuid, c.agencia_uuid
            FROM {self.SCHEMA}.subcategoria sc
            JOIN {self.SCHEMA}.categoria c ON c.uuid = sc.categoria_uuid
            WHERE (sc.categoria_uuid = $1 OR $1 IS NULL)
              AND (c.agencia_uuid = $2 OR $2 IS NULL)
            ORDER BY sc.nombre
            """,
            categoria_uuid,
            agencia_uuid,
        )
        return [SubcategoriaResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, subcategoria_uuid: str) -> SubcategoriaResponse | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT sc.uuid, sc.nombre, sc.categoria_uuid, c.agencia_uuid
            FROM {self.SCHEMA}.subcategoria sc
            JOIN {self.SCHEMA}.categoria c ON c.uuid = sc.categoria_uuid
            WHERE sc.uuid = $1
            """,
            subcategoria_uuid,
        )
        return SubcategoriaResponse(**self._to_dict(row)) if row else None

    async def crear(
        self,
        nombre: str,
        categoria_uuid: str,
    ) -> SubcategoriaResponse:
        row = await self.conn.fetchrow(
            f"""
            WITH inserted AS (
                INSERT INTO {self.SCHEMA}.subcategoria (nombre, categoria_uuid)
                VALUES ($1, $2)
                RETURNING uuid, nombre, categoria_uuid
            )
            SELECT i.uuid, i.nombre, i.categoria_uuid, c.agencia_uuid
            FROM inserted i
            JOIN {self.SCHEMA}.categoria c ON c.uuid = i.categoria_uuid
            """,
            nombre,
            categoria_uuid,
        )
        return SubcategoriaResponse(**self._to_dict(row))
