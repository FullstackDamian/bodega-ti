import json

from app.repositories.base import BaseRepository
from app.schemas.categoria_arbol import CategoriaArbolResponse


def _parse_json_column(value) -> list[dict]:
    if value is None:
        return []
    if isinstance(value, str):
        return json.loads(value)
    return value


class StatusRepository(BaseRepository):
    async def obtener_arbol_por_agencia(
        self, agencia_uuid: str
    ) -> CategoriaArbolResponse | None:
        row = await self.conn.fetchrow(
            f"""
            WITH categorias_por_agencia AS (
                SELECT
                    a.uuid_agency AS agencia_uuid,
                    json_agg(
                        json_build_object(
                            'categoria', cat.categoria,
                            'categoria_uuid', cat.categoria_uuid,
                            'sub_categoria', cat.sub_categorias
                        )
                        ORDER BY cat.categoria
                    ) AS categorias
                FROM central.agency_configuration a
                JOIN (
                    SELECT
                        c.nombre AS categoria,
                        c.uuid AS categoria_uuid,
                        c.agencia_uuid,
                        json_agg(
                            json_build_object(
                                'sub_categoria', sc.nombre,
                                'subcategoria_uuid', sc.uuid
                            )
                            ORDER BY sc.nombre
                        ) FILTER (WHERE sc.uuid IS NOT NULL) AS sub_categorias
                    FROM {self.SCHEMA}.categoria c
                    LEFT JOIN {self.SCHEMA}.subcategoria sc ON sc.categoria_uuid = c.uuid
                    GROUP BY c.nombre, c.uuid, c.agencia_uuid
                ) cat ON cat.agencia_uuid = a.uuid_agency
                GROUP BY a.uuid_agency
            ),
            bodegas_por_agencia AS (
                SELECT
                    agencia_uuid,
                    json_agg(
                        json_build_object('bodegas', nombre, 'bodega_uuid', uuid)
                        ORDER BY nombre
                    ) AS bodegas
                FROM {self.SCHEMA}.bodega
                WHERE activa IS TRUE
                GROUP BY agencia_uuid
            )
            SELECT
                COALESCE(bpa.bodegas, '[]'::json) AS bodegas,
                cpa.categorias AS categorias_bodegas
            FROM categorias_por_agencia cpa
            LEFT JOIN bodegas_por_agencia bpa ON bpa.agencia_uuid = cpa.agencia_uuid
            WHERE cpa.agencia_uuid = $1
            """,
            agencia_uuid,
        )
        if row is None:
            return None
        return CategoriaArbolResponse(
            bodegas=_parse_json_column(row["bodegas"]),
            categorias_bodegas=_parse_json_column(row["categorias_bodegas"]),
        )
