"""Autenticar un WebSocket. Deliberadamente APARTE de `deps.py`.

Son dos trampas distintas, las dos comprobadas ejecutando el código:

**1. `Depends(get_connection)` mata el socket a los cinco segundos.** FastAPI
envuelve el handler entero en un `AsyncExitStack`, así que un generador de
dependencia no se cierra hasta que el handler termina — y el handler de un
socket dura horas. `get_connection` lleva dentro un `asyncio.timeout(5)` que
rodea también su `yield`: ese temporizador queda armado sobre la tarea del
socket y la cancela a los 5 s exactos. Siempre, con un solo usuario, en local.

Y el arreglo evidente —quitar el `timeout`— es el equivocado: convertiría la
muerte a los 5 s en algo peor. Cada socket abierto retendría una conexión del
pool, que tiene 10; con diez pestañas abiertas cae la API entera, login
incluido. La conexión se toma **solo para el saludo** y se suelta.

**2. `get_current_user` no se puede reutilizar.** Declara `request: Request`, y
FastAPI solo rellena ese parámetro `if isinstance(request, Request)`. En una
ruta de socket el objeto es un `WebSocket`, que no hereda de `Request` —los dos
salen de `HTTPConnection`—, así que el parámetro se queda sin rellenar y la
llamada revienta con `TypeError` en el primer intento.

Tampoco vale el `OAuth2PasswordBearer` de `deps.py`: un navegador no puede
poner cabeceras en el handshake de un WebSocket. La cookie sí viaja, porque es
`SameSite=Lax` y el front comparte origen con la API.
"""

from __future__ import annotations

import logging

from fastapi import WebSocket
from jose import JWTError

from app.core.cookies import ACCESS_TOKEN_COOKIE
from app.core.security import decodificar_token
from app.db.db_manager import get_pool
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.usuario import UsuarioEnSesion

logger = logging.getLogger("bodega_ti")

# Códigos de cierre. El 4001 y el 4003 son del rango privado (4000-4999), que
# es el que la norma reserva para la aplicación. El cliente los distingue: con
# 4001 renueva la sesión y reabre; con 4003 no reintenta, porque reintentar no
# va a cambiar nada.
CIERRE_SIN_SESION = 4001
CIERRE_SIN_PERMISO = 4003


async def usuario_del_socket(websocket: WebSocket) -> UsuarioEnSesion | None:
    """Quién está al otro lado, o None si no hay sesión válida.

    Devuelve None en vez de lanzar: los manejadores de excepción de la app son
    ciegos al scope de WebSocket —Starlette ejecuta el handler y **descarta** la
    respuesta—, así que una excepción aquí no cerraría el socket ni dejaría
    rastro. El que llama cierra con un código explícito.
    """
    crudo = websocket.cookies.get(ACCESS_TOKEN_COOKIE)
    if not crudo:
        return None

    try:
        payload = decodificar_token(crudo, tipo_esperado="access")
    except JWTError:
        return None

    # La conexión se toma aquí y se suelta al salir del `async with`. A partir
    # de este punto el socket vive sin tocar la base: puede permitírselo porque
    # el empujón va vacío y el dato lo pide el navegador por REST.
    async with get_pool().acquire() as conn:
        usuario = await UsuarioRepository(conn).obtener_por_uuid(payload["sub"])

    if usuario is None or not usuario.activo:
        return None

    return UsuarioEnSesion(
        uuid=usuario.uuid,
        nombre=usuario.nombre,
        correo=usuario.correo,
        rol=usuario.rol_codigo,
        rol_nombre=usuario.rol_nombre,
        agencia_uuid=usuario.agencia_uuid,
        bodega_uuid=usuario.bodega_uuid,
        debe_cambiar_password=bool(usuario.debe_cambiar_password),
        lider_uuid=usuario.lider_uuid,
    )


def segundos_hasta_caducar(websocket: WebSocket) -> int | None:
    """Cuánto le queda al token, para cerrar el socket cuando venza.

    Un socket no se puede renovar por dentro: nació con una llave y el
    navegador ya no puede mandarle otra. Al vencer se cierra con
    `CIERRE_SIN_SESION` y el cliente renueva la sesión y reabre — cuatro veces
    por hora y sin que el usuario vea nada.

    Dejarlo vivir sería peor que un detalle: un líder desactivado por la mañana
    seguiría recibiendo avisos toda la tarde, que es justo la clase de puerta
    que este proyecto lleva semanas cerrando.
    """
    crudo = websocket.cookies.get(ACCESS_TOKEN_COOKIE)
    if not crudo:
        return None
    try:
        payload = decodificar_token(crudo, tipo_esperado="access")
    except JWTError:
        return None
    expira = payload.get("exp")
    if not expira:
        return None
    from datetime import UTC, datetime

    restante = int(expira - datetime.now(UTC).timestamp())
    # Un margen para que el cierre lo mande el servidor y no lo descubra el
    # cliente con una petición rechazada.
    return max(1, restante - 5)
