from app.repositories.base import BaseRepository
from app.schemas.permiso import PermisoResponse


class PermisoRepository(BaseRepository):
    async def listar(self) -> list[PermisoResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT uuid, codigo, descripcion
            FROM {self.SCHEMA}.permiso
            ORDER BY codigo
            """
        )
        return [PermisoResponse(**self._to_dict(r)) for r in rows]

    async def listar_codigos_por_rol(self, rol_uuid: str) -> list[str]:
        rows = await self.conn.fetch(
            f"""
            SELECT p.codigo
            FROM {self.SCHEMA}.rol_permiso rp
            JOIN {self.SCHEMA}.permiso p ON p.uuid = rp.permiso_uuid
            WHERE rp.rol_uuid = $1
            ORDER BY p.codigo
            """,
            rol_uuid,
        )
        return [str(r["codigo"]) for r in rows]

    async def uuids_por_codigos(self, codigos: list[str]) -> list[str]:
        if not codigos:
            return []
        rows = await self.conn.fetch(
            f"""
            SELECT uuid
            FROM {self.SCHEMA}.permiso
            WHERE codigo = ANY($1::varchar[])
            """,
            codigos,
        )
        return [str(r["uuid"]) for r in rows]
