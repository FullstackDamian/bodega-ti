"""El empujón en tiempo real: quién está conectado y cómo se avisa entre procesos.

DOS PIEZAS, Y LA SEGUNDA ES LA QUE IMPORTA.

**El registro** es un diccionario en memoria: qué sockets tiene abiertos cada
usuario en *este* proceso. Nada más.

**El aviso entre procesos va por Postgres**, con `LISTEN`/`NOTIFY`. Cada proceso
escucha en un canal; el que resuelve una solicitud publica el uuid del
destinatario; todos lo reciben y cada uno empuja a los suyos.

POR QUÉ POSTGRES Y NO REDIS, NI NADA. No es por escalar —hoy hay un solo
worker—. Es por esto:

    Un `NOTIFY` lanzado dentro de una transacción **solo se entrega si la
    transacción termina bien.** Si algo falla después y se revierte, el aviso
    nunca sale.

Eso resuelve gratis el problema del fantasma: que el líder reciba el empujón de
algo que luego se deshizo, vaya a mirar, y no encuentre nada. No hay que
escribir ninguna lógica de «empujar después del commit» — Postgres ya la trae,
y es la misma doctrina de todo el proyecto: la garantía vive en la base, no en
un `if` de Python.

De regalo, deja de importar cuántos procesos o instancias haya. La suposición
frágil de `workers = 1` desaparece en vez de quedar documentada.

QUÉ VIAJA POR EL CANAL: el uuid del usuario y el tipo, nada más. El socket
nunca lleva datos —el navegador los pide por REST, que es donde viven los
permisos—, así que el `NOTIFY` tampoco los necesita. Su límite de 8000 bytes
sobra de largo.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict

import asyncpg
from fastapi import WebSocket

from app.core.config import settings

logger = logging.getLogger("bodega_ti")

CANAL = "bodega_avisos"

# usuario_uuid -> sockets abiertos de ESE usuario en ESTE proceso.
# Varios porque una persona puede tener el portal en dos pestañas.
_conectados: dict[str, set[WebSocket]] = defaultdict(set)

# agencia_uuid -> sockets de BODEGA y ADMINISTRACIÓN de esa agencia.
#
# Su campana no sale de la tabla de avisos: deriva de la cola de solicitudes en
# vivo. Así que no hay fila que empujarles, pero sí hay algo que decirles —«ha
# entrado una solicitud»— y su campana vuelve a preguntar sola.
#
# Va por agencia y no por usuario porque el destinatario no es una persona: son
# todos los que atienden esa bodega, sean uno o cinco.
_bodega: dict[str, set[WebSocket]] = defaultdict(set)

# 1001 = «going away» del estándar: el servidor se apaga, no es un error
# del cliente. El navegador reconecta solo al volver a levantarse.
CIERRE_POR_APAGADO = 1001

# Conexión dedicada al LISTEN. No sale del pool: asyncpg mantiene el listener
# atado a la conexión, y una del pool volvería a él y dejaría de escuchar.
_escucha: asyncpg.Connection | None = None


def registrar(
    usuario_uuid: str, websocket: WebSocket, agencia_uuid: str | None = None
) -> None:
    """Apunta el socket. Con `agencia_uuid`, además, en la lista de esa bodega."""
    _conectados[usuario_uuid].add(websocket)
    if agencia_uuid:
        _bodega[agencia_uuid].add(websocket)


def olvidar(usuario_uuid: str, websocket: WebSocket) -> None:
    """Quita el socket y, si era el último, la entrada entera.

    Sin borrar la clave vacía el diccionario crecería para siempre con la
    huella de cada usuario que alguna vez se conectó.
    """
    sockets = _conectados.get(usuario_uuid)
    if sockets:
        sockets.discard(websocket)
        if not sockets:
            _conectados.pop(usuario_uuid, None)
    # También de la lista de su bodega, si estaba. Se recorre porque un socket
    # no sabe su agencia al cerrarse, y son pocas.
    for agencia, abiertos in list(_bodega.items()):
        abiertos.discard(websocket)
        if not abiertos:
            _bodega.pop(agencia, None)
    logger.debug("Sockets vivos: %s usuarios", len(_conectados))


async def cerrar_todos() -> None:
    """Cierra todos los sockets vivos. Se llama al apagar la aplicación.

    POR QUÉ EXISTE. Un WebSocket no se cierra solo: mientras siga abierto, el
    apagado ordenado de uvicorn/gunicorn se queda esperando por él. En
    desarrollo eso rompió la recarga en caliente de una forma especialmente
    cruel —el log decía «Reloading...», el reinicio no llegaba nunca, y el
    proceso VIEJO seguía atendiendo, así que un arreglo ya escrito en disco
    parecía no funcionar—. En producción es lo mismo con otro nombre: un
    despliegue que no termina de apagar el proceso anterior.

    Cerrar es responsabilidad de quien abre. El registro de sockets vive aquí,
    así que el cierre también.

    Cada `close()` va en su propio try: un socket que ya murió por su cuenta no
    debe impedir que se cierren los demás.
    """
    vivos = {ws for sockets in _conectados.values() for ws in sockets}
    if not vivos:
        return
    logger.info("Cerrando %s socket(s) por apagado", len(vivos))
    for websocket in vivos:
        try:
            await websocket.close(code=CIERRE_POR_APAGADO)
        except Exception:  # noqa: BLE001 - apagando: nada que reintentar
            logger.debug("Un socket ya estaba cerrado al apagar", exc_info=True)
    _conectados.clear()
    _bodega.clear()


def cuantos_conectados() -> int:
    """Para el health check y las pruebas."""
    return sum(len(s) for s in _conectados.values())


async def avisar(conn: asyncpg.Connection, usuario_uuid: str, tipo: str) -> None:
    """Publica el aviso. Se llama DENTRO de la transacción que decide.

    Que vaya dentro es a propósito y es toda la gracia: Postgres retiene el
    `NOTIFY` hasta el commit y lo descarta si hay rollback.
    """
    await conn.execute(
        "SELECT pg_notify($1, $2)",
        CANAL,
        json.dumps({"usuario_uuid": str(usuario_uuid), "tipo": tipo}),
    )


async def avisar_a_bodega(
    conn: asyncpg.Connection, agencia_uuid: str, tipo: str
) -> None:
    """Empuja a quienes atienden una bodega, no a una persona concreta.

    Su campana no lee la tabla de avisos: deriva de la cola de solicitudes en
    vivo, así que no hay fila que escribirles. Pero el empujón va vacío —solo
    dice «vuelve a preguntar»—, así que sirve igual: no le importa de dónde
    saque los datos la campana que lo recibe.

    Sin esto, bodega se enteraba de una solicitud nueva **hasta 45 segundos**
    después, mientras que abrir la pantalla de Solicitudes se la enseñaba al
    instante. Dos caminos al mismo dato, a velocidades distintas.
    """
    await conn.execute(
        "SELECT pg_notify($1, $2)",
        CANAL,
        json.dumps({"agencia_uuid": str(agencia_uuid), "tipo": tipo}),
    )


async def _al_recibir(_conn, _pid, _canal, carga: str) -> None:
    """Llega un aviso: se reparte a los sockets de este proceso.

    Los fallos se tragan a propósito. Un socket que murió sin avisar haría
    saltar el envío, y perder un empujón cuesta como mucho el siguiente sondeo:
    el dato ya está en la base. Tumbar el listener por eso sí sería grave —
    dejaría a todo el proceso sin tiempo real.
    """
    try:
        datos = json.loads(carga)
        tipo = datos.get("tipo", "novedad")
        # Dos destinatarios posibles: una persona —el líder que pidió algo— o
        # una bodega entera. El que publica elige; aquí solo se reparte.
        if "usuario_uuid" in datos:
            sockets = list(_conectados.get(datos["usuario_uuid"], ()))
        elif "agencia_uuid" in datos:
            sockets = list(_bodega.get(datos["agencia_uuid"], ()))
        else:
            raise KeyError("sin destinatario")
    except (ValueError, KeyError):
        logger.warning("Aviso con formato inesperado: %r", carga[:120])
        return

    if not sockets:
        return

    mensaje = {"tipo": tipo}
    resultados = await asyncio.gather(
        *(ws.send_json(mensaje) for ws in sockets), return_exceptions=True
    )
    fallos = sum(1 for r in resultados if isinstance(r, Exception))
    if fallos:
        logger.debug("%s socket(s) no recibieron el empujón; los cubre el sondeo", fallos)


async def empezar_a_escuchar() -> None:
    """Abre la conexión de escucha. Se llama en el arranque de la app.

    Si falla, la app **arranca igual**. Sin tiempo real el sistema sigue
    entero: el sondeo trae los avisos como hasta ahora. Caerse al arrancar por
    no poder acelerar algo sería cambiar una degradación por una caída.
    """
    global _escucha
    if _escucha is not None:
        return
    try:
        _escucha = await asyncpg.connect(
            host=settings.DB_HOST,
            port=settings.DB_PORT,
            database=settings.DB_NAME,
            user=settings.DB_USER,
            password=settings.DB_PASSWORD,
        )
        await _escucha.add_listener(CANAL, _al_recibir)
        logger.info("Escuchando avisos en el canal «%s»", CANAL)
    except Exception:
        _escucha = None
        logger.exception(
            "No se pudo escuchar el canal de avisos; el tiempo real queda "
            "desactivado y los avisos llegarán por sondeo"
        )


async def dejar_de_escuchar() -> None:
    global _escucha
    if _escucha is None:
        return
    try:
        await _escucha.remove_listener(CANAL, _al_recibir)
        await _escucha.close()
    finally:
        _escucha = None
        logger.info("Canal de avisos cerrado")


def escuchando() -> bool:
    return _escucha is not None
