import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import require_role
from app.core.exceptions import LiderConCuadrillasError, RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.usuario import (
    UsuarioCreate,
    UsuarioEnSesion,
    UsuarioResponse,
    UsuarioUpdate,
)
from app.services import usuario_service

router = APIRouter(prefix="/usuarios", tags=["usuarios"])


@router.get("", response_model=list[UsuarioResponse])
async def listar_usuarios(
    agencia_uuid: str | None = Query(default=None),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin", "bodeguero")),
):
    return await usuario_service.listar_visibles(conn, usuario, agencia_uuid)


@router.get("/{usuario_uuid}", response_model=UsuarioResponse)
async def obtener_usuario(
    usuario_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin", "bodeguero")),
):
    return await usuario_service.obtener_visible(conn, usuario, usuario_uuid)


@router.post("", response_model=UsuarioResponse, status_code=201)
async def crear_usuario(
    payload: UsuarioCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    creado = await usuario_service.crear_usuario(conn, payload)
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_USUARIO",
        detalles={"usuario_uuid": creado.uuid, "correo": creado.correo},
    )
    return creado


@router.put("/{usuario_uuid}", response_model=UsuarioResponse)
async def actualizar_usuario(
    usuario_uuid: str,
    payload: UsuarioUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    actualizado = await usuario_service.actualizar_usuario(conn, usuario_uuid, payload)
    if actualizado is None:
        # El UPDATE lleva tres condiciones —no dejar gente sin líder al apagar
        # la cuenta, al cambiar de agencia, ni al cambiar el rol—, así que un
        # None puede ser cualquiera de ellas y no que el usuario no exista.
        motivo = await UsuarioRepository(conn).motivo_no_actualizable(
            usuario_uuid=usuario_uuid,
            rol_uuid=payload.rol_uuid,
            agencia_uuid=payload.agencia_uuid,
            activo=payload.activo,
        )
        if motivo:
            raise LiderConCuadrillasError(f"{payload.nombre}: {motivo}")
        raise RecursoNoEncontradoError(f"No existe usuario con uuid {usuario_uuid}")
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_USUARIO",
        detalles={"usuario_uuid": actualizado.uuid, "correo": actualizado.correo},
    )
    return actualizado
