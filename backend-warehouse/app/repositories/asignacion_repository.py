"""Repositorios del dominio de asignación: líder, cuadrilla, persona y asignación.

La agencia no está guardada en ninguna de estas tablas: se deriva subiendo por
`cuadrilla → lider → usuario.agencia_uuid`. Por eso cada SELECT arrastra ese
JOIN y devuelve `agencia_uuid` resuelto — así las capas de arriba aplican el
alcance sin volver a consultar, y no existe la posibilidad de que la agencia
guardada aquí contradiga a la del líder.
"""

import json

import asyncpg

from app.core.catalogo import CODIGO_TEAM_MEMBER
from app.core.exceptions import CorreoIntegranteDuplicadoError, RutDuplicadoError
from app.repositories.base import BaseRepository
from app.repositories.solicitud_repository import SolicitudRepository
from app.schemas.articulo import uuids_de_incluidos
from app.schemas.asignacion import (
    ArticuloDelLiderResponse,
    AsignacionResponse,
    CuadrillaResponse,
    LiderResponse,
    PersonaResponse,
    ReasignacionResponse,
    RenovacionResponse,
    TipoAsignacionResponse,
)


def _traducir_choque_de_persona(exc: asyncpg.UniqueViolationError) -> None:
    """Convierte el choque del índice en un error de negocio.

    Sin esto el `UniqueViolationError` sube hasta el handler genérico y sale un
    500 «Internal Server Error» — dar de alta integrantes es la operación que
    más se repite en la pantalla de administración, así que es el 500 más
    probable de todo el módulo. Si el choque es de otro índice se deja pasar:
    inventarle un mensaje a un error que no conocemos es peor que el 500.
    """
    if (exc.constraint_name or "") == "ux_persona_rut":
        raise RutDuplicadoError()
    if (exc.constraint_name or "") == "ux_persona_correo_activa":
        raise CorreoIntegranteDuplicadoError()


class TipoAsignacionRepository(BaseRepository):
    """Catálogo de tipos de asignación para el selector del formulario. Solo lectura.

    No es el ciclo de vida de la asignación: eso se deduce de
    `fecha_retorno_lider`. Sus `codigo` coinciden con los valores que admite
    ck_solicitud_detalle_tipo_asignacion.
    """

    async def listar(self) -> list[TipoAsignacionResponse]:
        rows = await self.conn.fetch(
            f"SELECT uuid, codigo, nombre, descripcion "
            f"FROM {self.SCHEMA}.tipo_asignacion ORDER BY codigo"
        )
        return [TipoAsignacionResponse(**self._to_dict(r)) for r in rows]

    async def existe_codigo(self, codigo: str) -> bool:
        """Valida contra el catálogo el tipo que llega del formulario."""
        return bool(
            await self.conn.fetchval(
                f"SELECT 1 FROM {self.SCHEMA}.tipo_asignacion WHERE codigo = $1",
                codigo,
            )
        )


class LiderRepository(BaseRepository):
    _SELECT = """
        l.uuid, l.usuario_uuid, l.activo,
        u.nombre AS usuario_nombre, u.correo AS usuario_correo,
        u.agencia_uuid, ag.codigo AS agencia_codigo,
        -- Dos contadores, y no es redundancia: sirven para cosas distintas.
        --
        -- El total es para MOSTRAR: una archivada sigue existiendo y se puede
        -- desarchivar, así que ocultarla mentiría.
        --
        -- El de activas es el que decide si hace falta darle una cuadrilla al
        -- reactivarlo. Con el total, un líder cuya única cuadrilla se archivó
        -- volvía «con 1» y no se le pedía nada — activo pero congelado, porque
        -- una archivada no admite gente.
        (SELECT COUNT(*) FROM {schema}.cuadrilla c
          WHERE c.lider_uuid = l.uuid)::int AS cantidad_cuadrillas,
        (SELECT COUNT(*) FROM {schema}.cuadrilla c
          WHERE c.lider_uuid = l.uuid AND c.activa)::int
          AS cantidad_cuadrillas_activas
    """
    _FROM = """
        FROM {schema}.lider l
        JOIN {schema}.usuario u ON u.uuid = l.usuario_uuid
        LEFT JOIN {schema}.agencia ag ON ag.uuid = u.agencia_uuid
    """

    def _select(self) -> str:
        return self._SELECT.format(schema=self.SCHEMA)

    def _from(self) -> str:
        return self._FROM.format(schema=self.SCHEMA)

    async def listar(
        self, agencia_uuid: str | None = None, solo_activos: bool = False
    ) -> list[LiderResponse]:
        """`solo_activos` existe para los selectores: ofrecer un líder apagado
        en «crear cuadrilla» es enseñar una opción que el backend rechaza."""
        rows = await self.conn.fetch(
            f"""
            SELECT {self._select()}
            {self._from()}
            WHERE ($1::uuid IS NULL OR u.agencia_uuid = $1::uuid)
              AND (NOT $2::boolean OR l.activo)
            ORDER BY u.nombre
            """,
            agencia_uuid,
            solo_activos,
        )
        return [LiderResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, lider_uuid: str) -> LiderResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE l.uuid = $1", lider_uuid
        )
        return LiderResponse(**self._to_dict(row)) if row else None

    async def obtener_por_usuario(self, usuario_uuid: str) -> LiderResponse | None:
        """La usa get_current_user para resolver `lider_uuid` de la sesión."""
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE l.usuario_uuid = $1",
            usuario_uuid,
        )
        return LiderResponse(**self._to_dict(row)) if row else None

    async def crear(self, usuario_uuid: str) -> LiderResponse:
        """Idempotente Y reactivador: `usuario_uuid` es UNIQUE, así que un
        segundo intento devuelve el líder existente en vez de fallar.

        El `DO UPDATE SET activo = TRUE` no es cosmético. Antes era
        `DO NOTHING`, y como `obtener_por_usuario` no filtra por `activo`,
        habilitar a un líder desactivado devolvía **201 con la ficha todavía
        apagada**: el admin veía éxito, el usuario seguía sin poder entrar y
        crear su cuadrilla fallaba con «el líder está desactivado». Volver a
        habilitar es la única forma de reactivar, y ahora lo hace de verdad.
        """
        await self.conn.execute(
            f"""
            INSERT INTO {self.SCHEMA}.lider (usuario_uuid) VALUES ($1)
            ON CONFLICT (usuario_uuid) DO UPDATE SET activo = TRUE
            """,
            usuario_uuid,
        )
        creado = await self.obtener_por_usuario(usuario_uuid)
        assert creado is not None
        return creado

    async def articulos_en_su_poder(self, lider_uuid: str) -> list[str]:
        """Códigos de los artículos que tiene el propio líder.

        Solo para el mensaje: repite lo que ya decidió el WHERE de
        `desactivar`, pero después, para poder nombrarlos. Un «no puedes» sin
        decir cuáles obliga a adivinar.
        """
        filas = await self.conn.fetch(
            f"""
            SELECT a.codigo
            FROM {self.SCHEMA}.lider l
            JOIN {self.SCHEMA}.solicitud s ON s.usuario_uuid = l.usuario_uuid
            JOIN {self.SCHEMA}.solicitud_detalle sd ON sd.solicitud_uuid = s.uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            JOIN {self.SCHEMA}.articulo a ON a.uuid = sd.articulo_uuid
            WHERE l.uuid = $1
              AND es.nombre IN (
                  'entregada', 'devolucion_solicitada', 'extension_solicitada'
              )
              AND NOT EXISTS (
                  SELECT 1 FROM {self.SCHEMA}.asignacion x
                  WHERE x.solicitud_detalle_uuid = sd.uuid
                    AND x.fecha_retorno_lider IS NULL
              )
            ORDER BY a.codigo
            """,
            lider_uuid,
        )
        return [f["codigo"] for f in filas]

    async def cuadrillas_con_integrantes(self, lider_uuid: str) -> list[str]:
        """Nombres de sus cuadrillas que todavía tienen gente activa dentro.

        Solo para redactar el mensaje de error: la regla la impone el WHERE de
        `desactivar`, no esta consulta.
        """
        rows = await self.conn.fetch(
            f"""
            SELECT c.nombre
            FROM {self.SCHEMA}.cuadrilla c
            WHERE c.lider_uuid = $1
              AND EXISTS (
                  SELECT 1 FROM {self.SCHEMA}.persona p
                  WHERE p.cuadrilla_uuid = c.uuid AND p.activo
              )
            ORDER BY c.nombre
            """,
            lider_uuid,
        )
        return [r["nombre"] for r in rows]

    async def desactivar(self, lider_uuid: str) -> bool:
        """Baja lógica. Nunca DELETE: la ficha la referencian sus cuadrillas.

        UPDATE condicional sobre «ninguna cuadrilla suya tiene gente activa»,
        con el mismo criterio que `PersonaRepository.desactivar`: la garantía va
        en el WHERE y no en un `if` previo, que otra petición podría adelantar
        entre la comprobación y el UPDATE.

        Una cuadrilla **vacía** no basta para dejarle apagar: hay que mirar
        también lo que tiene ÉL. `persona` cuenta integrantes, y el líder no es
        uno — cuando bodega le entrega algo sin destinatario, o mientras un
        traspaso espera decisión, el artículo está en su mano y NO existe fila
        en `asignacion`.

        Sin la segunda condición se apagaba a un líder con equipos encima, y
        esos equipos quedaban sin nadie que pudiera moverlos: ni él, que ya no
        entra, ni otro líder, porque no son suyos. Es el mismo riesgo que
        existe al cambiar de agencia, por otra puerta.

        Vacía y sin nada en la mano SÍ deja apagar: el admin decide después si
        archiva la cuadrilla o la traspasa, y no hay ningún equipo en riesgo.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.lider l SET activo = FALSE
            WHERE l.uuid = $1
              AND l.activo
              AND NOT EXISTS (
                  SELECT 1
                  FROM {self.SCHEMA}.cuadrilla c
                  JOIN {self.SCHEMA}.persona p
                    ON p.cuadrilla_uuid = c.uuid AND p.activo
                  WHERE c.lider_uuid = l.uuid
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM {self.SCHEMA}.solicitud s
                  JOIN {self.SCHEMA}.solicitud_detalle sd
                    ON sd.solicitud_uuid = s.uuid
                  JOIN {self.SCHEMA}.estado_solicitud es
                    ON es.uuid = sd.estado_uuid
                  WHERE s.usuario_uuid = l.usuario_uuid
                    AND es.nombre IN (
                        'entregada',
                        'devolucion_solicitada',
                        'extension_solicitada'
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM {self.SCHEMA}.asignacion a
                        WHERE a.solicitud_detalle_uuid = sd.uuid
                          AND a.fecha_retorno_lider IS NULL
                    )
              )
            """,
            lider_uuid,
        )
        return int(resultado.split()[-1]) == 1


class CuadrillaRepository(BaseRepository):
    _SELECT = """
        c.uuid, c.lider_uuid, c.nombre, c.activa,
        u.nombre AS lider_nombre, u.agencia_uuid,
        (SELECT COUNT(*) FROM {schema}.persona p
          WHERE p.cuadrilla_uuid = c.uuid AND p.activo)::int AS cantidad_integrantes
    """
    _FROM = """
        FROM {schema}.cuadrilla c
        JOIN {schema}.lider l ON l.uuid = c.lider_uuid
        JOIN {schema}.usuario u ON u.uuid = l.usuario_uuid
    """

    def _select(self) -> str:
        return self._SELECT.format(schema=self.SCHEMA)

    def _from(self) -> str:
        return self._FROM.format(schema=self.SCHEMA)

    async def listar(
        self,
        lider_uuid: str | None = None,
        agencia_uuid: str | None = None,
        solo_activas: bool = False,
    ) -> list[CuadrillaResponse]:
        """Los filtros son opcionales y se combinan: un admin lista todo, un
        bodeguero su agencia, y un líder solo lo suyo. `solo_activas` deja fuera
        las archivadas, que la pantalla de administración sí quiere ver."""
        rows = await self.conn.fetch(
            f"""
            SELECT {self._select()}
            {self._from()}
            WHERE ($1::uuid IS NULL OR c.lider_uuid = $1::uuid)
              AND ($2::uuid IS NULL OR u.agencia_uuid = $2::uuid)
              AND (NOT $3::boolean OR c.activa)
            ORDER BY c.nombre
            """,
            lider_uuid,
            agencia_uuid,
            solo_activas,
        )
        return [CuadrillaResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, cuadrilla_uuid: str) -> CuadrillaResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE c.uuid = $1", cuadrilla_uuid
        )
        return CuadrillaResponse(**self._to_dict(row)) if row else None

    async def crear(self, lider_uuid: str, nombre: str) -> CuadrillaResponse:
        uuid_nuevo = await self.conn.fetchval(
            f"""
            INSERT INTO {self.SCHEMA}.cuadrilla (lider_uuid, nombre)
            VALUES ($1, $2) RETURNING uuid
            """,
            lider_uuid,
            nombre,
        )
        creada = await self.obtener_por_uuid(str(uuid_nuevo))
        assert creada is not None
        return creada

    async def traspasar(
        self, cuadrilla_uuid: str, nuevo_lider_uuid: str
    ) -> CuadrillaResponse | None:
        """Cambia quién dirige la cuadrilla. Una sola columna.

        No hay que mover personas ni asignaciones: cuelgan de la cuadrilla, no
        del líder, así que la derivación las reacomoda solas. Esa es la razón de
        no haber duplicado `lider_uuid` en `persona` ni en `asignacion`.

        Las dos condiciones —destino activo y de la misma agencia— van en el
        WHERE, como las otras seis puertas. Estaban en un `if` del endpoint, a
        doce líneas del UPDATE y sobre una conexión en autocommit: entre leer y
        escribir cabía un `desactivar` del destino, y la cuadrilla acababa
        colgando de un líder apagado —con su gente y sus equipos dentro—. Ese
        estado desarmaba además la puerta 4, que exige `l.activo` para bloquear
        el apagado de la cuenta.

        `IS NOT DISTINCT FROM` y no `=`: dos usuarios sin agencia se consideran
        de la misma, que es lo que ya hacía la comparación en Python.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.cuadrilla c
            SET lider_uuid = $2
            WHERE c.uuid = $1
              AND EXISTS (
                  SELECT 1
                  FROM {self.SCHEMA}.lider destino
                  JOIN {self.SCHEMA}.usuario ud ON ud.uuid = destino.usuario_uuid
                  JOIN {self.SCHEMA}.lider actual ON actual.uuid = c.lider_uuid
                  JOIN {self.SCHEMA}.usuario ua ON ua.uuid = actual.usuario_uuid
                  WHERE destino.uuid = $2
                    AND destino.activo
                    AND ud.agencia_uuid IS NOT DISTINCT FROM ua.agencia_uuid
              )
            """,
            cuadrilla_uuid,
            nuevo_lider_uuid,
        )
        if int(resultado.split()[-1]) != 1:
            return None
        return await self.obtener_por_uuid(cuadrilla_uuid)

    async def actualizar(
        self, cuadrilla_uuid: str, nombre: str, activa: bool
    ) -> CuadrillaResponse | None:
        """Devuelve None si no existe **o** si se intenta archivar con gente.

        Archivada significa vacía: no es un almacén de personas apartadas. Con
        gente dentro, archivarla las sacaba de las listas sin resolver nada, y
        sus equipos seguían prestados a nombre de una cuadrilla que ya no se ve.
        Primero se vacía —dando de baja o moviendo—, después se archiva.

        La condición solo actúa al archivar (`$3 OR ...`): renombrar una
        cuadrilla con gente sigue siendo posible, y desarchivar también.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.cuadrilla c SET nombre = $2, activa = $3
            WHERE c.uuid = $1
              AND ($3::boolean OR NOT EXISTS (
                  SELECT 1 FROM {self.SCHEMA}.persona p
                  WHERE p.cuadrilla_uuid = c.uuid AND p.activo
              ))
            """,
            cuadrilla_uuid,
            nombre,
            activa,
        )
        if int(resultado.split()[-1]) != 1:
            return None
        return await self.obtener_por_uuid(cuadrilla_uuid)


class PersonaRepository(BaseRepository):
    _SELECT = """
        p.uuid, p.cuadrilla_uuid, p.nombre, p.rut, p.correo, p.cargo, p.activo,
        p.usuario_uuid,
        c.nombre AS cuadrilla_nombre, c.lider_uuid, u.agencia_uuid,
        (SELECT COUNT(*) FROM {schema}.asignacion a
          WHERE a.persona_uuid = p.uuid
            AND a.fecha_retorno_lider IS NULL)::int AS asignaciones_activas
    """
    _FROM = """
        FROM {schema}.persona p
        JOIN {schema}.cuadrilla c ON c.uuid = p.cuadrilla_uuid
        JOIN {schema}.lider l ON l.uuid = c.lider_uuid
        JOIN {schema}.usuario u ON u.uuid = l.usuario_uuid
    """

    def _select(self) -> str:
        return self._SELECT.format(schema=self.SCHEMA)

    def _from(self) -> str:
        return self._FROM.format(schema=self.SCHEMA)

    # Estados en los que la línea ya nombra a la persona pero no hay custodia
    # viva que la delate. `pendiente`/`aprobada`: el equipo viaja hacia ella.
    # `devolucion_solicitada`: lo tiene en la mano y bodega aún no lo ha
    # recibido —la custodia se cerró al pedir la devolución—.
    ESTADOS_EN_CAMINO = ("pendiente", "aprobada")
    ESTADOS_SIN_CERRAR = ("pendiente", "aprobada", "devolucion_solicitada")

    def _abiertos(self, persona: str, estados: str) -> str:
        """Subconsulta: artículos que la persona tiene o que van hacia ella.

        Cuatro orígenes: lo que tiene en la mano, lo pedido a su nombre, lo que
        recibiría al completarse una renovación y los traspasos sin resolver.
        """
        return f"""
            SELECT art.codigo
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.articulo art ON art.uuid = sd.articulo_uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            WHERE (sd.persona_uuid = {persona} AND es.nombre = ANY({estados}::text[]))
               OR (sd.reasignar_a_persona_uuid = {persona}
                   AND es.nombre IN ('pendiente', 'aprobada'))
               OR EXISTS (
                   SELECT 1 FROM {self.SCHEMA}.asignacion a
                   WHERE a.solicitud_detalle_uuid = sd.uuid
                     AND a.persona_uuid = {persona}
                     AND a.fecha_retorno_lider IS NULL)
               OR EXISTS (
                   SELECT 1 FROM {self.SCHEMA}.reasignacion r
                   WHERE r.solicitud_detalle_uuid = sd.uuid
                     AND r.persona_destino_uuid = {persona}
                     AND r.fecha_aprobacion IS NULL AND r.fecha_rechazo IS NULL)
        """

    async def articulos_abiertos(self, persona_uuid: str) -> list[str]:
        """Los códigos, para el mensaje. La regla la impone el WHERE."""
        filas = await self.conn.fetch(
            self._abiertos("$1::uuid", "$2") + " ORDER BY art.codigo",
            persona_uuid,
            list(self.ESTADOS_SIN_CERRAR),
        )
        return [f["codigo"] for f in filas]

    @staticmethod
    def mensaje_traslado(nombre: str, abiertos: list[str]) -> str:
        return (
            f"{nombre} tiene artículos sin cerrar: {', '.join(abiertos)}. Son de la "
            "bodega de su agencia actual, así que no puede cambiar de agencia con "
            "ellos. Resuélvelos antes."
        )

    async def obtener_por_usuario(self, usuario_uuid: str) -> PersonaResponse | None:
        """La ficha de una cuenta, esté activa o no. Hay una como mucho."""
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE p.usuario_uuid = $1",
            usuario_uuid,
        )
        return PersonaResponse(**self._to_dict(row)) if row else None

    async def obtener_sin_cuenta_por_correo(self, correo: str) -> PersonaResponse | None:
        """Integrante activo con ese correo que todavía no tiene cuenta."""
        row = await self.conn.fetchrow(
            f"""
            SELECT {self._select()} {self._from()}
            WHERE p.activo AND p.usuario_uuid IS NULL
              AND lower(btrim(p.correo)) = lower(btrim($1))
            """,
            correo,
        )
        return PersonaResponse(**self._to_dict(row)) if row else None

    async def vincular_cuenta(self, persona_uuid: str, usuario_uuid: str) -> None:
        await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.persona SET usuario_uuid = $2
            WHERE uuid = $1 AND usuario_uuid IS NULL
            """,
            persona_uuid,
            usuario_uuid,
        )

    async def copiar_datos_de_cuenta(
        self, usuario_uuid: str, nombre: str, correo: str
    ) -> None:
        """La ficha repite el nombre y el correo de su cuenta, no otros."""
        try:
            await self.conn.execute(
                f"""
                UPDATE {self.SCHEMA}.persona SET nombre = $2, correo = $3
                WHERE usuario_uuid = $1
                """,
                usuario_uuid,
                nombre,
                correo,
            )
        except asyncpg.UniqueViolationError as exc:
            _traducir_choque_de_persona(exc)
            raise

    async def lineas_en_camino(
        self, persona_uuid: str, estados: tuple[str, ...] | None = None
    ) -> list[dict]:
        """Equipos pedidos para esta persona que todavía no le han llegado.

        Están `pendiente` o `aprobada`: aún no existe su asignación, así que no
        salen en ningún listado por persona. Son el punto ciego de la
        desvinculación — equipos viajando hacia alguien que va a dejar de
        existir para el sistema.

        Con `ESTADOS_SIN_CERRAR` cubre además los que ya tiene y está
        devolviendo. Esa lista la usa la baja simple, que exige no tener nada
        pendiente; la desvinculación resuelve los equipos ella misma y por eso
        se queda con la lista corta.
        """
        rows = await self.conn.fetch(
            f"""
            SELECT sd.uuid AS linea_uuid, sd.solicitud_uuid,
                   a.codigo AS articulo_codigo, a.nombre AS articulo_nombre,
                   es.nombre AS estado_nombre, s.referencia
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.articulo a ON a.uuid = sd.articulo_uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
            WHERE sd.persona_uuid = $1
              AND es.nombre = ANY($2::text[])
            ORDER BY s.fecha_solicitud DESC
            """,
            persona_uuid,
            list(estados or self.ESTADOS_EN_CAMINO),
        )
        return [self._to_dict(r) for r in rows]

    async def motivo_no_puede_recibir(self, persona_uuid: str) -> str | None:
        """Por qué el INSERT de `AsignacionRepository.crear` no dejó nacer la
        custodia. Solo el mensaje: la regla la impone aquel WHERE.

        Devuelve None si la ficha sí podía recibir —entonces el rechazo vino de
        otro sitio, típicamente `ux_asignacion_activa`—.
        """
        row = await self.conn.fetchrow(
            f"""
            SELECT p.nombre, p.activo, c.nombre AS cuadrilla, c.activa, l.activo AS lider
            FROM {self.SCHEMA}.persona p
            JOIN {self.SCHEMA}.cuadrilla c ON c.uuid = p.cuadrilla_uuid
            JOIN {self.SCHEMA}.lider l ON l.uuid = c.lider_uuid
            WHERE p.uuid = $1
            """,
            persona_uuid,
        )
        if row is None:
            return "El integrante indicado ya no existe."
        if not row["activo"]:
            return (
                f"«{row['nombre']}» está dado de baja y no puede recibir equipos. "
                "Reactívale primero, o anula la línea."
            )
        if not row["activa"]:
            return (
                f"El equipo «{row['cuadrilla']}» está archivado: nadie de dentro "
                "puede recibir equipos. Desarchívalo primero."
            )
        if not row["lider"]:
            return (
                f"El líder de «{row['cuadrilla']}» está desactivado, así que "
                f"nadie podría mover el equipo de «{row['nombre']}». Asigna el "
                "equipo a un líder activo primero."
            )
        return None

    async def bloquear(self, persona_uuid: str) -> PersonaResponse | None:
        """Toma la ficha hasta el final de la transacción.

        Serializa la desvinculación contra una entrega en curso: sin esto, una
        entrega podría crear una asignación nueva justo después de que la
        desvinculación contara las activas y antes de dar la baja, dejando a un
        integrante inactivo con un equipo en la mano.
        """
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE p.uuid = $1 FOR UPDATE OF p",
            persona_uuid,
        )
        return PersonaResponse(**self._to_dict(row)) if row else None

    async def listar(
        self,
        cuadrilla_uuid: str | None = None,
        lider_uuid: str | None = None,
        agencia_uuid: str | None = None,
        incluir_inactivas: bool = False,
    ) -> list[PersonaResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT {self._select()}
            {self._from()}
            WHERE ($1::uuid IS NULL OR p.cuadrilla_uuid = $1::uuid)
              AND ($2::uuid IS NULL OR c.lider_uuid = $2::uuid)
              AND ($3::uuid IS NULL OR u.agencia_uuid = $3::uuid)
              AND ($4::boolean OR p.activo)
            ORDER BY p.nombre
            """,
            cuadrilla_uuid,
            lider_uuid,
            agencia_uuid,
            incluir_inactivas,
        )
        return [PersonaResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_uuid(self, persona_uuid: str) -> PersonaResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE p.uuid = $1", persona_uuid
        )
        return PersonaResponse(**self._to_dict(row)) if row else None

    async def crear(
        self,
        cuadrilla_uuid: str,
        nombre: str,
        rut: str | None,
        correo: str | None,
        cargo: str | None,
        usuario_uuid: str | None = None,
    ) -> PersonaResponse | None:
        """Alta de integrante. Devuelve None si la cuadrilla no admite gente.

        El `WHERE EXISTS` no es decorativo: apagar un líder ya está prohibido
        si alguna cuadrilla suya tiene gente, pero sin esto se llegaba al mismo
        estado por la puerta de atrás —vaciar la cuadrilla, apagar al líder, y
        volver a meter gente—. El resultado sería el que la otra guarda existe
        para evitar: integrantes con equipos y nadie que pueda moverlos.

        Va en el propio INSERT y no en un `if` previo porque entre comprobar y
        escribir cabe otra petición apagando al líder.
        """
        try:
            uuid_nuevo = await self.conn.fetchval(
                f"""
                INSERT INTO {self.SCHEMA}.persona
                    (cuadrilla_uuid, nombre, rut, correo, cargo, usuario_uuid)
                SELECT $1, $2, $3, $4, $5, $6
                WHERE EXISTS (
                    SELECT 1
                    FROM {self.SCHEMA}.cuadrilla c
                    JOIN {self.SCHEMA}.lider l ON l.uuid = c.lider_uuid
                    WHERE c.uuid = $1 AND c.activa AND l.activo
                )
                RETURNING uuid
                """,
                cuadrilla_uuid,
                nombre,
                rut,
                correo,
                cargo,
                usuario_uuid,
            )
        except asyncpg.UniqueViolationError as exc:
            _traducir_choque_de_persona(exc)
            raise
        if uuid_nuevo is None:
            return None
        creada = await self.obtener_por_uuid(str(uuid_nuevo))
        assert creada is not None
        return creada

    async def cuadrilla_admite_gente(self, cuadrilla_uuid: str) -> tuple[bool, str]:
        """Por qué una cuadrilla no admite integrantes. Solo para el mensaje."""
        row = await self.conn.fetchrow(
            f"""
            SELECT c.activa, l.activo AS lider_activo, u.nombre AS lider_nombre
            FROM {self.SCHEMA}.cuadrilla c
            JOIN {self.SCHEMA}.lider l ON l.uuid = c.lider_uuid
            JOIN {self.SCHEMA}.usuario u ON u.uuid = l.usuario_uuid
            WHERE c.uuid = $1
            """,
            cuadrilla_uuid,
        )
        if row is None:
            return False, "El equipo ya no existe."
        if not row["lider_activo"]:
            return False, (
                f"{row['lider_nombre']} está desactivado, así que nadie podría "
                "gestionar a esta gente ni mover sus equipos. Reactívalo o "
                "traspasa el equipo a otro líder antes de sumar integrantes."
            )
        if not row["activa"]:
            return False, (
                "El equipo está archivado. Vuelve a activarlo antes de sumar "
                "integrantes."
            )
        return True, ""

    async def actualizar(
        self,
        persona_uuid: str,
        cuadrilla_uuid: str,
        nombre: str,
        rut: str | None,
        correo: str | None,
        cargo: str | None,
    ) -> PersonaResponse | None:
        # Mismo EXISTS que en el alta, pero solo cuando hay TRASLADO: mover a
        # alguien a la cuadrilla de un líder apagado es la otra forma de llegar
        # al estado prohibido.
        #
        # Si se queda donde está, no se comprueba nada. Ya vive ahí, y aplicar
        # la guarda a la permanencia impedía hasta corregirle el nombre a quien
        # estuviera en una cuadrilla archivada — que es un estado alcanzable a
        # propósito. La guarda protege el traslado, no la edición.
        #
        # Y a OTRA AGENCIA solo se va con las manos vacías: lo que tiene es de
        # la bodega que se lo prestó, y moverle con ello lo sacaría de su
        # alcance. Cuenta también lo que viene de camino hacia esa persona.
        try:
            resultado = await self.conn.execute(
                f"""
                UPDATE {self.SCHEMA}.persona p
                SET cuadrilla_uuid = $2, nombre = $3, rut = $4, correo = $5, cargo = $6
                WHERE p.uuid = $1
                  AND ($2::uuid = p.cuadrilla_uuid OR EXISTS (
                      SELECT 1
                      FROM {self.SCHEMA}.cuadrilla c
                      JOIN {self.SCHEMA}.lider l ON l.uuid = c.lider_uuid
                      WHERE c.uuid = $2 AND c.activa AND l.activo
                  ))
                  AND (
                      (SELECT COUNT(DISTINCT COALESCE(u.agencia_uuid::text, ''))
                       FROM {self.SCHEMA}.cuadrilla c
                       JOIN {self.SCHEMA}.lider l ON l.uuid = c.lider_uuid
                       JOIN {self.SCHEMA}.usuario u ON u.uuid = l.usuario_uuid
                       WHERE c.uuid IN ($2, p.cuadrilla_uuid)) <= 1
                      OR NOT EXISTS ({self._abiertos("p.uuid", "$7")})
                  )
                """,
                persona_uuid,
                cuadrilla_uuid,
                nombre,
                rut,
                correo,
                cargo,
                list(self.ESTADOS_SIN_CERRAR),
            )
        except asyncpg.UniqueViolationError as exc:
            _traducir_choque_de_persona(exc)
            raise
        if int(resultado.split()[-1]) != 1:
            return None
        return await self.obtener_por_uuid(persona_uuid)

    async def desactivar(self, persona_uuid: str) -> bool:
        """Baja lógica. Nunca DELETE: la ficha está referenciada por el historial
        de asignaciones, y borrarla se llevaría el rastro de quién tuvo qué.

        UPDATE condicional sobre `asignaciones activas = 0`: si a la persona le
        queda algún equipo en la mano, no se desactiva. La regla la impone el
        WHERE, no un `if` previo que otra petición podría adelantar.

        Y sobre las **líneas en camino**, que era el punto ciego: un equipo
        pedido y aprobado todavía no es una custodia, así que la primera
        condición no lo veía. Se daba de baja a la persona, bodega entregaba
        después y el equipo nacía en manos de una ficha inactiva. Es la misma
        comprobación que ya hacía `desvincular`, que aquí faltaba."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.persona p
            SET activo = FALSE
            WHERE p.uuid = $1
              AND p.activo
              AND NOT EXISTS (
                  SELECT 1 FROM {self.SCHEMA}.asignacion a
                  WHERE a.persona_uuid = p.uuid AND a.fecha_retorno_lider IS NULL
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM {self.SCHEMA}.solicitud_detalle sd
                  JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
                  WHERE sd.persona_uuid = p.uuid
                    AND es.nombre = ANY($2::text[])
              )
            """,
            persona_uuid,
            list(self.ESTADOS_SIN_CERRAR),
        )
        return int(resultado.split()[-1]) == 1

    async def desactivar_tras_desvincular(self, persona_uuid: str) -> bool:
        """La baja del final de una desvinculación, que ya resolvió los equipos.

        Es la misma baja lógica pero con **una** condición en vez de dos: aquí
        las custodias acaban de cerrarse en esta misma transacción y las líneas
        han quedado en `devolucion_solicitada` a propósito, esperando a que
        bodega reciba el equipo en mano. La guarda de `desactivar` las vería y
        se bloquearía a sí misma.

        Dos métodos y no un parámetro que apague la guarda: el nombre dice cuál
        de los dos caminos se está tomando, y ninguno de los dos puede relajar
        al otro por descuido.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.persona p
            SET activo = FALSE
            WHERE p.uuid = $1
              AND p.activo
              AND NOT EXISTS (
                  SELECT 1 FROM {self.SCHEMA}.asignacion a
                  WHERE a.persona_uuid = p.uuid AND a.fecha_retorno_lider IS NULL
              )
            """,
            persona_uuid,
        )
        return int(resultado.split()[-1]) == 1

    async def reactivar(self, persona_uuid: str) -> bool:
        """Devolver a alguien de baja es un alta más: su cuadrilla tiene que
        poder recibirlo.

        Sin esta condición, reactivar era la puerta de atrás del andes: si su
        cuadrilla se archivó o su líder se apagó mientras estaba de baja,
        volvería a una cuadrilla que nadie puede gestionar.
        """
        try:
            resultado = await self.conn.execute(
                f"""
                UPDATE {self.SCHEMA}.persona p SET activo = TRUE
                WHERE p.uuid = $1
                  -- Si su cuenta cambió de rol, ya no es integrante de nada.
                  AND (p.usuario_uuid IS NULL OR EXISTS (
                      SELECT 1
                      FROM {self.SCHEMA}.usuario u
                      JOIN {self.SCHEMA}.rol r ON r.uuid = u.rol_uuid
                      WHERE u.uuid = p.usuario_uuid AND r.codigo = $2
                  ))
                  AND EXISTS (
                      SELECT 1
                      FROM {self.SCHEMA}.cuadrilla c
                      JOIN {self.SCHEMA}.lider l ON l.uuid = c.lider_uuid
                      WHERE c.uuid = p.cuadrilla_uuid AND c.activa AND l.activo
                  )
                """,
                persona_uuid,
                CODIGO_TEAM_MEMBER,
            )
        except asyncpg.UniqueViolationError as exc:
            _traducir_choque_de_persona(exc)
            raise
        return int(resultado.split()[-1]) == 1


class AsignacionRepository(BaseRepository):
    # La ficha del equipo se resuelve aquí, en los JOIN, y no con una segunda
    # llamada por artículo: el líder abre varias filas seguidas y una llamada
    # por fila convertiría «ver mi equipo» en N+1 peticiones.
    _SELECT = """
        a.uuid, a.solicitud_detalle_uuid, a.persona_uuid,
        a.fecha_asignacion, a.fecha_retorno_lider, a.descripcion, a.observaciones,
        p.nombre AS persona_nombre, p.cuadrilla_uuid, c.lider_uuid,
        s.agencia_uuid, s.referencia AS solicitud_referencia,
        sd.articulo_uuid, sd.tipo_asignacion, sd.fecha_entrega,
        ({fecha_efectiva}) AS fecha_devolucion_efectiva,
        art.codigo AS articulo_codigo, art.nombre AS articulo_nombre,
        art.numero_serie AS articulo_numero_serie,
        art.marca AS articulo_marca, art.modelo AS articulo_modelo,
        art.anio AS articulo_anio, art.color AS articulo_color,
        art.especificacion AS articulo_especificacion,
        art.condiciones AS articulo_condiciones,
        est.estado AS articulo_estado,
        est.color AS articulo_estado_color,
        est.texto_color AS articulo_estado_texto_color,
        sub.nombre AS subcategoria_nombre,
        cat.nombre AS categoria_nombre,
        art.uuid_relacion,
        art.incluidos,
        -- EL ESTADO DE LA LINEA Y EL TRASPASO PENDIENTE, que hasta hoy solo
        -- salian por la lista del lider. La pantalla pinta las fichas del
        -- lider y las de los integrantes con la MISMA plantilla, asi que los
        -- avisos que dependen de estos campos —«devolucion pedida», «pasa a
        -- Fulano»— aparecian solo en la mitad de las tarjetas. No fallaba
        -- nada: simplemente decia menos de lo que sabia.
        es.nombre AS estado_linea,
        tr.nombre AS traspaso_pendiente_a
    """
    _FROM = """
        FROM {schema}.asignacion a
        JOIN {schema}.persona p ON p.uuid = a.persona_uuid
        JOIN {schema}.cuadrilla c ON c.uuid = p.cuadrilla_uuid
        JOIN {schema}.solicitud_detalle sd ON sd.uuid = a.solicitud_detalle_uuid
        JOIN {schema}.estado_solicitud es ON es.uuid = sd.estado_uuid
        LEFT JOIN LATERAL (
            SELECT pd.nombre
            FROM {schema}.reasignacion r
            JOIN {schema}.persona pd ON pd.uuid = r.persona_destino_uuid
            WHERE r.asignacion_origen_uuid = a.uuid
              AND r.fecha_aprobacion IS NULL
              AND r.fecha_rechazo IS NULL
            LIMIT 1
        ) tr ON TRUE
        JOIN {schema}.solicitud s ON s.uuid = sd.solicitud_uuid
        JOIN {schema}.articulo art ON art.uuid = sd.articulo_uuid
        LEFT JOIN {schema}.estado est ON est.uuid_estado = art.uuid_estado
        LEFT JOIN {schema}.subcategoria sub ON sub.uuid = art.subcategoria_uuid
        LEFT JOIN {schema}.categoria cat ON cat.uuid = sub.categoria_uuid
    """

    def _response_from_row(self, row: asyncpg.Record) -> AsignacionResponse:
        """asyncpg devuelve las columnas jsonb como texto, no como dict.

        Misma conversión que hace ArticuloRepository._response_from_row: si no se
        decodifican, la ficha del equipo llega al front como una cadena JSON en
        vez de un objeto y no se puede recorrer.
        """
        data = self._to_dict(row)

        # Accesorio de kit: tiene relación pero no es el padre (el padre es
        # quien lleva uuids en `incluidos`). Mismo criterio que la cola de
        # bodega. Se deriva aquí y no en el front para que las dos pantallas no
        # puedan discrepar sobre qué es un accesorio.
        incluidos = data.pop("incluidos", None)
        if isinstance(incluidos, str) and incluidos.strip():
            try:
                incluidos = json.loads(incluidos)
            except json.JSONDecodeError:
                incluidos = {}
        if not isinstance(incluidos, dict):
            incluidos = {}
        uuid_relacion = data.pop("uuid_relacion", None)
        es_padre = bool(uuids_de_incluidos(incluidos))
        data["es_accesorio_kit"] = bool(uuid_relacion) and not es_padre

        for key in ("articulo_especificacion", "articulo_condiciones"):
            crudo = data.get(key)
            if isinstance(crudo, str) and crudo.strip():
                try:
                    cargado = json.loads(crudo)
                except json.JSONDecodeError:
                    cargado = {}
                data[key] = cargado if isinstance(cargado, dict) else {}
            elif not isinstance(crudo, dict):
                data[key] = {}
        return AsignacionResponse(**data)

    def _select(self) -> str:
        # La fecha vigente sale de la misma expresión que usa la cola de bodega,
        # importada y no copiada: si mañana cambia el cálculo del plazo, no puede
        # quedar una pantalla diciendo una fecha y la otra diciendo otra.
        return self._SELECT.format(
            fecha_efectiva=SolicitudRepository._sql_fecha_efectiva()
        )

    def _from(self) -> str:
        return self._FROM.format(schema=self.SCHEMA)

    async def listar(
        self,
        persona_uuid: str | None = None,
        lider_uuid: str | None = None,
        agencia_uuid: str | None = None,
        solo_activas: bool = False,
    ) -> list[AsignacionResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT {self._select()}
            {self._from()}
            WHERE ($1::uuid IS NULL OR a.persona_uuid = $1::uuid)
              AND ($2::uuid IS NULL OR c.lider_uuid = $2::uuid)
              AND ($3::uuid IS NULL OR s.agencia_uuid = $3::uuid)
              AND (NOT $4::boolean OR a.fecha_retorno_lider IS NULL)
            ORDER BY a.fecha_asignacion DESC
            """,
            persona_uuid,
            lider_uuid,
            agencia_uuid,
            solo_activas,
        )
        return [self._response_from_row(r) for r in rows]

    async def obtener_por_uuid(self, asignacion_uuid: str) -> AsignacionResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE a.uuid = $1", asignacion_uuid
        )
        return self._response_from_row(row) if row else None

    async def obtener_activa_de_linea(
        self, solicitud_detalle_uuid: str
    ) -> AsignacionResponse | None:
        """Quién tiene ahora mismo el equipo de esta línea de préstamo."""
        row = await self.conn.fetchrow(
            f"""
            SELECT {self._select()} {self._from()}
            WHERE a.solicitud_detalle_uuid = $1 AND a.fecha_retorno_lider IS NULL
            """,
            solicitud_detalle_uuid,
        )
        return self._response_from_row(row) if row else None

    async def crear(
        self,
        solicitud_detalle_uuid: str,
        persona_uuid: str,
        descripcion: str | None = None,
    ) -> str | None:
        """Devuelve el uuid, no el Response: se llama dentro de la transacción de
        entrega, donde aún no interesa releer con todos sus JOIN.

        Si ya hay una asignación abierta sobre la misma línea, el índice parcial
        `ux_asignacion_activa` levanta UniqueViolation — es la garantía de que un
        equipo no esté en dos manos a la vez.

        `INSERT ... SELECT ... WHERE EXISTS` y no `VALUES`: aquí nace toda
        custodia, así que es el sitio donde comprobar que quien la recibe puede
        tenerla. La ficha activa, en una cuadrilla activa, de un líder activo.

        Sin esta condición había un camino que no necesitaba ni concurrencia:
        se pedía un equipo para alguien, bodega aprobaba, se le daba de baja
        —permitido, porque todavía no tenía nada en la mano— y la entrega
        posterior le creaba la custodia igual. El equipo quedaba a nombre de
        una ficha que ya no sale en ningún listado, y con ella fuera de la
        cuenta la cuadrilla se podía archivar y su líder apagar.

        Devuelve None en vez de levantar: los dos llamadores están dentro de una
        transacción que revierte entera, y así pueden releer para decir por qué.
        """
        uuid_nuevo = await self.conn.fetchval(
            f"""
            INSERT INTO {self.SCHEMA}.asignacion
                (solicitud_detalle_uuid, persona_uuid, descripcion)
            SELECT $1, $2, $3
            WHERE EXISTS (
                SELECT 1
                FROM {self.SCHEMA}.persona p
                JOIN {self.SCHEMA}.cuadrilla c ON c.uuid = p.cuadrilla_uuid
                JOIN {self.SCHEMA}.lider l ON l.uuid = c.lider_uuid
                WHERE p.uuid = $2 AND p.activo AND c.activa AND l.activo
            )
            RETURNING uuid
            """,
            solicitud_detalle_uuid,
            persona_uuid,
            descripcion,
        )
        return str(uuid_nuevo) if uuid_nuevo else None

    async def marcar_retorno_lider(
        self, asignacion_uuid: str, observaciones: str | None = None
    ) -> bool:
        """La persona devuelve el equipo al líder — no a bodega.

        Condicional sobre `fecha_retorno_lider IS NULL`: cerrar dos veces la
        misma asignación no hace nada en vez de pisar la fecha original."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.asignacion
            SET fecha_retorno_lider = now(),
                observaciones = COALESCE($2, observaciones)
            WHERE uuid = $1 AND fecha_retorno_lider IS NULL
            """,
            asignacion_uuid,
            observaciones,
        )
        return int(resultado.split()[-1]) == 1

    async def reabrir_ultimo_retorno(self, solicitud_detalle_uuid: str) -> bool:
        """Deshace un cierre de custodia cuando la devolución no se concretó.

        `solicitar_devolucion` cierra la asignación al pedir la devolución, pero
        si bodega rechaza («no llegó»), la línea vuelve a `entregada` y el equipo
        sigue físicamente con el integrante. Sin reabrir la custodia el sistema
        diría que no la tiene nadie.

        Dos guardas, ambas en el WHERE y no en Python:

        - No reabre si la asignación se cerró por una RENOVACIÓN. Ahí el
          integrante entregó el equipo de verdad, porque recibió otro a cambio;
          devolvérselo sería inventar una custodia que ya no existe. El recibo
          en `renovacion` es lo que distingue un caso del otro.
        - No reabre si ya hay una custodia abierta sobre la línea, que es lo que
          impediría `ux_asignacion_activa` de todos modos.
        - No reabre si el portador está DADO DE BAJA. Al desvincularle entregó
          sus equipos al líder; devolvérselos resucitaría una custodia de
          alguien que ya no está en la cuadrilla.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.asignacion
            SET fecha_retorno_lider = NULL
            WHERE uuid = (
                SELECT a.uuid
                FROM {self.SCHEMA}.asignacion a
                WHERE a.solicitud_detalle_uuid = $1
                  AND a.fecha_retorno_lider IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM {self.SCHEMA}.renovacion r
                      WHERE r.asignacion_anterior_uuid = a.uuid
                  )
                  AND EXISTS (
                      SELECT 1 FROM {self.SCHEMA}.persona p
                      WHERE p.uuid = a.persona_uuid AND p.activo
                  )
                ORDER BY a.fecha_retorno_lider DESC
                LIMIT 1
            )
            AND NOT EXISTS (
                SELECT 1 FROM {self.SCHEMA}.asignacion viva
                WHERE viva.solicitud_detalle_uuid = $1
                  AND viva.fecha_retorno_lider IS NULL
            )
            """,
            solicitud_detalle_uuid,
        )
        return int(resultado.split()[-1]) == 1

    async def bloquear(self, asignacion_uuid: str) -> AsignacionResponse | None:
        """Toma la fila y no la suelta hasta el final de la transacción.

        Sin esto, dos entregas simultáneas de renovaciones sobre la misma
        asignación leerían las dos «sigue abierta», y la segunda descubriría el
        conflicto solo al chocar con `ux_renovacion_asignacion_anterior`, ya con
        media entrega escrita. Con el bloqueo se serializan: la segunda espera,
        lee la fila cerrada y aborta antes de tocar nada.
        """
        row = await self.conn.fetchrow(
            f"""
            SELECT {self._select()} {self._from()}
            WHERE a.uuid = $1
            FOR UPDATE OF a
            """,
            asignacion_uuid,
        )
        return self._response_from_row(row) if row else None

    async def listar_activas_por_persona(
        self, persona_uuid: str
    ) -> list[AsignacionResponse]:
        """Lo que hay que resolver antes de desvincular a alguien."""
        return await self.listar(persona_uuid=persona_uuid, solo_activas=True)

    async def contar_activas_por_linea(self, solicitud_detalle_uuid: str) -> int:
        return await self.conn.fetchval(
            f"""
            SELECT COUNT(*)::int FROM {self.SCHEMA}.asignacion
            WHERE solicitud_detalle_uuid = $1 AND fecha_retorno_lider IS NULL
            """,
            solicitud_detalle_uuid,
        )


class RenovacionRepository(BaseRepository):
    """Recibos de renovación. Se escriben una vez y no se actualizan nunca.

    No hay `actualizar` ni `eliminar` a propósito: la tabla registra hechos
    consumados, no estado. Si hiciera falta deshacer una renovación, lo que se
    reabre es la custodia en `asignacion`, que es donde vive el estado.
    """

    _SELECT = """
        r.uuid, r.asignacion_anterior_uuid, r.asignacion_nueva_uuid,
        r.solicitud_detalle_uuid, r.persona_uuid,
        r.articulo_anterior_uuid, r.articulo_nuevo_uuid,
        r.destino_equipo_reemplazado, r.persona_receptora_uuid,
        r.fecha_renovacion, r.bodeguero_uuid, r.motivo,
        p.nombre AS persona_nombre,
        pr.nombre AS persona_receptora_nombre,
        ant.codigo AS articulo_anterior_codigo, ant.nombre AS articulo_anterior_nombre,
        nue.codigo AS articulo_nuevo_codigo, nue.nombre AS articulo_nuevo_nombre,
        s.referencia AS solicitud_referencia,
        s.agencia_uuid,
        c.lider_uuid
    """
    _FROM = """
        FROM {schema}.renovacion r
        JOIN {schema}.persona p ON p.uuid = r.persona_uuid
        JOIN {schema}.cuadrilla c ON c.uuid = p.cuadrilla_uuid
        LEFT JOIN {schema}.persona pr ON pr.uuid = r.persona_receptora_uuid
        JOIN {schema}.articulo ant ON ant.uuid = r.articulo_anterior_uuid
        JOIN {schema}.articulo nue ON nue.uuid = r.articulo_nuevo_uuid
        JOIN {schema}.solicitud_detalle sd ON sd.uuid = r.solicitud_detalle_uuid
        JOIN {schema}.solicitud s ON s.uuid = sd.solicitud_uuid
    """

    def _from(self) -> str:
        return self._FROM.format(schema=self.SCHEMA)

    async def registrar(
        self,
        *,
        asignacion_anterior_uuid: str,
        asignacion_nueva_uuid: str | None,
        solicitud_detalle_uuid: str,
        persona_uuid: str,
        articulo_anterior_uuid: str,
        articulo_nuevo_uuid: str,
        destino_equipo_reemplazado: str,
        persona_receptora_uuid: str | None,
        bodeguero_uuid: str | None,
        motivo: str | None = None,
    ) -> str:
        """Escribe el recibo. Se llama DENTRO de la transacción de entrega.

        Si `ux_renovacion_asignacion_anterior` levanta UniqueViolation es que
        algo intentó aplicar dos veces la misma renovación: la entrega entera
        hace rollback, que es justo lo que debe pasar.
        """
        return str(
            await self.conn.fetchval(
                f"""
                INSERT INTO {self.SCHEMA}.renovacion
                    (asignacion_anterior_uuid, asignacion_nueva_uuid,
                     solicitud_detalle_uuid, persona_uuid,
                     articulo_anterior_uuid, articulo_nuevo_uuid,
                     destino_equipo_reemplazado, persona_receptora_uuid,
                     bodeguero_uuid, motivo)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                RETURNING uuid
                """,
                asignacion_anterior_uuid,
                asignacion_nueva_uuid,
                solicitud_detalle_uuid,
                persona_uuid,
                articulo_anterior_uuid,
                articulo_nuevo_uuid,
                destino_equipo_reemplazado,
                persona_receptora_uuid,
                bodeguero_uuid,
                motivo,
            )
        )

    async def listar(
        self,
        persona_uuid: str | None = None,
        lider_uuid: str | None = None,
        agencia_uuid: str | None = None,
        articulo_uuid: str | None = None,
    ) -> list[RenovacionResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT {self._SELECT}
            {self._from()}
            WHERE ($1::uuid IS NULL OR r.persona_uuid = $1::uuid)
              AND ($2::uuid IS NULL OR c.lider_uuid = $2::uuid)
              AND ($3::uuid IS NULL OR s.agencia_uuid = $3::uuid)
              AND ($4::uuid IS NULL OR r.articulo_anterior_uuid = $4::uuid
                                    OR r.articulo_nuevo_uuid = $4::uuid)
            ORDER BY r.fecha_renovacion DESC
            """,
            persona_uuid,
            lider_uuid,
            agencia_uuid,
            articulo_uuid,
        )
        return [RenovacionResponse(**self._to_dict(r)) for r in rows]


class ReasignacionRepository(BaseRepository):
    """Traspasos internos pendientes de que bodega los evalúe.

    Existe porque la regla es que todo cambio de manos lo evalúa bodega. En una
    renovación eso ya se cumple —bodega aprueba la línea y el destino del equipo
    viejo va dentro—, pero al desvincular a alguien no hay línea que aprobar.
    """

    _SELECT = """
        r.uuid, r.solicitud_detalle_uuid,
        r.persona_origen_uuid, r.persona_destino_uuid,
        r.asignacion_origen_uuid, r.asignacion_destino_uuid,
        r.motivo, r.fecha_solicitud, r.fecha_aprobacion, r.fecha_rechazo,
        r.bodeguero_uuid, r.comentario_bodega,
        po.nombre AS persona_origen_nombre,
        pd.nombre AS persona_destino_nombre,
        pd.cargo AS persona_destino_cargo,
        -- Cuantos equipos tiene YA quien lo va a recibir. Es el dato con el que
        -- bodega decide: si no tiene nada, el traspaso resuelve una necesidad;
        -- si ya tiene, lo probable es que el equipo deba volver a bodega.
        (SELECT COUNT(*)::int
           FROM {schema}.asignacion aq
          WHERE aq.persona_uuid = pd.uuid
            AND aq.fecha_retorno_lider IS NULL) AS persona_destino_equipos,
        sd.articulo_uuid,
        art.codigo AS articulo_codigo,
        art.nombre AS articulo_nombre,
        art.numero_serie AS articulo_numero_serie,
        s.referencia AS solicitud_referencia,
        s.agencia_uuid,
        c.nombre AS cuadrilla_nombre,
        c.lider_uuid,
        u.nombre AS lider_nombre,
        sd.solicitud_uuid,
        art.uuid_relacion,
        art.incluidos
    """
    _FROM = """
        FROM {schema}.reasignacion r
        JOIN {schema}.persona po ON po.uuid = r.persona_origen_uuid
        JOIN {schema}.persona pd ON pd.uuid = r.persona_destino_uuid
        JOIN {schema}.cuadrilla c ON c.uuid = pd.cuadrilla_uuid
        JOIN {schema}.lider l ON l.uuid = c.lider_uuid
        JOIN {schema}.usuario u ON u.uuid = l.usuario_uuid
        JOIN {schema}.solicitud_detalle sd ON sd.uuid = r.solicitud_detalle_uuid
        JOIN {schema}.solicitud s ON s.uuid = sd.solicitud_uuid
        JOIN {schema}.articulo art ON art.uuid = sd.articulo_uuid
    """

    def _select(self) -> str:
        # Lleva {schema} desde que cuenta los equipos del destinatario.
        return self._SELECT.format(schema=self.SCHEMA)

    def _from(self) -> str:
        return self._FROM.format(schema=self.SCHEMA)

    async def crear(
        self,
        *,
        solicitud_detalle_uuid: str,
        persona_origen_uuid: str,
        persona_destino_uuid: str,
        asignacion_origen_uuid: str,
        motivo: str | None = None,
    ) -> str:
        """Deja el traspaso esperando decisión de bodega.

        Si `ux_reasignacion_pendiente_por_linea` levanta UniqueViolation es que
        ese equipo ya tiene un traspaso sin resolver: la operación entera hace
        rollback en vez de dejar dos peticiones que bodega podría aprobar.
        """
        return str(
            await self.conn.fetchval(
                f"""
                INSERT INTO {self.SCHEMA}.reasignacion
                    (solicitud_detalle_uuid, persona_origen_uuid,
                     persona_destino_uuid, asignacion_origen_uuid, motivo)
                VALUES ($1, $2, $3, $4, $5)
                RETURNING uuid
                """,
                solicitud_detalle_uuid,
                persona_origen_uuid,
                persona_destino_uuid,
                asignacion_origen_uuid,
                motivo,
            )
        )

    async def listar(
        self,
        agencia_uuid: str | None = None,
        lider_uuid: str | None = None,
        solo_pendientes: bool = False,
    ) -> list[ReasignacionResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT {self._select()}
            {self._from()}
            WHERE ($1::uuid IS NULL OR s.agencia_uuid = $1::uuid)
              AND ($2::uuid IS NULL OR c.lider_uuid = $2::uuid)
              AND (NOT $3::boolean
                   OR (r.fecha_aprobacion IS NULL AND r.fecha_rechazo IS NULL))
            ORDER BY r.fecha_solicitud DESC
            """,
            agencia_uuid,
            lider_uuid,
            solo_pendientes,
        )
        return [self._response_from_row(r) for r in rows]

    def _response_from_row(self, row: asyncpg.Record) -> ReasignacionResponse:
        """Deriva si el artículo es accesorio de kit, igual que el resto.

        Un accesorio no se evalúa por su cuenta: se resuelve con el equipo
        principal, misma regla que ya rige al aprobar, prorrogar y devolver.
        """
        data = self._to_dict(row)
        incluidos = data.pop("incluidos", None)
        if isinstance(incluidos, str) and incluidos.strip():
            try:
                incluidos = json.loads(incluidos)
            except json.JSONDecodeError:
                incluidos = {}
        if not isinstance(incluidos, dict):
            incluidos = {}
        uuid_relacion = data.pop("uuid_relacion", None)
        es_padre = bool(uuids_de_incluidos(incluidos))
        data["es_accesorio_kit"] = bool(uuid_relacion) and not es_padre
        return ReasignacionResponse(**data)

    async def obtener_por_uuid(self, uuid: str) -> ReasignacionResponse | None:
        row = await self.conn.fetchrow(
            f"SELECT {self._select()} {self._from()} WHERE r.uuid = $1", uuid
        )
        return self._response_from_row(row) if row else None

    async def listar_pendientes_del_kit(
        self, solicitud_uuid: str, articulo_uuids: list[str]
    ) -> list[ReasignacionResponse]:
        """Traspasos sin resolver de las líneas del mismo kit en esa solicitud.

        Se acota a la solicitud porque un kit son las líneas que salieron
        juntas: otro pedido del mismo modelo es otro kit distinto.
        """
        rows = await self.conn.fetch(
            f"""
            SELECT {self._select()}
            {self._from()}
            WHERE sd.solicitud_uuid = $1
              AND sd.articulo_uuid = ANY($2::uuid[])
              AND r.fecha_aprobacion IS NULL
              AND r.fecha_rechazo IS NULL
            ORDER BY art.codigo
            """,
            solicitud_uuid,
            articulo_uuids,
        )
        return [self._response_from_row(r) for r in rows]

    async def aprobar(
        self,
        uuid: str,
        bodeguero_uuid: str,
        asignacion_destino_uuid: str,
        comentario: str | None = None,
    ) -> bool:
        """Condicional sobre «sigue pendiente».

        Dos bodegueros pulsando a la vez no la resuelven dos veces, y el segundo
        no pisa la decisión del primero: su UPDATE no toca ninguna fila.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.reasignacion
            SET fecha_aprobacion = now(),
                bodeguero_uuid = $2,
                asignacion_destino_uuid = $3,
                comentario_bodega = COALESCE($4, comentario_bodega)
            WHERE uuid = $1
              AND fecha_aprobacion IS NULL
              AND fecha_rechazo IS NULL
            """,
            uuid,
            bodeguero_uuid,
            asignacion_destino_uuid,
            comentario,
        )
        return int(resultado.split()[-1]) == 1

    async def rechazar(
        self, uuid: str, bodeguero_uuid: str, comentario: str | None = None
    ) -> bool:
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.reasignacion
            SET fecha_rechazo = now(),
                bodeguero_uuid = $2,
                comentario_bodega = COALESCE($3, comentario_bodega)
            WHERE uuid = $1
              AND fecha_aprobacion IS NULL
              AND fecha_rechazo IS NULL
            """,
            uuid,
            bodeguero_uuid,
            comentario,
        )
        return int(resultado.split()[-1]) == 1

    async def hay_pendiente_de_linea(self, solicitud_detalle_uuid: str) -> bool:
        return bool(
            await self.conn.fetchval(
                f"""
                SELECT EXISTS (
                    SELECT 1 FROM {self.SCHEMA}.reasignacion
                    WHERE solicitud_detalle_uuid = $1
                      AND fecha_aprobacion IS NULL
                      AND fecha_rechazo IS NULL
                )
                """,
                solicitud_detalle_uuid,
            )
        )


class ArticulosDelLiderRepository(BaseRepository):
    """Equipos que están en manos del líder, no de un integrante.

    No salen de `asignacion` porque ahí no hay ninguna fila: una custodia
    siempre es de una persona, y el líder no es una `persona`. Se derivan de lo
    contrario — líneas que bodega le entregó y que ningún integrante tiene
    ahora mismo:

      - las que pidió para sí (nunca llevaron integrante),
      - las que le volvieron al desvincular a alguien,
      - las que un traspaso rechazado dejó en su poder.

    Es el nivel intermedio del modelo de custodia: bodega → líder → integrante.
    Sin esta consulta ese escalón era invisible y los equipos parecían
    desaparecer entre una mano y otra.
    """

    _ESTADOS_EN_PODER = ("entregada", "devolucion_solicitada", "extension_solicitada")

    async def listar(self, lider_uuid: str) -> list[ArticuloDelLiderResponse]:
        rows = await self.conn.fetch(
            f"""
            SELECT
                sd.uuid AS solicitud_detalle_uuid,
                s.referencia AS solicitud_referencia,
                s.agencia_uuid,
                sd.fecha_entrega,
                sd.tipo_asignacion,
                es.nombre AS estado_linea,
                ({SolicitudRepository._sql_fecha_efectiva()}) AS fecha_devolucion_efectiva,
                sd.articulo_uuid,
                art.codigo AS articulo_codigo,
                art.nombre AS articulo_nombre,
                art.numero_serie AS articulo_numero_serie,
                art.marca AS articulo_marca,
                art.modelo AS articulo_modelo,
                art.anio AS articulo_anio,
                art.color AS articulo_color,
                art.especificacion AS articulo_especificacion,
                art.condiciones AS articulo_condiciones,
                est.estado AS articulo_estado,
                est.color AS articulo_estado_color,
                est.texto_color AS articulo_estado_texto_color,
                sub.nombre AS subcategoria_nombre,
                cat.nombre AS categoria_nombre,
                art.uuid_relacion,
                art.incluidos,
                -- POR QUÉ está el equipo en manos del líder. Si
                -- esta consulta no lo distinguiera, un equipo que espera que
                -- bodega autorice un traspaso saldría igual que uno que el líder
                -- pidió para sí. Y no salía en ninguna otra pantalla suya, así
                -- que podía pedir su devolución sin saber que dejaba el
                -- traspaso sin salida.
                pend.persona_destino_nombre AS traspaso_pendiente_a,
                -- DE DÓNDE VIENE. Al pedir la devolución se cierra la custodia
                -- del integrante en el acto —un solo movimiento registrado,
                -- integrante → líder → bodega— y el equipo salta a la fila del
                -- líder. Pero eso NO significa que ya lo tenga en la mano:
                -- puede seguir en el escritorio de quien lo usaba.
                --
                -- La pantalla decía «es del líder» y afirmaba algo que el
                -- sistema no sabe. Con esto puede decir de dónde viene, que sí
                -- es cierto siempre, y el líder sabe a quién ir a buscarlo.
                previo.persona_nombre AS venia_de
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            JOIN {self.SCHEMA}.articulo art ON art.uuid = sd.articulo_uuid
            JOIN {self.SCHEMA}.lider l ON l.usuario_uuid = s.usuario_uuid
            LEFT JOIN {self.SCHEMA}.estado est ON est.uuid_estado = art.uuid_estado
            LEFT JOIN {self.SCHEMA}.subcategoria sub ON sub.uuid = art.subcategoria_uuid
            LEFT JOIN {self.SCHEMA}.categoria cat ON cat.uuid = sub.categoria_uuid
            LEFT JOIN LATERAL (
                SELECT pd.nombre AS persona_destino_nombre
                FROM {self.SCHEMA}.reasignacion r
                JOIN {self.SCHEMA}.persona pd ON pd.uuid = r.persona_destino_uuid
                WHERE r.solicitud_detalle_uuid = sd.uuid
                  AND r.fecha_aprobacion IS NULL
                  AND r.fecha_rechazo IS NULL
                LIMIT 1
            ) pend ON TRUE
            LEFT JOIN LATERAL (
                SELECT pp.nombre AS persona_nombre
                FROM {self.SCHEMA}.asignacion ap
                JOIN {self.SCHEMA}.persona pp ON pp.uuid = ap.persona_uuid
                WHERE ap.solicitud_detalle_uuid = sd.uuid
                  AND ap.fecha_retorno_lider IS NOT NULL
                ORDER BY ap.fecha_retorno_lider DESC
                LIMIT 1
            ) previo ON TRUE
            WHERE l.uuid = $1
              AND es.nombre = ANY($2::text[])
              -- Lo que un integrante tiene AHORA no está en manos del líder.
              AND NOT EXISTS (
                  SELECT 1 FROM {self.SCHEMA}.asignacion a
                  WHERE a.solicitud_detalle_uuid = sd.uuid
                    AND a.fecha_retorno_lider IS NULL
              )
            ORDER BY sd.fecha_entrega DESC NULLS LAST, art.codigo
            """,
            lider_uuid,
            list(self._ESTADOS_EN_PODER),
        )
        return [self._response_from_row(r) for r in rows]

    async def contar(self, lider_uuid: str) -> int:
        return int(
            await self.conn.fetchval(
                f"""
                SELECT COUNT(*)::int
                FROM {self.SCHEMA}.solicitud_detalle sd
                JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
                JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
                JOIN {self.SCHEMA}.lider l ON l.usuario_uuid = s.usuario_uuid
                WHERE l.uuid = $1
                  AND es.nombre = ANY($2::text[])
                  AND NOT EXISTS (
                      SELECT 1 FROM {self.SCHEMA}.asignacion a
                      WHERE a.solicitud_detalle_uuid = sd.uuid
                        AND a.fecha_retorno_lider IS NULL
                  )
                """,
                lider_uuid,
                list(self._ESTADOS_EN_PODER),
            )
            or 0
        )

    def _response_from_row(self, row: asyncpg.Record) -> ArticuloDelLiderResponse:
        """Misma normalización que AsignacionRepository: jsonb a dict y kit derivado."""
        data = self._to_dict(row)

        incluidos = data.pop("incluidos", None)
        if isinstance(incluidos, str) and incluidos.strip():
            try:
                incluidos = json.loads(incluidos)
            except json.JSONDecodeError:
                incluidos = {}
        if not isinstance(incluidos, dict):
            incluidos = {}
        uuid_relacion = data.pop("uuid_relacion", None)
        es_padre = bool(uuids_de_incluidos(incluidos))
        data["es_accesorio_kit"] = bool(uuid_relacion) and not es_padre

        for key in ("articulo_especificacion", "articulo_condiciones"):
            crudo = data.get(key)
            if isinstance(crudo, str) and crudo.strip():
                try:
                    cargado = json.loads(crudo)
                except json.JSONDecodeError:
                    cargado = {}
                data[key] = cargado if isinstance(cargado, dict) else {}
            elif not isinstance(crudo, dict):
                data[key] = {}

        return ArticuloDelLiderResponse(**data)
