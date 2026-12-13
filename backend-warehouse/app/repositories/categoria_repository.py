from app.repositories.base import BaseRepository
from app.schemas.categoria import CategoriaResponse
from app.services import categoria_icono_storage


class CategoriaRepository(BaseRepository):
    @staticmethod
    def _respuesta(datos: dict) -> CategoriaResponse:
        return CategoriaResponse(
            **datos, icono_url=categoria_icono_storage.ruta_publica(datos["uuid"])
        )

    async def obtener_agencia_uuid(self, categoria_uuid: str) -> str | None:
        row = await self.conn.fetchrow(
            f"SELECT agencia_uuid FROM {self.SCHEMA}.categoria WHERE uuid = $1",
            categoria_uuid,
        )
        if row is None:
            return None
        return str(row["agencia_uuid"])

    async def listar(
        self,
        unicas: bool = False,
        agencia_uuid: str | None = None,
    ) -> list[CategoriaResponse]:
        if unicas:
            rows = await self.conn.fetch(
                f"""
                SELECT DISTINCT ON (nombre) uuid, nombre
                FROM {self.SCHEMA}.categoria
                WHERE (agencia_uuid = $1 OR $1 IS NULL)
                ORDER BY nombre, uuid
                """,
                agencia_uuid,
            )
        else:
            rows = await self.conn.fetch(
                f"""
                SELECT uuid, nombre
                FROM {self.SCHEMA}.categoria
                WHERE (agencia_uuid = $1 OR $1 IS NULL)
                ORDER BY nombre
                """,
                agencia_uuid,
            )
        return [self._respuesta(self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, categoria_uuid: str) -> CategoriaResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT uuid, nombre FROM {self.SCHEMA}.categoria WHERE uuid = $1",
            categoria_uuid,
        )
        return self._respuesta(self._to_dict(row)) if row else None

    async def crear(self, nombre: str, agencia_uuid: str) -> CategoriaResponse:
        row = await self.conn.fetchrow(
            f"""
            INSERT INTO {self.SCHEMA}.categoria (nombre, agencia_uuid)
            VALUES ($1, $2)
            RETURNING uuid, nombre
            """,
            nombre,
            agencia_uuid,
        )
        return self._respuesta(self._to_dict(row))
