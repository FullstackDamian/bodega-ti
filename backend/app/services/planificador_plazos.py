"""Avisos de plazo: el préstamo que está por vencer y el que ya venció.

POR QUÉ EXISTE. Los otros ocho avisos nacen de que alguien pulsa algo — bodega
aprueba, el líder pide una prórroga. Estos dos no: nacen de que **pasa el
tiempo**, y el tiempo no dispara transacciones. Sin alguien que mire el reloj,
`v_prestamo_plazos` calculaba `dias_atraso` y ese número no llegaba a ninguna
campana: había que entrar a la pantalla a buscarlo.

Para un sistema cuyo propósito es que no se pierdan los equipos, el aviso de
vencimiento es media razón de ser del módulo de plazos.

LAS DOS REGLAS:

    recordatorio   2 días antes de la fecha prevista
    vencimiento    el día que se pasa, UNA sola vez

Lo de «una sola vez» es deliberado: el equipo sigue saliendo como vencido en la
pantalla, así que el dato no se pierde. Una campana que insiste cada día se
convierte en ruido, y una campana que se ignora no avisa de nada.
"""

from __future__ import annotations

import asyncio
import logging

import asyncpg

from app.core.config import settings
from app.repositories.notificacion_repository import (
    TIPO_RECORDATORIO,
    TIPO_VENCIMIENTO,
    NotificacionRepository,
)

logger = logging.getLogger("bodega_ti")

# Identificador del cerrojo de Postgres. Un número cualquiera, pero FIJO: lo que
# importa es que todos los procesos pidan el mismo.
_CERROJO = 8_427_301


async def _lineas_a_avisar(
    conn: asyncpg.Connection, tipo: str, dias_antes: int
) -> list[str]:
    """Líneas que toca avisar y a las que aún no se avisó de esto.

    LA IDEMPOTENCIA VA EN EL `WHERE`, no en un `if` previo: el `NOT EXISTS`
    contra `notificacion` es lo que impide repetir el aviso, y va en la misma
    consulta que las elige. Si estuviera fuera, dos barridos solapados —o dos
    procesos— avisarían dos veces del mismo equipo.

    `dias_antes = 0` significa «ya vencido»: la fecha prevista quedó atrás.
    """
    esquema = settings.DB_SCHEMA
    if dias_antes > 0:
        # Por vencer: la fecha cae dentro de los próximos N días, sin haber
        # llegado todavía. `CURRENT_DATE` y no `now()` porque un plazo es un
        # día, no un instante: a nadie le importa la hora a la que vence.
        condicion = """
            v.fecha_devolucion_prevista IS NOT NULL
            AND v.fecha_devolucion_prevista::date > CURRENT_DATE
            AND v.fecha_devolucion_prevista::date <= CURRENT_DATE + $2::int
        """
    else:
        # `$2` se menciona aunque no aporte: asyncpg exige que la consulta use
        # todos los parametros que se le pasan, y tener dos listas de argumentos
        # distintas para dos ramas que solo difieren en una condicion se rompe
        # a la primera que alguien toque una de las dos.
        condicion = """
            v.fecha_devolucion_prevista IS NOT NULL
            AND v.fecha_devolucion_prevista::date <= CURRENT_DATE - $2::int
        """

    filas = await conn.fetch(
        f"""
        SELECT v.linea_uuid
        FROM {esquema}.v_prestamo_plazos v
        WHERE v.estado_nombre IN ('entregada', 'extension_solicitada')
          -- REDUNDANTE HOY, y a sabiendas. La vista ya devuelve NULL en
          -- `fecha_devolucion_prevista` cuando la línea es permanente, y arriba
          -- se exige que no sea nula — así que esta condición no filtra nada
          -- que no estuviera filtrado. Lo demostró una prueba de mutación:
          -- quitarla no rompe ninguna prueba.
          --
          -- Se deja porque dice en voz alta la regla de negocio —una asignación
          -- permanente no vence— en el sitio donde se decide a quién avisar, en
          -- vez de dejarla escondida en un CASE de la vista. Si mañana esa vista
          -- cambia, aquí no pasa nada.
          AND v.tipo_asignacion <> 'permanente'
          AND v.fecha_devolucion_real IS NULL
          AND {condicion}
          AND NOT EXISTS (
              SELECT 1
              FROM {esquema}.notificacion n
              WHERE n.solicitud_detalle_uuid = v.linea_uuid
                AND n.tipo = $1
          )
        """,
        tipo,
        dias_antes,
    )
    return [str(f["linea_uuid"]) for f in filas]


async def barrer(conn: asyncpg.Connection) -> dict[str, int]:
    """Un barrido. Devuelve cuántos avisos escribió de cada tipo.

    Se toma un cerrojo de Postgres para que, si algún día corren varios
    workers, solo uno barra. `pg_try_advisory_lock` no espera: si otro lo tiene,
    este barrido se salta y ya volverá dentro de una hora. Esperar sería peor —
    dos procesos haciendo cola para el mismo trabajo inútil.
    """
    tomado = await conn.fetchval("SELECT pg_try_advisory_lock($1)", _CERROJO)
    if not tomado:
        logger.debug("Otro proceso está barriendo los plazos; este turno se salta")
        return {}

    try:
        repo = NotificacionRepository(conn)
        escritos: dict[str, int] = {}
        for tipo, dias in (
            (TIPO_RECORDATORIO, settings.DIAS_AVISO_ANTES_DE_VENCER),
            (TIPO_VENCIMIENTO, 0),
        ):
            lineas = await _lineas_a_avisar(conn, tipo, dias)
            for linea_uuid in lineas:
                # Cada aviso en su propia transacción: uno que falle no debe
                # llevarse por delante los demás, y el NOTIFY de los que sí
                # salieron ya está entregado.
                async with conn.transaction():
                    await repo.crear(linea_uuid, tipo)
            if lineas:
                escritos[tipo] = len(lineas)
                logger.info("Plazos: %s avisos de «%s»", len(lineas), tipo)
        return escritos
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", _CERROJO)


async def bucle(obtener_conexion) -> None:
    """Barre cada cierto tiempo, para siempre.

    `obtener_conexion` es un invocable que devuelve un contexto de conexión —se
    le pasa el pool desde el lifespan— para que este módulo no sepa nada de
    cómo se conecta la aplicación.

    NUNCA levanta hacia arriba. Un fallo barriendo plazos no puede tumbar la
    aplicación: es una tarea de fondo, y el resto del sistema funciona sin ella.
    Se registra y se vuelve a intentar al turno siguiente.
    """
    intervalo = settings.PLAZOS_INTERVALO_MINUTOS * 60
    while True:
        try:
            async with obtener_conexion() as conn:
                await barrer(conn)
        except asyncio.CancelledError:
            # Apagado ordenado: no es un error, y hay que dejarla propagar o la
            # tarea nunca termina y el proceso no se cierra.
            raise
        except Exception:  # noqa: BLE001 - tarea de fondo: registrar y seguir
            logger.exception("Fallo barriendo los plazos; se reintenta luego")
        await asyncio.sleep(intervalo)
