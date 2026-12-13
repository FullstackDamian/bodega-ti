import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import require_role
from app.db.db_manager import get_connection
from app.repositories.log_acceso_repository import LogAccesoRepository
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
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_USUARIO",
        detalles={"usuario_uuid": actualizado.uuid, "correo": actualizado.correo},
    )
    return actualizado
