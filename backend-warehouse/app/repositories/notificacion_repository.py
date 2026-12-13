"""Notificaciones: el registro de lo que se le avisó a alguien y cuándo.

Una fila aquí es un **hecho que ocurrió**, no un estado. Esa es la diferencia
con la campana del bodeguero, que deriva de la cola de solicitudes y por tanto
siempre dice la verdad del momento.

Al líder hay que contarle sucesos —«te aprobaron el equipo»—, y los sucesos no
sobreviven en el estado: si bodega aprueba y al día siguiente entrega, la línea
ya no dice «aprobada». Derivándolo, ese aviso se evapora y el líder pudo no
haberlo visto nunca. Por eso se guarda.

**No se guarda el texto**, solo el `tipo` y el puntero a la línea. La frase la
compone la pantalla. Guardarla congelaría el vocabulario del día en que se
escribió la fila, y este proyecto ya renombró «cuadrilla» a «equipo» una vez:
las filas viejas seguirían diciéndolo para siempre.
"""

from __future__ import annotations

from app.core import avisos_vivos
from app.repositories.base import BaseRepository
from app.schemas.notificacion import NotificacionResponse

CANAL_PLATAFORMA = "plataforma"
CANAL_CORREO = "correo"

TIPO_APROBACION = "aprobacion"
TIPO_RECHAZO = "rechazo"
TIPO_RECORDATORIO = "recordatorio_devolucion"
TIPO_VENCIMIENTO = "vencimiento"

# La prórroga tiene la misma forma que la solicitud —el líder pide, bodega
# decide— y tiene que avisar igual: el líder espera ACTIVAMENTE
# una respuesta que él ha pedido.
TIPO_PRORROGA_APROBADA = "prorroga_aprobada"
TIPO_PRORROGA_RECHAZADA = "prorroga_rechazada"

# El peor de los silencios: el líder da el equipo por devuelto, bodega dice que
# no llegó, la custodia se reabre a su nombre y el atraso sigue corriendo. No
# es información que falte, es una creencia falsa que le perjudica.
TIPO_DEVOLUCION_RECHAZADA = "devolucion_rechazada"

# El acuse de recibo. Que solo avisara el rechazo dejaba al líder sin saber si
# el silencio era «todo bien» o «todavía no lo han mirado».
TIPO_DEVOLUCION_CONFIRMADA = "devolucion_confirmada"

# El líder pide pasar un equipo de un integrante a otro y bodega autoriza el
# cambio de manos. El rechazo pesa más: el equipo se queda con el líder, y sin
# aviso sigue creyendo que ya cambió de manos.
TIPO_TRASPASO_APROBADO = "traspaso_aprobado"
TIPO_TRASPASO_RECHAZADO = "traspaso_rechazado"


class NotificacionRepository(BaseRepository):
    """Lo que ve la campana. Solo el canal `plataforma`.

    El canal `correo` comparte tabla pero no pantalla: es el acuse de un envío
    SMTP que todavía no existe. Todas las consultas de aquí lo filtran para que
    el día que se implemente no aparezcan duplicados en la campana.
    """

    _SELECT = """
        n.uuid, n.tipo, n.fecha_envio, n.fecha_leida,
        n.solicitud_detalle_uuid,
        s.uuid AS solicitud_uuid, s.referencia,
        a.codigo AS articulo_codigo, a.nombre AS articulo_nombre,
        es.nombre AS estado_actual
    """
    _FROM = """
        FROM {schema}.notificacion n
        JOIN {schema}.solicitud_detalle sd ON sd.uuid = n.solicitud_detalle_uuid
        JOIN {schema}.solicitud s ON s.uuid = sd.solicitud_uuid
        JOIN {schema}.articulo a ON a.uuid = sd.articulo_uuid
        JOIN {schema}.estado_solicitud es ON es.uuid = sd.estado_uuid
    """

    def _select(self) -> str:
        return self._SELECT

    def _from(self) -> str:
        return self._FROM.format(schema=self.SCHEMA)

    async def crear(self, linea_uuid: str, tipo: str) -> str | None:
        """Escribe el aviso. **El destinatario se deriva, no se pasa.**

        `INSERT ... SELECT` sacando el `usuario_uuid` de la solicitud a la que
        pertenece la línea: así es imposible avisar a quien no pidió el equipo,
        ni siquiera equivocándose al llamar. Es la misma idea que sostiene toda
        la custodia — derivar, no duplicar.

        Devuelve None si la línea no existe. Se llama DENTRO de la transacción
        que aprueba o rechaza: o se decide y se avisa, o no pasa ninguna de las
        dos cosas. Un aviso de algo que no ocurrió sería peor que no avisar.
        """
        uuid_nuevo = await self.conn.fetchval(
            f"""
            INSERT INTO {self.SCHEMA}.notificacion
                (solicitud_detalle_uuid, usuario_uuid, tipo, canal, enviado_ok)
            SELECT sd.uuid, s.usuario_uuid, $2, '{CANAL_PLATAFORMA}', TRUE
            FROM {self.SCHEMA}.solicitud_detalle sd
            JOIN {self.SCHEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
            WHERE sd.uuid = $1
            RETURNING uuid
            """,
            linea_uuid,
            tipo,
        )
        if not uuid_nuevo:
            return None

        # El empujón sale por el mismo camino y en la misma transacción, y eso
        # es toda la gracia: Postgres retiene el `NOTIFY` hasta el commit y lo
        # descarta si hay rollback. Sin escribir nada, queda imposible que el
        # líder reciba el aviso de algo que luego se deshizo.
        #
        # El destinatario se relee de la fila recién escrita en vez de
        # recalcularlo en Python: la fila lo derivó en SQL, y volver a
        # deducirlo aquí abriría la puerta a que las dos verdades se separen.
        destinatario = await self.conn.fetchval(
            f"SELECT usuario_uuid FROM {self.SCHEMA}.notificacion WHERE uuid = $1",
            uuid_nuevo,
        )
        if destinatario:
            await avisos_vivos.avisar(self.conn, str(destinatario), tipo)
        return str(uuid_nuevo)

    async def listar_de_usuario(
        self,
        usuario_uuid: str,
        incluir_leidas: bool = True,
        limite: int = 50,
    ) -> list[NotificacionResponse]:
        """Los avisos de una persona, del más reciente al más antiguo.

        `incluir_leidas` por defecto en True: la campana enseña el historial
        reciente, no solo lo nuevo. El contador de la burbuja sale de contar
        las que no tienen `fecha_leida`.
        """
        filas = await self.conn.fetch(
            f"""
            SELECT {self._select()}
            {self._from()}
            WHERE n.usuario_uuid = $1
              AND n.canal = '{CANAL_PLATAFORMA}'
              AND ($2::boolean OR n.fecha_leida IS NULL)
            ORDER BY n.fecha_envio DESC
            LIMIT $3
            """,
            usuario_uuid,
            incluir_leidas,
            limite,
        )
        return [NotificacionResponse(**self._to_dict(f)) for f in filas]

    async def contar_sin_leer(self, usuario_uuid: str) -> int:
        """El número de la burbuja. Usa `ix_notificacion_sin_leer`."""
        return await self.conn.fetchval(
            f"""
            SELECT COUNT(*)::int FROM {self.SCHEMA}.notificacion n
            WHERE n.usuario_uuid = $1
              AND n.canal = '{CANAL_PLATAFORMA}'
              AND n.fecha_leida IS NULL
            """,
            usuario_uuid,
        )

    async def marcar_leida(self, notificacion_uuid: str, usuario_uuid: str) -> bool:
        """Marca una como vista. Solo la propia.

        `AND n.usuario_uuid = $2` va en el WHERE y no en un `if` del router:
        sin eso, cualquiera con un uuid ajeno podría marcar las de otro. Y
        `fecha_leida IS NULL` lo hace idempotente — marcarla dos veces no pisa
        la hora en que se vio de verdad.
        """
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.notificacion n
            SET fecha_leida = NOW()
            WHERE n.uuid = $1
              AND n.usuario_uuid = $2
              AND n.fecha_leida IS NULL
            """,
            notificacion_uuid,
            usuario_uuid,
        )
        return int(resultado.split()[-1]) == 1

    async def marcar_todas_leidas(self, usuario_uuid: str) -> int:
        """«Marcar todo como leído». Devuelve cuántas cambiaron."""
        resultado = await self.conn.execute(
            f"""
            UPDATE {self.SCHEMA}.notificacion n
            SET fecha_leida = NOW()
            WHERE n.usuario_uuid = $1
              AND n.canal = '{CANAL_PLATAFORMA}'
              AND n.fecha_leida IS NULL
            """,
            usuario_uuid,
        )
        return int(resultado.split()[-1])
