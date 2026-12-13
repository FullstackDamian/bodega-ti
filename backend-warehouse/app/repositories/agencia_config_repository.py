from app.repositories.base import BaseRepository
from app.schemas.agencia_config import AgenciaConfigResponse, config_defaults


class AgenciaConfigRepository(BaseRepository):
    _COLS = (
        "agencia_uuid, plazo_maximo_dias, alerta_vencimiento_dias, "
        "max_equipos_por_solicitud, notificar_confirmacion_mail"
    )

    async def obtener_por_agencia(self, agencia_uuid: str) -> AgenciaConfigResponse:
        row = await self.conn.fetchrow(
            f"""
            SELECT {self._COLS}
            FROM {self.SCHEMA}.agencia_config
            WHERE agencia_uuid = $1
            """,
            agencia_uuid,
        )
        if row is None:
            return config_defaults(agencia_uuid)
        return AgenciaConfigResponse(**self._to_dict(row))

    async def upsert(
        self,
        agencia_uuid: str,
        plazo_maximo_dias: int,
        alerta_vencimiento_dias: int,
        max_equipos_por_solicitud: int,
        notificar_confirmacion_mail: bool,
    ) -> AgenciaConfigResponse:
        row = await self.conn.fetchrow(
            f"""
            INSERT INTO {self.SCHEMA}.agencia_config (
                agencia_uuid,
                plazo_maximo_dias,
                alerta_vencimiento_dias,
                max_equipos_por_solicitud,
                notificar_confirmacion_mail
            )
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (agencia_uuid) DO UPDATE SET
                plazo_maximo_dias = EXCLUDED.plazo_maximo_dias,
                alerta_vencimiento_dias = EXCLUDED.alerta_vencimiento_dias,
                max_equipos_por_solicitud = EXCLUDED.max_equipos_por_solicitud,
                notificar_confirmacion_mail = EXCLUDED.notificar_confirmacion_mail,
                actualizado_en = now()
            RETURNING {self._COLS}
            """,
            agencia_uuid,
            plazo_maximo_dias,
            alerta_vencimiento_dias,
            max_equipos_por_solicitud,
            notificar_confirmacion_mail,
        )
        return AgenciaConfigResponse(**self._to_dict(row))
