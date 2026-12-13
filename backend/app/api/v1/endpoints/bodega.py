import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import agencia_lectura_efectiva, assert_agencia_propia, require_role
from app.core.exceptions import RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.bodega_repository import BodegaRepository
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.schemas.bodega import BodegaCreate, BodegaResponse, BodegaUpdate
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/bodegas", tags=["bodegas"])

_ROLES_LECTURA = ("admin", "bodeguero")
_ROLES_ESCRITURA = ("admin",)


@router.get("", response_model=list[BodegaResponse])
async def listar_bodegas(
    agencia_uuid: str | None = Query(default=None),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    return await BodegaRepository(conn).listar(
        agencia_uuid=agencia_lectura_efectiva(usuario, agencia_uuid)
    )


@router.get("/{bodega_uuid}", response_model=BodegaResponse)
async def obtener_bodega(
    bodega_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    bodega = await BodegaRepository(conn).obtener_por_uuid(bodega_uuid)
    if bodega is None:
        raise RecursoNoEncontradoError(f"No existe bodega con uuid {bodega_uuid}")
    assert_agencia_propia(usuario, bodega.agencia_uuid)
    return bodega


@router.post("", response_model=BodegaResponse, status_code=201)
async def crear_bodega(
    payload: BodegaCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_ESCRITURA)),
):
    bodega = await BodegaRepository(conn).crear(
        payload.nombre,
        payload.agencia_uuid,
        payload.activa,
        payload.direccion,
    )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_BODEGA",
        detalles={
            "bodega_uuid": bodega.uuid,
            "nombre": bodega.nombre,
            "agencia_uuid": bodega.agencia_uuid,
        },
    )
    return bodega


@router.put("/{bodega_uuid}", response_model=BodegaResponse)
async def actualizar_bodega(
    bodega_uuid: str,
    payload: BodegaUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_ESCRITURA)),
):
    bodega = await BodegaRepository(conn).actualizar(
        bodega_uuid,
        payload.nombre,
        payload.agencia_uuid,
        payload.activa,
        payload.direccion,
    )
    if bodega is None:
        raise RecursoNoEncontradoError(f"No existe bodega con uuid {bodega_uuid}")
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_BODEGA",
        detalles={
            "bodega_uuid": bodega.uuid,
            "nombre": bodega.nombre,
            "agencia_uuid": bodega.agencia_uuid,
            "activa": bodega.activa,
        },
    )
    return bodega
