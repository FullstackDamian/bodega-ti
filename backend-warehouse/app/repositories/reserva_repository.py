"""Repository de reserva — concurrencia y transiciones de estado de artículo."""

from datetime import UTC, datetime, timedelta

from app.core.catalogo import (
    CODIGO_DISPONIBLES,
    CODIGO_EN_USO,
    CODIGO_NO_DISPONIBLE,
    CODIGO_RESERVADO,
)
from app.core.config import settings
from app.core.exceptions import EstadoCatalogoFaltanteError
from app.repositories.base import BaseRepository


class ReservaRepository(BaseRepository):
    async def _uuid_estado(self, codigo: str) -> str:
        row = await self.conn.fetchrow(
            f"SELECT uuid_estado FROM {self.SCHEMA}.estado WHERE codigo = $1",
            codigo,
        )
        if row is None:
            raise EstadoCatalogoFaltanteError(codigo)
        return str(row["uuid_estado"])

    async def reservar_articulo(self, articulo_uuid: str, usuario_uuid: str) -> bool:
        """True si se logró reservar; False si alguien más lo tomó primero."""
        uuid_reservado = await self._uuid_estado(CODIGO_RESERVADO)
        uuid_disponibles = await self._uuid_estado(CODIGO_DISPONIBLES)

        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.articulo
            SET uuid_estado = $2::uuid
            WHERE uuid = $1
              AND uuid_estado = $3::uuid
            """,
            articulo_uuid,
            uuid_reservado,
            uuid_disponibles,
        )
        filas_afectadas = int(resultado.split()[-1])
        if filas_afectadas == 0:
            return False

        reservado_hasta = datetime.now(UTC) + timedelta(
            minutes=settings.RESERVA_DURACION_MINUTOS
        )
        await self.conn.execute(
            f"""
            INSERT INTO {self.SCHEMA}.reserva (articulo_uuid, usuario_uuid, reservado_hasta, estado)
            VALUES ($1, $2, $3, 'activa')
            """,
            articulo_uuid,
            usuario_uuid,
            reservado_hasta,
        )
        return True

    async def _cerrar_reserva_activa(self, articulo_uuid: str) -> None:
        await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.reserva SET estado = 'liberada'
            WHERE articulo_uuid = $1 AND estado = 'activa'
            """,
            articulo_uuid,
        )

    async def transicionar_estado(
        self, articulo_uuid: str, desde: str, hacia: str
    ) -> bool:
        """UPDATE condicional: solo si el artículo está en `desde` (codigos)."""
        uuid_hacia = await self._uuid_estado(hacia)
        uuid_desde = await self._uuid_estado(desde)
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.articulo
            SET uuid_estado = $2::uuid
            WHERE uuid = $1
              AND uuid_estado = $3::uuid
            """,
            articulo_uuid,
            uuid_hacia,
            uuid_desde,
        )
        return int(resultado.split()[-1]) == 1

    async def liberar_articulo(self, articulo_uuid: str) -> None:
        """Rollback de creación: vuelve a disponibles."""
        await self.transicionar_estado(
            articulo_uuid, CODIGO_RESERVADO, CODIGO_DISPONIBLES
        )
        await self._cerrar_reserva_activa(articulo_uuid)

    async def rechazar_a_no_disponible(self, articulo_uuid: str) -> bool:
        """Rechazo de línea: sale del pedido y queda fuera de catálogo pedible."""
        ok = await self.transicionar_estado(
            articulo_uuid, CODIGO_RESERVADO, CODIGO_NO_DISPONIBLE
        )
        await self._cerrar_reserva_activa(articulo_uuid)
        return ok

    async def pasar_a_en_uso(self, articulo_uuid: str) -> bool:
        return await self.transicionar_estado(
            articulo_uuid, CODIGO_RESERVADO, CODIGO_EN_USO
        )

    async def devolver_a_disponibles(self, articulo_uuid: str) -> bool:
        return await self.transicionar_estado(
            articulo_uuid, CODIGO_EN_USO, CODIGO_DISPONIBLES
        )
