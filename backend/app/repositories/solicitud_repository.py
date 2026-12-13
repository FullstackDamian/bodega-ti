"""Repository de solicitud — cabecera + líneas y consultas de seguimiento."""

import json
from datetime import date, datetime
from typing import Any, NamedTuple

import asyncpg

from app.repositories.base import BaseRepository
from app.schemas.articulo import uuids_de_incluidos
from app.schemas.solicitud import (
    LineaColaResponse,
    LineaSolicitudResponse,
    MovimientoRecienteResponse,
    ResumenSolicitudesResponse,
    SolicitudResponse,
)


class LineaAPersistir(NamedTuple):
    """Lo que hace falta para insertar una línea. Contrato service → repository.

    NamedTuple y no dict para que un campo mal escrito falle al construirlo y
    no silenciosamente al insertar.
    """

    articulo_uuid: str
    persona_uuid: str | None = None
    tipo_asignacion: str = "por_tiempo"
    reemplaza_linea_uuid: str | None = None
    reemplaza_asignacion_uuid: str | None = None
    destino_equipo_reemplazado: str | None = None
    # A quién pasa el equipo VIEJO cuando el destino es «reasignar».
    reasignar_a_persona_uuid: str | None = None


class SolicitudRepository(BaseRepository):
    @staticmethod
    def _sql_fecha_efectiva() -> str:
        """Prevista vigente = entrega + préstamo + prórroga (no pisa la guardada).

        La rama de `permanente` va PRIMERO y devuelve NULL: una asignación
        indefinida no vence nunca. Sin ella, al entregarse caía en la rama de
        abajo y daba `fecha_entrega + 0 + 0`, o sea el propio día de la entrega
        — y al día siguiente el equipo aparecía vencido para siempre. Los
        filtros de los KPI ya comprueban `IS NOT NULL`; lo que faltaba era que
        alguna vez lo fuera.
        """
        return """
            CASE
                WHEN sd.tipo_asignacion = 'permanente' THEN NULL::date
                WHEN sd.fecha_entrega IS NULL THEN sd.fecha_devolucion_prevista
                ELSE ((sd.fecha_entrega AT TIME ZONE 'UTC')::date)
                     + COALESCE(sd.dias_prestamo, 0)::integer
                     + COALESCE(sd.dias_prorroga, 0)::integer
            END
        """

    @staticmethod
    def _incluidos_dict(raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str) and raw.strip():
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else {}
        return {}

    def _linea_cola_from_row(self, row: asyncpg.Record) -> LineaColaResponse:
        data = self._to_dict(row)
        incluidos = self._incluidos_dict(data.pop("incluidos", None))
        uuid_relacion = data.pop("uuid_relacion", None)
        es_padre = bool(uuids_de_incluidos(incluidos))
        es_accesorio = bool(uuid_relacion) and not es_padre
        data["es_accesorio_kit"] = es_accesorio
        if not es_accesorio:
            data["kit_padre_numero_serie"] = None
        else:
            serie = data.get("kit_padre_numero_serie")
            data["kit_padre_numero_serie"] = (
                str(serie).strip() if serie is not None and str(serie).strip() else None
            )
        return LineaColaResponse(**data)

    async def crear_con_lineas(
        self,
        referencia: str,
        usuario_uuid: str,
        agencia_uuid: str,
        fecha_necesaria,
        motivo: str | None,
        departamento: str | None,
        notas_adicionales: str | None,
        lineas: list[LineaAPersistir],
        estado_pendiente_uuid: str,
    ) -> str:
        async with self.conn.transaction():
            solicitud_row = await self.conn.fetchrow(
                f"""
                INSERT INTO {self.SCHEMA}.solicitud
                    (referencia, usuario_uuid, agencia_uuid, fecha_necesaria,
                     motivo, departamento, notas_adicionales)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                RETURNING uuid
                """,
                referencia,
                usuario_uuid,
                agencia_uuid,
                fecha_necesaria,
                motivo,
                departamento,
                notas_adicionales,
            )
            solicitud_uuid = solicitud_row["uuid"]

            for linea in lineas:
                await self.conn.execute(
                    f"""
                    INSERT INTO {self.SCHEMA}.solicitud_detalle
                        (solicitud_uuid, articulo_uuid, estado_uuid,
                         persona_uuid, tipo_asignacion,
                         reemplaza_linea_uuid,
                         reemplaza_asignacion_uuid, destino_equipo_reemplazado,
                         reasignar_a_persona_uuid)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                    """,
                    solicitud_uuid,
                    linea.articulo_uuid,
                    estado_pendiente_uuid,
                    linea.persona_uuid,
                    linea.tipo_asignacion,
                    linea.reemplaza_linea_uuid,
                    linea.reemplaza_asignacion_uuid,
                    linea.destino_equipo_reemplazado,
                    linea.reasignar_a_persona_uuid,
                )

            return str(solicitud_uuid)

    async def obtener_cabecera(self, solicitud_uuid: str) -> dict | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT s.uuid, s.referencia, s.usuario_uuid, s.agencia_uuid,
                   s.fecha_solicitud, s.fecha_necesaria, s.motivo,
                   s.departamento, s.notas_adicionales,
                   u.nombre AS usuario_nombre
            FROM {self.SCHEMA}.solicitud s
            JOIN {self.SCHEMA}.usuario u ON u.uuid = s.usuario_uuid
            WHERE s.uuid = $1
            """,
            solicitud_uuid,
        )
        return self._to_dict(row) if row else None

    async def listar_lineas(self, solicitud_uuid: str) -> list[LineaSolicitudResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT sd.uuid, sd.articulo_uuid, a.codigo AS articulo_codigo,
                   a.nombre AS articulo_nombre, a.numero_serie AS articulo_numero_serie,
                   es.nombre AS estado_nombre,
                   sd.fecha_evaluacion, sd.fecha_entrega,
                   sd.fecha_devolucion_prevista,
                   ({self._sql_fecha_efectiva()}) AS fecha_devolucion_efectiva,
                   sd.fecha_devolucion_real,
                   COALESCE(sd.dias_prestamo, 0)::int AS dias_prestamo,
                   COALESCE(sd.dias_prorroga, 0)::int AS dias_prorroga,
                   sd.fecha_extension_solicitada, sd.motivo_extension,
                   sd.motivo_devolucion, sd.comentarios_devolucion,
                   sd.vencida, sd.bodeguero_uuid
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            JOIN {self.SCHEMA}.articulo a ON a.uuid = sd.articulo_uuid
            WHERE sd.solicitud_uuid = $1
            ORDER BY sd.uuid
            """,
            solicitud_uuid,
        )
        return [LineaSolicitudResponse(**self._to_dict(r)) for r in rows]

    async def custodia_para_documento(self, solicitud_uuid: str) -> dict[str, dict]:
        """Todo lo que el ACTA necesita saber sobre las manos de cada línea.

        VIVE APARTE DE `listar_lineas` A PROPÓSITO. El RUT y el cargo del
        integrante, y las custodias ya cerradas, solo los usa el PDF: meterlos
        en `LineaSolicitudResponse` los publicaría en todos los endpoints de
        solicitud sin que ninguna pantalla los pida — y el RUT es dato personal.

        La custodia se DERIVA de `asignacion`, no se duplica, y aquí se trae
        ENTERA —viva y cerrada—. Al pedir la devolución la custodia del
        integrante se cierra en el acto; sin las cerradas, el acta de una línea
        en `devolucion_solicitada` diría que el equipo se quedó siempre con el
        líder, y eso es falso. No es un caso de archivo: es el día a día.
        """
        lineas = await self.conn.fetch(
            f"""
            SELECT sd.uuid AS linea_uuid,
                   sd.persona_uuid,
                   sd.tipo_asignacion,
                   per.nombre AS persona_nombre,
                   per.rut    AS persona_rut,
                   per.cargo  AS persona_cargo,
                   -- Quien APROBÓ la salida. `bodeguero_uuid` lo escribe
                   -- `marcar_evaluacion`; `marcar_entrega` no guarda a nadie.
                   -- No es «quien entregó» y no se rotula como tal.
                   ub.nombre AS bodeguero_nombre
            FROM {self.SCHEMA}.solicitud_detalle sd
            LEFT JOIN {self.SCHEMA}.persona per ON per.uuid = sd.persona_uuid
            LEFT JOIN {self.SCHEMA}.usuario ub  ON ub.uuid  = sd.bodeguero_uuid
            WHERE sd.solicitud_uuid = $1
            """,
            solicitud_uuid,
        )
        custodias = await self.conn.fetch(
            f"""
            SELECT x.solicitud_detalle_uuid AS linea_uuid,
                   x.persona_uuid,
                   p.nombre AS persona_nombre,
                   p.rut    AS persona_rut,
                   p.cargo  AS persona_cargo,
                   x.fecha_asignacion,
                   x.fecha_retorno_lider
            FROM {self.SCHEMA}.asignacion x
            JOIN {self.SCHEMA}.solicitud_detalle sd
                 ON sd.uuid = x.solicitud_detalle_uuid
            JOIN {self.SCHEMA}.persona p ON p.uuid = x.persona_uuid
            WHERE sd.solicitud_uuid = $1
            ORDER BY x.solicitud_detalle_uuid, x.fecha_asignacion
            """,
            solicitud_uuid,
        )
        out: dict[str, dict] = {}
        for row in lineas:
            fila = self._to_dict(row)
            out[fila["linea_uuid"]] = {**fila, "custodias": []}
        for row in custodias:
            fila = self._to_dict(row)
            destino = out.get(fila["linea_uuid"])
            if destino is not None:
                destino["custodias"].append(fila)
        return out

    async def obtener_respuesta(self, solicitud_uuid: str) -> SolicitudResponse | None:
        cab = await self.obtener_cabecera(solicitud_uuid)
        if cab is None:
            return None
        lineas = await self.listar_lineas(solicitud_uuid)
        return SolicitudResponse(
            uuid=cab["uuid"],
            referencia=cab["referencia"],
            usuario_uuid=cab["usuario_uuid"],
            usuario_nombre=cab.get("usuario_nombre"),
            agencia_uuid=cab["agencia_uuid"],
            fecha_solicitud=cab["fecha_solicitud"],
            fecha_necesaria=cab["fecha_necesaria"],
            motivo=cab.get("motivo"),
            departamento=cab.get("departamento"),
            notas_adicionales=cab.get("notas_adicionales"),
            lineas=lineas,
        )

    async def obtener_linea(self, linea_uuid: str) -> dict | None:
        row = await self.conn.fetchrow(
            f"""
            SELECT sd.uuid, sd.solicitud_uuid, sd.articulo_uuid, sd.estado_uuid,
                   es.nombre AS estado_nombre,
                   sd.fecha_evaluacion, sd.fecha_entrega,
                   sd.fecha_devolucion_prevista,
                   ({self._sql_fecha_efectiva()}) AS fecha_devolucion_efectiva,
                   sd.fecha_devolucion_real,
                   COALESCE(sd.dias_prestamo, 0)::int AS dias_prestamo,
                   COALESCE(sd.dias_prorroga, 0)::int AS dias_prorroga,
                   sd.fecha_extension_solicitada, sd.motivo_extension,
                   sd.motivo_devolucion, sd.comentarios_devolucion,
                   sd.vencida, sd.bodeguero_uuid,
                   sd.persona_uuid, sd.tipo_asignacion,
                   sd.reemplaza_linea_uuid,
                   sd.reemplaza_asignacion_uuid, sd.destino_equipo_reemplazado,
                   sd.reasignar_a_persona_uuid,
                   s.usuario_uuid, s.agencia_uuid, s.referencia,
                   -- La ficha de líder de quien pidió, no su cuenta: es lo que
                   -- compara `assert_gestion_lider`. Un mismo usuario puede
                   -- perder y recuperar la ficha, así que el permiso cuelga de
                   -- ella y no de la cuenta.
                   l.uuid AS lider_uuid
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
            LEFT JOIN {self.SCHEMA}.lider l
                   ON l.usuario_uuid = s.usuario_uuid AND l.activo
            WHERE sd.uuid = $1
            """,
            linea_uuid,
        )
        return self._to_dict(row) if row else None

    async def hay_renovacion_viva_de_linea(self, linea_uuid: str) -> bool:
        """¿Ya hay otra línea pidiendo reemplazar a ésta?

        El equivalente por custodia lo impide un índice —
        `ux_renovacion_viva_por_asignacion`—, pero ése cuelga de `asignacion` y
        la renovación del LÍDER no tiene custodia a la que colgarse: su tenencia
        se deriva de que ningún integrante tenga el equipo. Sin esta consulta,
        pulsar «Renovar» dos veces creaba dos reemplazos vivos del mismo equipo
        y bodega entregaba dos máquinas para sustituir una.

        «EN CURSO» ES HASTA QUE BODEGA ENTREGA, no para siempre. Nació mal: se
        contaba como viva cualquier renovación que no estuviera rechazada,
        cancelada o devuelta, y eso incluía `entregada` —que es justamente el
        estado de una renovación TERMINADA—. El efecto era que un equipo solo
        se podía renovar UNA VEZ EN SU VIDA: la segunda vez el líder recibía
        «espera a que bodega la resuelva» sobre algo que bodega ya había
        resuelto. Renovar es un ciclo que se repite; bloquearlo era peor que el
        duplicado que se quería evitar.

        Una renovación está pendiente de resolverse mientras el equipo de
        reemplazo no ha salido de bodega: `pendiente` o `aprobada`. En cuanto
        se entrega, `_aplicar_renovacion` ya cerró la custodia vieja y mandó el
        equipo a su destino — no queda nada esperando.

        Es una comprobación de las blandas: dos líderes a la vez podrían
        colarse entre el SELECT y el INSERT. Se acepta porque un líder gestiona
        su propia cuadrilla —no hay dos pulsando el mismo botón— y porque el
        daño es una línea de más que bodega ve y rechaza, no un descuadre de
        inventario.
        """
        return bool(
            await self.conn.fetchval(
                f"""
                SELECT EXISTS (
                    SELECT 1
                    FROM {self.SCHEMA}.solicitud_detalle sd
                    JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
                    WHERE es.nombre IN ('pendiente', 'aprobada')
                      AND (
                        sd.reemplaza_linea_uuid = $1
                        -- LAS DOS REFERENCIAS, no solo la nueva. Una renovación
                        -- puede apuntar al mismo equipo por la línea o por la
                        -- custodia, y mirar una sola dejaba pasar la otra: cabían
                        -- dos renovaciones vivas del mismo equipo, cada una
                        -- invisible para la guarda de la contraria.
                        OR sd.reemplaza_asignacion_uuid IN (
                            SELECT x.uuid
                            FROM {self.SCHEMA}.asignacion x
                            WHERE x.solicitud_detalle_uuid = $1
                        )
                      )
                )
                """,
                linea_uuid,
            )
        )

    async def uuid_estado_solicitud(self, nombre: str) -> str | None:
        row = await self.conn.fetchrow(
            f"SELECT uuid FROM {self.SCHEMA}.estado_solicitud WHERE nombre = $1",
            nombre,
        )
        return str(row["uuid"]) if row else None

    async def marcar_evaluacion(
        self,
        linea_uuid: str,
        estado_uuid: str,
        bodeguero_uuid: str,
        fecha_evaluacion: datetime,
    ) -> bool:
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                bodeguero_uuid = $3,
                fecha_evaluacion = $4
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'pendiente'
            """,
            linea_uuid,
            estado_uuid,
            bodeguero_uuid,
            fecha_evaluacion,
        )
        return int(resultado.split()[-1]) == 1

    async def marcar_entrega(
        self,
        linea_uuid: str,
        estado_uuid: str,
        fecha_entrega: datetime,
        fecha_devolucion_prevista: date | None,
        dias_prestamo: int,
    ) -> bool:
        """Al entregar: fija prevista guardada y genera dias_prestamo (prórroga sigue en 0).

        `fecha_devolucion_prevista` es None en las asignaciones permanentes, que
        no vencen. `dias_prestamo` va en 0 en ese caso: no es cosmético, porque
        _sql_fecha_efectiva lo suma a la fecha de entrega y cualquier otro valor
        fabricaría un vencimiento inexistente.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                fecha_entrega = $3,
                fecha_devolucion_prevista = $4,
                dias_prestamo = $5,
                dias_prorroga = COALESCE(sd.dias_prorroga, 0)
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'aprobada'
            """,
            linea_uuid,
            estado_uuid,
            fecha_entrega,
            fecha_devolucion_prevista,
            dias_prestamo,
        )
        return int(resultado.split()[-1]) == 1

    async def solicitar_prorroga(
        self,
        linea_uuid: str,
        estado_uuid: str,
        fecha_extension_solicitada: date,
        motivo_extension: str | None,
    ) -> bool:
        """Colaborador pide prórroga. No calcula dias_prorroga ni pisa la prevista guardada."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                fecha_extension_solicitada = $3,
                motivo_extension = $4
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'entregada'
              AND COALESCE(sd.dias_prorroga, 0) = 0
            """,
            linea_uuid,
            estado_uuid,
            fecha_extension_solicitada,
            motivo_extension,
        )
        return int(resultado.split()[-1]) == 1

    async def confirmar_prorroga(
        self,
        linea_uuid: str,
        estado_uuid: str,
        dias_prorroga: int,
    ) -> bool:
        """Bodega aprueba: escribe dias_prorroga una sola vez. No toca fecha_devolucion_prevista."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                dias_prorroga = $3
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'extension_solicitada'
              AND COALESCE(sd.dias_prorroga, 0) = 0
              AND sd.fecha_extension_solicitada IS NOT NULL
            """,
            linea_uuid,
            estado_uuid,
            dias_prorroga,
        )
        return int(resultado.split()[-1]) == 1

    async def rechazar_prorroga(
        self,
        linea_uuid: str,
        estado_uuid: str,
    ) -> bool:
        """Bodega rechaza: limpia la petición y vuelve a entregada."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                fecha_extension_solicitada = NULL,
                motivo_extension = NULL
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'extension_solicitada'
              AND COALESCE(sd.dias_prorroga, 0) = 0
            """,
            linea_uuid,
            estado_uuid,
        )
        return int(resultado.split()[-1]) == 1

    async def transicionar_linea(
        self,
        linea_uuid: str,
        estado_uuid: str,
        desde_nombre: str,
    ) -> bool:
        """Cambia solo el estado de la línea si su estado actual es `desde_nombre`."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = $3
            """,
            linea_uuid,
            estado_uuid,
            desde_nombre,
        )
        return int(resultado.split()[-1]) == 1

    async def solicitar_devolucion(
        self,
        linea_uuid: str,
        estado_uuid: str,
        motivo_devolucion: str,
        comentarios_devolucion: str | None,
    ) -> bool:
        """Colaborador avisa devolución: estado + motivo/comentarios (fotos solo en disco)."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                motivo_devolucion = $3,
                comentarios_devolucion = $4
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'entregada'
            """,
            linea_uuid,
            estado_uuid,
            motivo_devolucion,
            comentarios_devolucion,
        )
        return int(resultado.split()[-1]) == 1

    async def rechazar_solicitud_devolucion(
        self,
        linea_uuid: str,
        estado_uuid: str,
    ) -> bool:
        """Bodega: no llegó. Vuelve a entregada y limpia motivo/comentarios del pedido."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                motivo_devolucion = NULL,
                comentarios_devolucion = NULL
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'devolucion_solicitada'
            """,
            linea_uuid,
            estado_uuid,
        )
        return int(resultado.split()[-1]) == 1

    async def marcar_devolucion(
        self,
        linea_uuid: str,
        estado_uuid: str,
        fecha_devolucion_real: datetime,
    ) -> bool:
        """Cierre físico: solo bodega confirma, desde devolucion_solicitada."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.solicitud_detalle sd
            SET estado_uuid = $2,
                fecha_devolucion_real = $3,
                vencida = false
            FROM {self.SCHEMA}.estado_solicitud es
            WHERE sd.uuid = $1
              AND sd.estado_uuid = es.uuid
              AND es.nombre = 'devolucion_solicitada'
            """,
            linea_uuid,
            estado_uuid,
            fecha_devolucion_real,
        )
        return int(resultado.split()[-1]) == 1

    def _sql_lineas_cola(self) -> str:
        return f"""
            SELECT
                sd.uuid AS linea_uuid,
                s.uuid AS solicitud_uuid,
                s.referencia,
                s.usuario_uuid,
                u.nombre AS usuario_nombre,
                u.correo AS usuario_correo,
                s.agencia_uuid,
                s.fecha_solicitud,
                s.fecha_necesaria,
                s.motivo,
                s.departamento,
                s.notas_adicionales,
                sd.articulo_uuid,
                a.codigo AS articulo_codigo,
                a.nombre AS articulo_nombre,
                a.numero_serie AS articulo_numero_serie,
                a.uuid_relacion,
                a.incluidos,
                kit_padre.kit_padre_numero_serie,
                es.nombre AS estado_nombre,
                sd.fecha_evaluacion,
                sd.fecha_entrega,
                sd.fecha_devolucion_prevista,
                ({self._sql_fecha_efectiva()}) AS fecha_devolucion_efectiva,
                sd.fecha_devolucion_real,
                COALESCE(sd.dias_prestamo, 0)::int AS dias_prestamo,
                COALESCE(sd.dias_prorroga, 0)::int AS dias_prorroga,
                sd.fecha_extension_solicitada,
                sd.motivo_extension,
                sd.motivo_devolucion,
                sd.comentarios_devolucion,
                sd.vencida,
                sd.tipo_asignacion,
                sd.persona_uuid,
                per.nombre AS persona_nombre,
                -- QUIÉN LA TIENE HOY, que no es lo mismo que para quién se pidió.
                -- `persona_uuid` se fija al levantar la solicitud y no se mueve
                -- nunca; la custodia sí. Tras un traspaso, la línea seguía
                -- diciendo «Ana» mientras el equipo estaba con Luis, y las
                -- pantallas no tenían de dónde sacar la verdad.
                -- NULL = ningún integrante la tiene: está con el líder, o
                -- todavía no ha salido de bodega.
                pos.nombre AS poseedor_nombre,
                sd.reemplaza_asignacion_uuid,
                sd.reemplaza_linea_uuid,
                sd.destino_equipo_reemplazado,
                sd.reasignar_a_persona_uuid,
                rec.nombre AS reasignar_a_persona_nombre,
                ren_per.nombre AS renueva_persona_nombre,
                ren_art.codigo AS renueva_articulo_codigo,
                ren_art.nombre AS renueva_articulo_nombre
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
            JOIN {self.SCHEMA}.usuario u ON u.uuid = s.usuario_uuid
            JOIN {self.SCHEMA}.articulo a ON a.uuid = sd.articulo_uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            LEFT JOIN {self.SCHEMA}.persona per ON per.uuid = sd.persona_uuid
            -- La custodia viva de esta línea, si la hay. Se deriva, no se
            -- duplica: no hay columna que mantener al día.
            LEFT JOIN LATERAL (
                SELECT p2.nombre
                FROM {self.SCHEMA}.asignacion x
                JOIN {self.SCHEMA}.persona p2 ON p2.uuid = x.persona_uuid
                WHERE x.solicitud_detalle_uuid = sd.uuid
                  AND x.fecha_retorno_lider IS NULL
                LIMIT 1
            ) pos ON TRUE
            -- Renovación: de qué equipo y de quién viene. Bodega no puede
            -- evaluar «cámbiame este por otro» sin ver cuál es «este».
            LEFT JOIN {self.SCHEMA}.persona rec ON rec.uuid = sd.reasignar_a_persona_uuid
            -- La renovación se resuelve por CUALQUIERA de las dos referencias.
            -- `reemplaza_linea_uuid` va primero porque es la canónica: la línea
            -- existe siempre, la custodia solo cuando el equipo lo tiene un
            -- integrante. Colgar esto solo de la custodia dejaba a bodega sin
            -- ver que una renovación del líder LO ERA — ni qué equipo sustituía
            -- ni a dónde iba el viejo—, así que aprobaba a ciegas.
            LEFT JOIN {self.SCHEMA}.asignacion ren ON ren.uuid = sd.reemplaza_asignacion_uuid
            LEFT JOIN {self.SCHEMA}.solicitud_detalle ren_sd
                   ON ren_sd.uuid = COALESCE(sd.reemplaza_linea_uuid, ren.solicitud_detalle_uuid)
            LEFT JOIN {self.SCHEMA}.persona ren_per ON ren_per.uuid = ren.persona_uuid
            LEFT JOIN {self.SCHEMA}.articulo ren_art ON ren_art.uuid = ren_sd.articulo_uuid
            LEFT JOIN LATERAL (
                SELECT p.numero_serie AS kit_padre_numero_serie
                FROM {self.SCHEMA}.articulo p
                WHERE a.uuid_relacion IS NOT NULL
                  AND p.uuid_relacion = a.uuid_relacion
                  AND p.uuid <> a.uuid
                  AND EXISTS (
                    SELECT 1
                    FROM jsonb_each_text(COALESCE(p.incluidos, '{{}}'::jsonb)) kv
                    WHERE kv.value ~* '^[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}$'
                  )
                LIMIT 1
            ) kit_padre ON TRUE
        """

    async def listar_lineas_usuario(self, usuario_uuid: str) -> list[LineaColaResponse]:
        rows = await self.conn.fetch(
            self._sql_lineas_cola()
            + """
            WHERE s.usuario_uuid = $1
            ORDER BY s.fecha_solicitud DESC, sd.uuid
            """,
            usuario_uuid,
        )
        return [self._linea_cola_from_row(r) for r in rows]

    async def listar_lineas_agencia(
        self,
        agencia_uuid: str,
        estados: list[str] | None = None,
    ) -> list[LineaColaResponse]:
        if estados:
            rows = await self.conn.fetch(
                self._sql_lineas_cola()
                + """
                WHERE s.agencia_uuid = $1
                  AND es.nombre = ANY($2::text[])
                ORDER BY s.fecha_solicitud DESC, sd.uuid
                """,
                agencia_uuid,
                estados,
            )
        else:
            rows = await self.conn.fetch(
                self._sql_lineas_cola()
                + """
                WHERE s.agencia_uuid = $1
                ORDER BY s.fecha_solicitud DESC, sd.uuid
                """,
                agencia_uuid,
            )
        return [self._linea_cola_from_row(r) for r in rows]

    async def listar_lineas_reporte(
        self,
        agencia_uuid: str | None = None,
        estados: list[str] | None = None,
    ) -> list[LineaColaResponse]:
        """Cola plana para PDF global. Sin agencia_uuid = todas las agencias."""
        clauses: list[str] = []
        args: list[object] = []

        if agencia_uuid:
            args.append(agencia_uuid)
            clauses.append(f"s.agencia_uuid = ${len(args)}")
        if estados:
            args.append(estados)
            clauses.append(f"es.nombre = ANY(${len(args)}::text[])")

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = await self.conn.fetch(
            self._sql_lineas_cola()
            + f"""
            {where}
            ORDER BY s.fecha_solicitud DESC, s.referencia, sd.uuid
            """,
            *args,
        )
        return [self._linea_cola_from_row(r) for r in rows]

    async def listar_movimientos_recientes(
        self, agencia_uuid: str, limit: int = 6
    ) -> list[MovimientoRecienteResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT
                sd.uuid,
                s.uuid AS solicitud_uuid,
                s.referencia,
                a.codigo AS articulo_codigo,
                a.nombre AS articulo_nombre,
                a.numero_serie AS articulo_numero_serie,
                u.nombre AS usuario_nombre,
                es.nombre AS estado_nombre,
                s.fecha_solicitud,
                sd.fecha_evaluacion,
                sd.fecha_entrega,
                sd.fecha_devolucion_real,
                COALESCE(
                    sd.fecha_devolucion_real,
                    sd.fecha_entrega,
                    sd.fecha_evaluacion,
                    s.fecha_solicitud
                ) AS fecha_movimiento
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
            JOIN {self.SCHEMA}.articulo a ON a.uuid = sd.articulo_uuid
            JOIN {self.SCHEMA}.usuario u ON u.uuid = s.usuario_uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            WHERE s.agencia_uuid = $1
            ORDER BY fecha_movimiento DESC NULLS LAST
            LIMIT $2
            """,
            agencia_uuid,
            limit,
        )
        return [MovimientoRecienteResponse(**self._to_dict(r)) for r in rows]

    async def resumen_por_agencia(
        self, agencia_uuid: str | None = None, alerta_dias: int = 7
    ) -> ResumenSolicitudesResponse:
        """KPIs de movimientos: conteo de líneas (artículos) por estado/plazo.

        Si `agencia_uuid` es None, agrega todas las agencias (vista global).
        """
        where = ""
        args: list = []
        if agencia_uuid:
            where = "WHERE s.agencia_uuid = $1"
            args.append(agencia_uuid)

        alerta = max(0, int(alerta_dias))
        # Parámetro posicional siguiente tras agencia opcional
        alerta_param = f"${len(args) + 1}"
        args.append(alerta)

        row = await self.conn.fetchrow(
            f"""
            SELECT
                COUNT(*) FILTER (
                    WHERE es.nombre IN (
                        'entregada', 'devolucion_solicitada', 'extension_solicitada'
                    )
                      AND COALESCE(sd.tipo_asignacion, 'por_tiempo') <> 'permanente'
                )::int AS activas,
                COUNT(*) FILTER (
                    WHERE es.nombre IN ('entregada', 'devolucion_solicitada')
                      AND sd.tipo_asignacion = 'permanente'
                )::int AS permanentes_activas,
                COUNT(*) FILTER (
                    WHERE es.nombre IN (
                        'entregada', 'devolucion_solicitada', 'extension_solicitada'
                    )
                      AND COALESCE(sd.tipo_asignacion, 'por_tiempo') <> 'permanente'
                      AND COALESCE(sd.vencida, false) = false
                      AND ({self._sql_fecha_efectiva()}) IS NOT NULL
                      AND ({self._sql_fecha_efectiva()}) >= CURRENT_DATE
                      AND ({self._sql_fecha_efectiva()}) <= CURRENT_DATE + ({alerta_param})::int
                )::int AS por_vencer,
                COUNT(*) FILTER (
                    WHERE es.nombre IN (
                        'entregada', 'devolucion_solicitada', 'extension_solicitada'
                    )
                      AND COALESCE(sd.tipo_asignacion, 'por_tiempo') <> 'permanente'
                      AND (
                        COALESCE(sd.vencida, false) = true
                        OR (
                          ({self._sql_fecha_efectiva()}) IS NOT NULL
                          AND ({self._sql_fecha_efectiva()}) < CURRENT_DATE
                        )
                      )
                )::int AS vencidas,
                COUNT(*) FILTER (
                    WHERE es.nombre = 'devuelta'
                )::int AS devueltas
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            {where}
            """,
            *args,
        )
        data = self._to_dict(row) if row else {}
        return ResumenSolicitudesResponse(
            activas=int(data.get("activas") or 0),
            por_vencer=int(data.get("por_vencer") or 0),
            vencidas=int(data.get("vencidas") or 0),
            devueltas=int(data.get("devueltas") or 0),
            permanentes_activas=int(data.get("permanentes_activas") or 0),
        )
