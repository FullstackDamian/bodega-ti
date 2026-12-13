from app.repositories.base import BaseRepository
from app.schemas.rol import RolResponse

_SELECT = "uuid, nombre, descripcion, codigo"


class RolRepository(BaseRepository):
    async def listar(self) -> list[RolResponse]:
        rows = await self.conn.fetch(
            f"SELECT {_SELECT} FROM {self.SCHEMA}.rol ORDER BY nombre"
        )
        return [RolResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, rol_uuid: str) -> RolResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT {_SELECT} FROM {self.SCHEMA}.rol WHERE uuid = $1",
            rol_uuid,
        )
        return RolResponse(**self._to_dict(row)) if row else None

    async def actualizar(
        self, rol_uuid: str, nombre: str, descripcion: str | None
    ) -> RolResponse | None:
        row = await self.conn.fetchrow(
            f"""
            UPDATE {self.SCHEMA}.rol SET nombre = $2, descripcion = $3
            WHERE uuid = $1
            RETURNING {_SELECT}
            """,
            rol_uuid,
            nombre,
            descripcion,
        )
        return RolResponse(**self._to_dict(row)) if row else None
