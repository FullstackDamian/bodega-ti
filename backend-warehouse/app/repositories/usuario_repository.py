from app.core.catalogo import CODIGO_TEAM_LEADER
from app.repositories.base import BaseRepository
from app.schemas.usuario import UsuarioConHash, UsuarioResponse


class UsuarioRepository(BaseRepository):
    @property
    def _select_base(self) -> str:
        return f"""
            SELECT u.uuid, u.nombre, u.correo, r.nombre AS rol_nombre,
                   r.codigo AS rol_codigo, r.uuid AS rol_uuid,
                   u.agencia_uuid, u.bodega_uuid, u.activo, u.password_hash,
                   COALESCE(u.debe_cambiar_password, false) AS debe_cambiar_password,
                   l.uuid AS lider_uuid
            FROM {self.SCHEMA}.usuario u
            JOIN {self.SCHEMA}.rol r ON r.uuid = u.rol_uuid
            LEFT JOIN {self.SCHEMA}.lider l
                   ON l.usuario_uuid = u.uuid AND l.activo
        """

    @property
    def _select_publico(self) -> str:
        return f"""
            SELECT u.uuid, u.nombre, u.correo, r.nombre AS rol_nombre,
                   r.codigo AS rol_codigo, r.uuid AS rol_uuid,
                   u.agencia_uuid, u.bodega_uuid, u.activo,
                   l.uuid AS lider_uuid,
                   c.uuid AS cuadrilla_uuid, c.nombre AS cuadrilla_nombre
            FROM {self.SCHEMA}.usuario u
            JOIN {self.SCHEMA}.rol r ON r.uuid = u.rol_uuid
            LEFT JOIN {self.SCHEMA}.lider l
                   ON l.usuario_uuid = u.uuid AND l.activo
            LEFT JOIN {self.SCHEMA}.persona p
                   ON p.usuario_uuid = u.uuid AND p.activo
            LEFT JOIN {self.SCHEMA}.cuadrilla c ON c.uuid = p.cuadrilla_uuid
        """

    async def listar(self, agencia_uuid: str | None = None) -> list[UsuarioResponse]:
        if agencia_uuid:
            rows = await self.conn.fetch(
                f"{self._select_publico} WHERE u.agencia_uuid = $1 ORDER BY u.nombre",
                agencia_uuid,
            )
        else:
            rows = await self.conn.fetch(f"{self._select_publico} ORDER BY u.nombre")
        return [UsuarioResponse(**self._to_dict(r)) for r in rows]

    async def obtener_por_correo(self, correo: str) -> UsuarioConHash | None:
        row = await self.conn.fetchrow(f"{self._select_base} WHERE u.correo = $1", correo)
        return UsuarioConHash(**self._to_dict(row)) if row else None

    async def obtener_por_uuid(self, usuario_uuid: str) -> UsuarioConHash | None:
        row = await self.conn.fetchrow(f"{self._select_base} WHERE u.uuid = $1", usuario_uuid)
        return UsuarioConHash(**self._to_dict(row)) if row else None

    async def obtener_respuesta_por_uuid(self, usuario_uuid: str) -> UsuarioResponse | None:
        row = await self.conn.fetchrow(
            f"{self._select_publico} WHERE u.uuid = $1", usuario_uuid
        )
        return UsuarioResponse(**self._to_dict(row)) if row else None

    async def crear(
        self,
        nombre: str,
        correo: str,
        password_hash: str,
        rol_uuid: str,
        agencia_uuid: str,
    ) -> UsuarioResponse:
        row = await self.conn.fetchrow(
            f"""
            INSERT INTO {self.SCHEMA}.usuario (
                nombre, correo, password_hash, rol_uuid, agencia_uuid, bodega_uuid,
                debe_cambiar_password
            )
            VALUES ($1, $2, $3, $4, $5, NULL, true)
            RETURNING uuid
            """,
            nombre,
            correo,
            password_hash,
            rol_uuid,
            agencia_uuid,
        )
        creado = await self.obtener_respuesta_por_uuid(str(row["uuid"]))
        assert creado is not None
        return creado

    async def actualizar(
        self,
        usuario_uuid: str,
        nombre: str,
        correo: str,
        rol_uuid: str,
        agencia_uuid: str,
        activo: bool,
    ) -> UsuarioResponse | None:
        """Devuelve None si el usuario no existe **o** si apagar su cuenta
        dejaría gente sin líder.

        `LiderRepository.desactivar` ya impide apagar la ficha de un líder con
        integrantes, pero apagar la **cuenta** llegaba al mismo estado por otra
        puerta: no puede iniciar sesión, su ficha sigue encendida, y los equipos
        de su cuadrilla se quedan sin nadie que pueda moverlos —ni él, que no
        entra, ni otro líder, que no es suya—.

        Tres reglas, y las tres sobre el mismo hecho —este usuario es un líder
        activo con gente a su cargo—, porque esta pantalla llegaba al estado
        prohibido por tres caminos distintos:

        - **Apagar la cuenta.** No puede entrar, su ficha sigue encendida, y los
          equipos de su cuadrilla se quedan sin nadie que pueda moverlos —ni él,
          que no entra, ni otro líder, que no es suya—.
        - **Cambiarle la agencia.** Se lleva consigo la cuadrilla, sus
          integrantes y los equipos que tienen, fuera de la agencia donde bodega
          los prestó. `traspasar_cuadrilla` lo prohíbe con un mensaje explícito;
          por aquí pasaba en silencio.
        - **Cambiarle el rol a cualquier otro.** `habilitar_lider` solo admite
          Team Leader, y esta era la vuelta por detrás: un «admin» o un «Team
          Member» con cuadrilla, integrantes y equipos colgando.

        Las dos primeras solo actúan sobre el cambio (`$6 OR ...`,
        `$5 IS NOT DISTINCT FROM ...`): renombrar o corregir el correo de un
        líder con gente sigue siendo posible, que es lo que se hace a diario.

        El CTE existe para no repetir tres veces el mismo EXISTS y para que cada
        regla se lea en una línea.
        """
        row = await self.conn.fetchrow(
            f"""
            WITH ficha AS (
                SELECT
                    EXISTS (
                        SELECT 1 FROM {self.SCHEMA}.lider l
                        WHERE l.usuario_uuid = $1 AND l.activo
                    ) AS es_lider,
                    EXISTS (
                        SELECT 1
                        FROM {self.SCHEMA}.lider l
                        JOIN {self.SCHEMA}.cuadrilla c ON c.lider_uuid = l.uuid
                        JOIN {self.SCHEMA}.persona p
                          ON p.cuadrilla_uuid = c.uuid AND p.activo
                        WHERE l.usuario_uuid = $1 AND l.activo
                    ) AS dirige_gente,
                    -- Equipos en SU PROPIA mano. `dirige_gente` cuenta personas,
                    -- y el líder no es una: cuando bodega le entrega algo sin
                    -- destinatario, o cuando un traspaso está a medio resolver,
                    -- el artículo está con él y NO hay fila en `asignacion`.
                    -- Sin esta condición, un líder con la cuadrilla vacía pero
                    -- con equipos en la mano podía cambiar de agencia y cruzar
                    -- la frontera con artículos de la bodega que se los prestó.
                    -- Se deriva igual que `ArticulosDelLiderRepository`: fuera de
                    -- bodega y sin ningún integrante que los tenga.
                    EXISTS (
                        SELECT 1
                        FROM {self.SCHEMA}.solicitud s
                        JOIN {self.SCHEMA}.solicitud_detalle sd
                          ON sd.solicitud_uuid = s.uuid
                        JOIN {self.SCHEMA}.estado_solicitud es
                          ON es.uuid = sd.estado_uuid
                        WHERE s.usuario_uuid = $1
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
                    ) AS tiene_equipos_en_mano
            )
            UPDATE {self.SCHEMA}.usuario u
            SET nombre = $2, correo = $3, rol_uuid = $4, agencia_uuid = $5, activo = $6
            FROM ficha
            WHERE u.uuid = $1
              -- Apagar la cuenta: ni con gente a cargo ni con equipos propios.
              -- `dirige_gente` cuenta PERSONAS y el líder no es una, asi que
              -- sin la segunda condicion se apagaba la cuenta de alguien que
              -- sostiene articulos: no entra, y nadie mas puede moverlos
              -- porque no son suyos. Es el tercer sitio con el mismo agujero
              -- —los otros son el cambio de agencia y la ficha de
              -- lider— y los tres nacieron de la misma idea equivocada: que
              -- mirar los integrantes bastaba.
              AND ($6::boolean
                   OR NOT (ficha.dirige_gente OR ficha.tiene_equipos_en_mano))
              AND ($5::uuid IS NOT DISTINCT FROM u.agencia_uuid
                   OR NOT (ficha.dirige_gente OR ficha.tiene_equipos_en_mano))
              AND NOT (
                  ficha.es_lider
                  AND EXISTS (
                      SELECT 1 FROM {self.SCHEMA}.rol r
                      WHERE r.uuid = $4 AND r.codigo <> $7
                  )
              )
            RETURNING u.uuid
            """,
            usuario_uuid,
            nombre,
            correo,
            rol_uuid,
            agencia_uuid,
            activo,
            CODIGO_TEAM_LEADER,
        )
        if row is None:
            return None
        return await self.obtener_respuesta_por_uuid(str(row["uuid"]))

    async def motivo_no_actualizable(
        self,
        usuario_uuid: str,
        rol_uuid: str,
        agencia_uuid: str,
        activo: bool,
    ) -> str | None:
        """Cuál de las tres reglas de `actualizar` frenó el UPDATE.

        Solo el mensaje, como `cuadrillas_que_bloquean_baja`: lee lo mismo que
        el WHERE pero después, para poder nombrar el motivo. Devuelve None si
        ninguna aplica —entonces el None de `actualizar` era que el usuario no
        existe—.
        """
        row = await self.conn.fetchrow(
            f"""
            SELECT
                u.agencia_uuid,
                EXISTS (
                    SELECT 1 FROM {self.SCHEMA}.lider l
                    WHERE l.usuario_uuid = u.uuid AND l.activo
                ) AS es_lider,
                EXISTS (
                    SELECT 1 FROM {self.SCHEMA}.rol r
                    WHERE r.uuid = $2 AND r.codigo <> $3
                ) AS deja_de_ser_lider
            FROM {self.SCHEMA}.usuario u
            WHERE u.uuid = $1
            """,
            usuario_uuid,
            rol_uuid,
            CODIGO_TEAM_LEADER,
        )
        if row is None:
            return None

        if row["es_lider"] and row["deja_de_ser_lider"]:
            return (
                "Este usuario es líder, y solo un Team Leader puede dirigir "
                "equipos. Quítale primero la ficha de líder desde «Líderes y "
                "equipos», y después cámbiale el rol."
            )

        bloquean = await self.cuadrillas_que_bloquean_baja(usuario_uuid)
        cambia_agencia = str(row["agencia_uuid"]) != str(agencia_uuid)

        # Sin gente a cargo, pero con artículos en su propia mano. Va aquí y no
        # arriba porque el motivo de la cuadrilla es el que se encuentra
        # primero cuando se dan los dos: vaciar el equipo es el paso previo.
        #
        # Vale para los DOS cambios que la guarda frena por este motivo: mover
        # de agencia y apagar la cuenta. El desenlace es distinto —los saca de
        # la agencia, o los deja sin nadie que pueda moverlos— pero la salida
        # es la misma, y decirlo con el nombre de cada artículo ahorra tener
        # que adivinar cuáles son.
        if not bloquean and (cambia_agencia or not activo) and row["es_lider"]:
            propios = await self.articulos_en_mano_del_lider(usuario_uuid)
            if propios:
                consecuencia = (
                    "Son de la bodega de su agencia actual, así que moverle se "
                    "los llevaría fuera."
                    if cambia_agencia
                    else "Si apagas su cuenta no podría entrar, y nadie más "
                    "podría moverlos porque no son suyos."
                )
                remate = (
                    "cambiarle la agencia." if cambia_agencia else "desactivarlo."
                )
                return (
                    f"Tiene {len(propios)} artículo(s) en su poder: "
                    f"{', '.join(propios)}. {consecuencia} Que los devuelva "
                    f"—o entrégaselos a un integrante— antes de {remate}"
                )

        if not bloquean:
            return None
        equipos = ", ".join(bloquean)

        if not activo:
            return (
                f"Todavía dirige {len(bloquean)} equipo(s) con integrantes: "
                f"{equipos}. Si apagas su cuenta no podría entrar y nadie más "
                "podría mover los artículos de esa gente. Traspasa sus equipos a "
                "otro líder primero."
            )
        if cambia_agencia:
            return (
                f"Cambiarle la agencia se llevaría con él {len(bloquean)} "
                f"equipo(s) con integrantes: {equipos}, y los artículos que esa "
                "gente tiene prestados de su bodega actual. Traspasa esos "
                "equipos a un líder de su agencia antes de moverle."
            )
        return None

    async def articulos_en_mano_del_lider(self, usuario_uuid: str) -> list[str]:
        """Códigos de los artículos que el líder tiene él mismo.

        Solo para el mensaje, igual que `cuadrillas_que_bloquean_baja`: repite
        lo que ya decidió el WHERE, pero después, para poder nombrarlos. Un
        «no puedes» sin decir cuáles obliga a adivinar.
        """
        filas = await self.conn.fetch(
            f"""
            SELECT a.codigo
            FROM {self.SCHEMA}.solicitud s
            JOIN {self.SCHEMA}.solicitud_detalle sd ON sd.solicitud_uuid = s.uuid
            JOIN {self.SCHEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            JOIN {self.SCHEMA}.articulo a ON a.uuid = sd.articulo_uuid
            WHERE s.usuario_uuid = $1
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
            usuario_uuid,
        )
        return [f["codigo"] for f in filas]

    async def cuadrillas_que_bloquean_baja(self, usuario_uuid: str) -> list[str]:
        """Cuadrillas con gente que impiden apagar la cuenta. Solo el mensaje:
        la regla la impone el WHERE de `actualizar`."""
        rows = await self.conn.fetch(
            f"""
            SELECT DISTINCT c.nombre
            FROM {self.SCHEMA}.lider l
            JOIN {self.SCHEMA}.cuadrilla c ON c.lider_uuid = l.uuid
            WHERE l.usuario_uuid = $1
              AND l.activo
              AND EXISTS (
                  SELECT 1 FROM {self.SCHEMA}.persona p
                  WHERE p.cuadrilla_uuid = c.uuid AND p.activo
              )
            ORDER BY c.nombre
            """,
            usuario_uuid,
        )
        return [r["nombre"] for r in rows]

    async def actualizar_perfil(
        self,
        usuario_uuid: str,
        nombre: str,
        correo: str,
    ) -> UsuarioResponse | None:
        row = await self.conn.fetchrow(
            f"""
            UPDATE {self.SCHEMA}.usuario
            SET nombre = $2, correo = $3
            WHERE uuid = $1
            RETURNING uuid
            """,
            usuario_uuid,
            nombre,
            correo,
        )
        if row is None:
            return None
        return await self.obtener_respuesta_por_uuid(str(row["uuid"]))

    async def actualizar_password(self, usuario_uuid: str, password_hash: str) -> bool:
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.usuario
            SET password_hash = $2,
                debe_cambiar_password = false
            WHERE uuid = $1
            """,
            usuario_uuid,
            password_hash,
        )
        return int(resultado.split()[-1]) == 1
