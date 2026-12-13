"""El socket que dice «ve a mirar». No lleva datos, y eso es el diseño entero.

    servidor ──{"tipo": "aprobacion"}──▶ navegador ──GET /notificaciones──▶ servidor

El empujón va vacío por dos razones, y las dos pesan:

**Seguridad.** El `GET` es donde se aplica quién eres y qué puedes ver. Si el
socket llevara el contenido, esa comprobación habría que repetirla en el camino
del empujón: dos sitios donde acertar, y uno se quedaría atrás. Así es
como se abren agujeros de permisos.

**Robustez.** Un empujón perdido —socket caído, portátil dormido, reconexión en
curso— cuesta como mucho el siguiente sondeo, porque el dato ya está escrito en
la base. Si el socket llevara el contenido, cada pérdida sería un aviso que no
llega nunca.

El resultado es que el peor caso del tiempo real nunca es «no te enteras», sino
«te enteras un poco más tarde», con suelo en el sondeo del cliente.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.ws_deps import (
    CIERRE_SIN_PERMISO,
    CIERRE_SIN_SESION,
    segundos_hasta_caducar,
    usuario_del_socket,
)
from app.core import avisos_vivos
from app.core.catalogo import CODIGOS_QUE_NO_POSEEN

logger = logging.getLogger("bodega_ti")

router = APIRouter(tags=["notificaciones"])


@router.websocket("/ws/notificaciones")
async def notificaciones_en_vivo(websocket: WebSocket) -> None:
    usuario = await usuario_del_socket(websocket)
    if usuario is None:
        # Se acepta y se cierra en vez de rechazar el handshake: así el cliente
        # recibe un código que puede leer. Un rechazo seco llega al navegador
        # como un cierre anónimo y no sabría si renovar la sesión o rendirse.
        await websocket.accept()
        await websocket.close(code=CIERRE_SIN_SESION, reason="sesion no valida")
        return

    # Bodega y administración SÍ se conectan, aunque su campana no lea la tabla
    # de avisos sino la cola de solicitudes en vivo.
    #
    # Al principio se les cerraba la puerta por eso: «no hay filas que
    # empujarles». Era un razonamiento equivocado — el empujón va vacío, solo
    # dice «vuelve a preguntar», así que no le importa de dónde saque los datos
    # la campana que lo recibe. Mientras estuvieron fuera, bodega se enteraba de
    # una solicitud nueva hasta 45 s después, y abrir la pantalla se la enseñaba
    # al instante: dos caminos al mismo dato, a velocidades distintas.
    #
    # Se registran por AGENCIA porque el destinatario no es una persona: son
    # todos los que atienden esa bodega.
    es_bodega = usuario.rol in CODIGOS_QUE_NO_POSEEN
    if es_bodega and not usuario.agencia_uuid:
        # Un admin sin agencia no pertenece a ninguna cola: no hay a qué
        # suscribirle. Se cierra explicando, en vez de dejar un socket mudo.
        await websocket.accept()
        await websocket.close(
            code=CIERRE_SIN_PERMISO, reason="sin agencia asignada"
        )
        return

    margen = segundos_hasta_caducar(websocket)
    await websocket.accept()
    avisos_vivos.registrar(
        usuario.uuid,
        websocket,
        agencia_uuid=usuario.agencia_uuid if es_bodega else None,
    )
    logger.info("Socket abierto para %s (%s vivos)", usuario.correo,
                avisos_vivos.cuantos_conectados())

    try:
        # El servidor no espera nada del cliente: solo necesita saber cuándo se
        # ha ido. `receive_text` es la forma de enterarse — devuelve al cerrarse.
        escuchar_cierre = asyncio.create_task(websocket.receive_text())
        # Y este es el reloj de la llave. Al vencer, cerramos nosotros con un
        # código que el cliente entiende, en vez de dejar viva una sesión que ya
        # no vale.
        esperar_caducidad = asyncio.create_task(asyncio.sleep(margen or 900))

        terminadas, pendientes = await asyncio.wait(
            {escuchar_cierre, esperar_caducidad},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for tarea in pendientes:
            tarea.cancel()

        # Si se fue el cliente, `receive_text` terminó con WebSocketDisconnect.
        # Hay que recogerla: si nadie la lee, asyncio la apunta como error, y
        # cada pestaña que se cierra parecería un fallo en el log.
        if escuchar_cierre in terminadas:
            escuchar_cierre.result()

        if esperar_caducidad in terminadas:
            await websocket.close(
                code=CIERRE_SIN_SESION, reason="la sesion caduco, vuelve a conectar"
            )
    except WebSocketDisconnect:
        pass
    except Exception:
        # Los manejadores de excepción de la app son ciegos al scope de
        # WebSocket: Starlette ejecuta el handler y descarta la respuesta, así
        # que sin este `except` un fallo aquí no cerraría el socket ni dejaría
        # rastro en ningún log.
        logger.exception("Fallo en el socket de %s", usuario.correo)
    finally:
        avisos_vivos.olvidar(usuario.uuid, websocket)
