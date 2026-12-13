"""La campana: qué le han avisado a quien está mirando, y marcarlo como visto.

**Siempre las propias.** Ninguna ruta acepta un `usuario_uuid`: se toma el de
la sesión. No hay «ver las notificaciones de otro» ni para un admin —no es una
pantalla de auditoría, es la bandeja de cada uno—, así que no hay nada que
comprobar y nada que se pueda pedir mal.

Aquí es donde vive el control de acceso de las notificaciones. Cuando llegue el
WebSocket, ese solo empujará un aviso vacío —«hay algo nuevo»— y el navegador
volverá a pasar por aquí. Si el socket llevara el contenido, esta comprobación
habría que repetirla en el camino del empujón: dos sitios donde acertar, y uno
se quedaría atrás.
"""

import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user
from app.db.db_manager import get_connection
from app.repositories.notificacion_repository import NotificacionRepository
from app.schemas.notificacion import ResumenNotificaciones
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/notificaciones", tags=["notificaciones"])


@router.get(
    "",
    response_model=ResumenNotificaciones,
    summary="Mis notificaciones",
    description=(
        "Los avisos del usuario en sesión, del más reciente al más antiguo, "
        "con el número de los que no ha visto. Cualquier rol: cada uno ve los "
        "suyos."
    ),
)
async def listar_mis_notificaciones(
    incluir_leidas: bool = Query(default=True),
    limite: int = Query(default=50, ge=1, le=200),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(get_current_user),
):
    repo = NotificacionRepository(conn)
    return ResumenNotificaciones(
        sin_leer=await repo.contar_sin_leer(usuario.uuid),
        items=await repo.listar_de_usuario(
            usuario.uuid, incluir_leidas=incluir_leidas, limite=limite
        ),
    )


@router.post(
    "/{notificacion_uuid}/leida",
    summary="Marcar un aviso como visto",
    description=(
        "Idempotente: marcarlo dos veces no pisa la hora en que se vio de "
        "verdad. Si el uuid no es del usuario en sesión, no hace nada."
    ),
)
async def marcar_leida(
    notificacion_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(get_current_user),
):
    # No se distingue «no era tuya» de «ya estaba leída», y es deliberado:
    # decir cuál de las dos confirmaría a quien prueba uuids ajenos que ese
    # uuid existe. Para quien la marca de verdad, el resultado es el mismo.
    cambio = await NotificacionRepository(conn).marcar_leida(
        notificacion_uuid, usuario.uuid
    )
    return {"detail": "Marcada como leída." if cambio else "Ya estaba leída."}


@router.post(
    "/leidas",
    summary="Marcar todos mis avisos como vistos",
    description="Devuelve cuántos cambiaron. Los que ya estaban leídos no se tocan.",
)
async def marcar_todas_leidas(
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(get_current_user),
):
    cuantas = await NotificacionRepository(conn).marcar_todas_leidas(usuario.uuid)
    return {"detail": f"{cuantas} aviso(s) marcados como leídos.", "cambiadas": cuantas}
