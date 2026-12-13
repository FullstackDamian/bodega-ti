import json
from typing import Any

import asyncpg

from app.core.exceptions import ArticuloDuplicadoError
from app.repositories.articulo_imagen_repository import url_imagen
from app.repositories.base import BaseRepository
from app.repositories.solicitud_repository import SolicitudRepository
from app.schemas.articulo import (
    ArticuloBusquedaResponse,
    ArticuloResponse,
    uuids_de_incluidos,
)

_SELECT = (
    "a.uuid, a.codigo, a.nombre, a.numero_serie, a.subcategoria_uuid, "
    "a.bodega_uuid, a.agencia_uuid, a.uuid_estado, e.estado AS estado_nombre, "
    "a.uuid_estado_inicial_articulo, ei.estado_inicial_articulo AS estado_inicial_nombre, "
    "a.fecha_creacion, sc.nombre AS subcategoria_nombre, "
    "cat.nombre AS categoria_nombre, ag.nombre AS agencia_nombre, "
    "a.marca, a.modelo, a.anio, a.color, a.uuid_relacion, "
    "a.especificacion, a.condiciones, a.incluidos, "
    "e.codigo AS estado_codigo, e.color AS estado_color, e.texto_color AS estado_texto_color, "
    "ei.color AS estado_inicial_color, ei.texto_color AS estado_inicial_texto_color, "
    "asg.usuario_nombre AS asignado_a, asg.lider_nombre, "
    "asg.tipo_asignacion, asg.fecha_devolucion_prevista, "
    "asg.bodeguero_nombre AS aprobado_por, "
    "img.version AS imagen_version"
)

_SELECT_BUSQUEDA = (
    "v.articulo_uuid, v.codigo, v.nombre, v.numero_serie, "
    "v.marca, v.modelo, v.anio, v.anio_numero, v.color, v.fecha_creacion, "
    "v.agencia_uuid, v.agencia_nombre, v.agencia_codigo, "
    "v.bodega_uuid, v.bodega_nombre, "
    "v.categoria_uuid, v.categoria_nombre, "
    "v.subcategoria_uuid, v.subcategoria_nombre, "
    "v.uuid_estado, v.estado_nombre, v.uuid_relacion, "
    "est.codigo AS estado_codigo, "
    "est.color AS estado_color, est.texto_color AS estado_texto_color, "
    "art.uuid_estado_inicial_articulo, "
    "ei.estado_inicial_articulo AS estado_inicial_nombre, "
    "ei.color AS estado_inicial_color, ei.texto_color AS estado_inicial_texto_color, "
    "asg.usuario_nombre AS asignado_a, asg.lider_nombre, "
    "asg.tipo_asignacion, asg.fecha_devolucion_prevista, "
    "asg.bodeguero_nombre AS aprobado_por, "
    "img.version AS imagen_version"
)

# Estados de préstamo activo (asignación vigente en inventario).
_ESTADOS_ASIGNACION = (
    "'aprobada', 'entregada', 'devolucion_solicitada', "
    "'extension_solicitada', 'vencida'"
)


def _parse_incluidos(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        loaded = json.loads(value)
        return loaded if isinstance(loaded, dict) else {}
    return {}


def _raise_articulo_duplicado(exc: asyncpg.UniqueViolationError) -> None:
    constraint = exc.constraint_name or ""
    if constraint == "articulo_codigo_key":
        raise ArticuloDuplicadoError("Ya existe un artículo con ese código.")
    if constraint == "articulo_numero_serie_key":
        raise ArticuloDuplicadoError("Ya existe un artículo con ese número de serie.")
    raise ArticuloDuplicadoError()


class ArticuloRepository(BaseRepository):
    def _response_from_row(self, row: asyncpg.Record) -> ArticuloResponse:
        data = self._to_dict(row)
        data["imagen_url"] = url_imagen(data["uuid"], data.pop("imagen_version"))
        for key in ("especificacion", "condiciones", "incluidos"):
            raw = data.get(key)
            if isinstance(raw, str) and raw.strip():
                try:
                    loaded = json.loads(raw)
                    if isinstance(loaded, dict):
                        data[key] = loaded
                except json.JSONDecodeError:
                    data[key] = {}
        return ArticuloResponse(**data)

    def _joins(self) -> str:
        return f"""
            JOIN {self.SCHEMA}.estado e ON e.uuid_estado = a.uuid_estado
            LEFT JOIN {self.SCHEMA}.estado_inicial_articulo ei
                ON ei.uuid_estado_inicial_articulo = a.uuid_estado_inicial_articulo
            JOIN {self.SCHEMA}.subcategoria sc ON sc.uuid = a.subcategoria_uuid
            JOIN {self.SCHEMA}.categoria cat ON cat.uuid = sc.categoria_uuid
            JOIN {self.SCHEMA}.agencia ag ON ag.uuid = a.agencia_uuid
            LEFT JOIN {self.SCHEMA}.articulo_imagen img ON img.articulo_uuid = a.uuid
            {self._sql_lateral_asignacion("a.uuid")}
        """

    def _sql_lateral_asignacion(self, articulo_uuid_expr: str) -> str:
        """Última línea de préstamo activo → quién lo tiene / aprobó / hasta cuándo.

        `asignado_a` es el PORTADOR, no el solicitante. La custodia tiene dos
        niveles —bodega → líder (`solicitud_detalle`) → integrante
        (`asignacion`)— y el líder no tiene tabla de tenencia: se deriva de que
        ningún integrante tenga una asignación viva sobre la línea. De ahí el
        COALESCE.

        No se lee `sd.persona_uuid`, que es «para quién se pidió» y queda
        congelado en el momento del pedido: un traspaso entre integrantes
        cambia de manos el equipo sin tocarlo, así que la línea devolvería la
        intención en vez del hecho. El hecho es la asignación viva.

        Coste: la subconsulta de tenencia resuelve por `ux_asignacion_activa`
        —índice parcial sobre (solicitud_detalle_uuid) WHERE
        fecha_retorno_lider IS NULL—, que además garantiza como máximo una
        fila, así que el LIMIT 1 es determinista y no hace falta ORDER BY.
        """
        return f"""
            LEFT JOIN LATERAL (
                SELECT
                    COALESCE(viva.persona_nombre, u.nombre) AS usuario_nombre,
                    u.nombre AS lider_nombre,
                    sd.tipo_asignacion,
                    ({SolicitudRepository._sql_fecha_efectiva()})
                        AS fecha_devolucion_prevista,
                    ub.nombre AS bodeguero_nombre
                FROM {self.SCHEMA}.solicitud_detalle sd
                JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
                JOIN {self.SCHEMA}.usuario u ON u.uuid = s.usuario_uuid
                JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
                LEFT JOIN {self.SCHEMA}.usuario ub ON ub.uuid = sd.bodeguero_uuid
                LEFT JOIN LATERAL (
                    SELECT p.nombre AS persona_nombre
                    FROM {self.SCHEMA}.asignacion av
                    JOIN {self.SCHEMA}.persona p ON p.uuid = av.persona_uuid
                    WHERE av.solicitud_detalle_uuid = sd.uuid
                      AND av.fecha_retorno_lider IS NULL
                    LIMIT 1
                ) viva ON TRUE
                WHERE sd.articulo_uuid = {articulo_uuid_expr}
                  AND es.nombre IN ({_ESTADOS_ASIGNACION})
                ORDER BY COALESCE(sd.fecha_entrega, sd.fecha_evaluacion, s.fecha_solicitud) DESC
                LIMIT 1
            ) asg ON TRUE
        """

    def _select_clause(self) -> str:
        return _SELECT

    async def listar(
        self,
        subcategoria_uuid: str | None = None,
        bodega_uuid: str | None = None,
        agencia_uuid: str | None = None,
    ) -> list[ArticuloResponse]:
        conditions: list[str] = []
        params: list[str] = []

        if subcategoria_uuid:
            params.append(subcategoria_uuid)
            conditions.append(f"a.subcategoria_uuid = ${len(params)}")
        if bodega_uuid:
            params.append(bodega_uuid)
            conditions.append(f"a.bodega_uuid = ${len(params)}")
        if agencia_uuid:
            params.append(agencia_uuid)
            conditions.append(f"a.agencia_uuid = ${len(params)}")

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = await self.conn.fetch(
            f"""
            SELECT {self._select_clause()}
            FROM {self.SCHEMA}.articulo a
            {self._joins()}
            {where}
            ORDER BY a.nombre
            """,
            *params,
        )
        return [self._response_from_row(r) for r in rows]

    async def listar_busqueda(
        self,
        agencia_uuid: str | None = None,
        marca: str | None = None,
        bodega_uuid: str | None = None,
        categoria_uuid: str | None = None,
        subcategoria_uuid: str | None = None,
        uuid_estado: str | None = None,
    ) -> list[ArticuloBusquedaResponse]:
        conditions: list[str] = []
        params: list[object] = []

        if agencia_uuid:
            params.append(agencia_uuid)
            conditions.append(f"v.agencia_uuid = ${len(params)}")
        if marca:
            params.append(f"%{marca.strip()}%")
            conditions.append(f"v.marca ILIKE ${len(params)}")
        if bodega_uuid:
            params.append(bodega_uuid)
            conditions.append(f"v.bodega_uuid = ${len(params)}")
        if categoria_uuid:
            params.append(categoria_uuid)
            conditions.append(f"v.categoria_uuid = ${len(params)}")
        if subcategoria_uuid:
            params.append(subcategoria_uuid)
            conditions.append(f"v.subcategoria_uuid = ${len(params)}")
        if uuid_estado:
            params.append(uuid_estado)
            conditions.append(f"v.uuid_estado = ${len(params)}")

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = await self.conn.fetch(
            f"""
            SELECT {_SELECT_BUSQUEDA}
            FROM {self.SCHEMA}.v_articulo_busqueda v
            LEFT JOIN {self.SCHEMA}.articulo art ON art.uuid = v.articulo_uuid
            LEFT JOIN {self.SCHEMA}.estado est ON est.uuid_estado = v.uuid_estado
            LEFT JOIN {self.SCHEMA}.estado_inicial_articulo ei
                ON ei.uuid_estado_inicial_articulo = art.uuid_estado_inicial_articulo
            LEFT JOIN {self.SCHEMA}.articulo_imagen img
                ON img.articulo_uuid = v.articulo_uuid
            {self._sql_lateral_asignacion("v.articulo_uuid")}
            {where}
            ORDER BY v.marca, v.nombre
            """,
            *params,
        )
        filas = [self._to_dict(r) for r in rows]
        padres = await self._padres_por_relacion(
            [f["uuid_relacion"] for f in filas if f.get("uuid_relacion")]
        )
        respuestas: list[ArticuloBusquedaResponse] = []
        for fila in filas:
            rel = fila.get("uuid_relacion")
            padre = padres.get(rel) if rel else None
            kit_padre_uuid = None
            kit_padre_nombre = None
            if padre and padre["uuid"] != fila["articulo_uuid"]:
                kit_padre_uuid = padre["uuid"]
                kit_padre_nombre = padre["nombre"]
            imagen_url = url_imagen(fila["articulo_uuid"], fila.pop("imagen_version"))
            respuestas.append(
                ArticuloBusquedaResponse(
                    **fila,
                    kit_padre_uuid=kit_padre_uuid,
                    kit_padre_nombre=kit_padre_nombre,
                    imagen_url=imagen_url,
                )
            )
        return respuestas

    async def obtener_por_uuid(self, articulo_uuid: str) -> ArticuloResponse | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT {self._select_clause()}
            FROM {self.SCHEMA}.articulo a
            {self._joins()}
            WHERE a.uuid = $1
            """,
            articulo_uuid,
        )
        return self._response_from_row(row) if row else None

    async def generar_codigo(self, agencia_uuid: str, prefijo: str) -> str:
        """Siguiente código único por agencia: `{PREFIJO}-0001`, `{PREFIJO}-0002`, …"""
        prefix = "".join(ch for ch in (prefijo or "EQ").upper() if ch.isalnum()) or "EQ"
        row = await self.conn.fetchrow(
            f"""
            SELECT COALESCE(
                MAX(
                    CASE
                        WHEN a.codigo ~ ('^' || $1 || '-[0-9]+$')
                        THEN NULLIF(substring(a.codigo from '[0-9]+$'), '')::int
                        ELSE 0
                    END
                ),
                0
            ) + 1 AS siguiente
            FROM {self.SCHEMA}.articulo a
            WHERE a.agencia_uuid = $2
            """,
            prefix,
            agencia_uuid,
        )
        n = int(row["siguiente"]) if row and row["siguiente"] is not None else 1
        return f"{prefix}-{n:04d}"

    async def crear(
        self,
        codigo: str,
        nombre: str,
        numero_serie: str | None,
        subcategoria_uuid: str,
        bodega_uuid: str,
        agencia_uuid: str,
        uuid_estado: str,
        uuid_estado_inicial_articulo: str,
        marca: str,
        modelo: str,
        anio,
        color: str,
        especificacion: dict,
        condiciones: dict,
        incluidos: dict,
        uuid_relacion: str | None = None,
    ) -> ArticuloResponse:
        try:
            row = await self.conn.fetchrow(
                f"""
                INSERT INTO {self.SCHEMA}.articulo
                    (codigo, nombre, numero_serie, subcategoria_uuid, bodega_uuid,
                     agencia_uuid, uuid_estado, uuid_estado_inicial_articulo,
                     marca, modelo, anio, color,
                     especificacion, condiciones, incluidos, uuid_relacion)
                VALUES (
                    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12,
                    $13::jsonb, $14::jsonb, $15::jsonb, $16
                )
                RETURNING uuid
                """,
                codigo,
                nombre,
                numero_serie,
                subcategoria_uuid,
                bodega_uuid,
                agencia_uuid,
                uuid_estado,
                uuid_estado_inicial_articulo,
                marca,
                modelo,
                anio,
                color,
                json.dumps(especificacion),
                json.dumps(condiciones),
                json.dumps(incluidos),
                uuid_relacion,
            )
        except asyncpg.UniqueViolationError as exc:
            _raise_articulo_duplicado(exc)
        articulo = await self.obtener_por_uuid(str(row["uuid"]))
        assert articulo is not None
        return articulo

    async def actualizar(
        self,
        articulo_uuid: str,
        nombre: str,
        subcategoria_uuid: str,
        bodega_uuid: str,
        agencia_uuid: str,
        uuid_estado: str,
        uuid_estado_inicial_articulo: str,
        marca: str,
        modelo: str,
        anio,
        color: str,
        especificacion: dict,
        condiciones: dict,
        incluidos: dict,
    ) -> ArticuloResponse | None:
        try:
            row = await self.conn.fetchrow(
                f"""
                UPDATE {self.SCHEMA}.articulo
                SET nombre = $2, subcategoria_uuid = $3, bodega_uuid = $4,
                    agencia_uuid = $5, uuid_estado = $6,
                    uuid_estado_inicial_articulo = $7,
                    marca = $8, modelo = $9, anio = $10, color = $11,
                    especificacion = $12::jsonb, condiciones = $13::jsonb,
                    incluidos = $14::jsonb
                WHERE uuid = $1
                RETURNING uuid
                """,
                articulo_uuid,
                nombre,
                subcategoria_uuid,
                bodega_uuid,
                agencia_uuid,
                uuid_estado,
                uuid_estado_inicial_articulo,
                marca,
                modelo,
                anio,
                color,
                json.dumps(especificacion),
                json.dumps(condiciones),
                json.dumps(incluidos),
            )
        except asyncpg.UniqueViolationError as exc:
            _raise_articulo_duplicado(exc)
        return await self.obtener_por_uuid(str(row["uuid"])) if row else None

    async def listar_campos_kit(self, articulo_uuids: list[str]) -> list[dict]:
        if not articulo_uuids:
            return []
        rows = await self.conn.fetch(
            f"""
            SELECT a.uuid, a.nombre, a.agencia_uuid, a.uuid_relacion, a.incluidos,
                   e.estado AS estado_nombre, e.codigo AS estado_codigo
            FROM {self.SCHEMA}.articulo a
            JOIN {self.SCHEMA}.estado e ON e.uuid_estado = a.uuid_estado
            WHERE a.uuid = ANY($1::uuid[])
            """,
            articulo_uuids,
        )
        return [self._to_dict(r) for r in rows]

    async def listar_por_relacion(self, uuid_relacion: str) -> list[dict]:
        rows = await self.conn.fetch(
            f"""
            SELECT a.uuid, a.nombre, a.agencia_uuid, a.uuid_relacion, a.incluidos,
                   e.estado AS estado_nombre, e.codigo AS estado_codigo
            FROM {self.SCHEMA}.articulo a
            JOIN {self.SCHEMA}.estado e ON e.uuid_estado = a.uuid_estado
            WHERE a.uuid_relacion = $1
            """,
            uuid_relacion,
        )
        return [self._to_dict(r) for r in rows]

    async def set_uuid_relacion(
        self, articulo_uuid: str, uuid_relacion: str | None
    ) -> None:
        await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.articulo
            SET uuid_relacion = $2
            WHERE uuid = $1
            """,
            articulo_uuid,
            uuid_relacion,
        )

    async def set_uuid_relacion_lote(
        self, articulo_uuids: list[str], uuid_relacion: str | None
    ) -> None:
        if not articulo_uuids:
            return
        await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.articulo
            SET uuid_relacion = $2
            WHERE uuid = ANY($1::uuid[])
            """,
            articulo_uuids,
            uuid_relacion,
        )

    async def desvincular_hijos_excepto(
        self,
        uuid_relacion: str,
        padre_uuid: str,
        hijos_actuales: list[str],
    ) -> None:
        if hijos_actuales:
            await self.conn.execute(
                f"""
                UPDATE {self.SCHEMA}.articulo
                SET uuid_relacion = NULL
                WHERE uuid_relacion = $1
                  AND uuid <> $2::uuid
                  AND NOT (uuid = ANY($3::uuid[]))
                """,
                uuid_relacion,
                padre_uuid,
                hijos_actuales,
            )
            return
        await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.articulo
            SET uuid_relacion = NULL
            WHERE uuid_relacion = $1
              AND uuid <> $2::uuid
            """,
            uuid_relacion,
            padre_uuid,
        )

    async def limpiar_relacion(self, uuid_relacion: str) -> None:
        await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.articulo
            SET uuid_relacion = NULL
            WHERE uuid_relacion = $1
            """,
            uuid_relacion,
        )

    async def _padres_por_relacion(
        self, relaciones: list[str]
    ) -> dict[str, dict[str, str]]:
        unicas = list(dict.fromkeys(relaciones))
        if not unicas:
            return {}
        rows = await self.conn.fetch(
            f"""
            SELECT uuid, nombre, uuid_relacion, incluidos
            FROM {self.SCHEMA}.articulo
            WHERE uuid_relacion = ANY($1::uuid[])
            """,
            unicas,
        )
        padres: dict[str, dict[str, str]] = {}
        for row in rows:
            data = self._to_dict(row)
            rel = data.get("uuid_relacion")
            if not rel or rel in padres:
                continue
            if uuids_de_incluidos(_parse_incluidos(data.get("incluidos"))):
                padres[rel] = {"uuid": data["uuid"], "nombre": data["nombre"]}
        return padres
