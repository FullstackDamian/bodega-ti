from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import agencia_lectura_efectiva, assert_agencia_propia, require_role
from app.core.catalogo import ROLES_TODOS
from app.core.exceptions import RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.categoria_repository import CategoriaRepository
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.schemas.categoria import CategoriaCreate, CategoriaIconoUpdate, CategoriaResponse
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/categorias", tags=["categorias"])

_ROLES_LECTURA = ROLES_TODOS


@router.get("", response_model=list[CategoriaResponse])
async def listar_categorias(
    unicas: bool = Query(default=False),
    agencia_uuid: str | None = Query(default=None),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    filtro = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await CategoriaRepository(conn).listar(
        unicas=unicas,
        agencia_uuid=filtro,
    )


@router.get("/{categoria_uuid}", response_model=CategoriaResponse)
async def obtener_categoria(
    categoria_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    repo = CategoriaRepository(conn)
    categoria = await repo.obtener_por_uuid(categoria_uuid)
    if categoria is None:
        raise RecursoNoEncontradoError(f"No existe categoría con uuid {categoria_uuid}")
    assert_agencia_propia(usuario, await repo.obtener_agencia_uuid(categoria_uuid))
    return categoria


@router.post("", response_model=CategoriaResponse, status_code=201)
async def crear_categoria(
    payload: CategoriaCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    categoria = await CategoriaRepository(conn).crear(
        payload.nombre,
        payload.agencia_uuid,
        payload.icono,
    )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_CATEGORIA",
        detalles={
            "categoria_uuid": categoria.uuid,
            "nombre": categoria.nombre,
            "agencia_uuid": payload.agencia_uuid,
        },
    )
    return categoria


@router.put("/{categoria_uuid}/icono", response_model=CategoriaResponse)
async def cambiar_icono_categoria(
    categoria_uuid: UUID,
    payload: CategoriaIconoUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    categoria = await CategoriaRepository(conn).cambiar_icono(
        str(categoria_uuid), payload.icono
    )
    if categoria is None:
        raise RecursoNoEncontradoError(f"No existe categoría con uuid {categoria_uuid}")
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CAMBIAR_ICONO_CATEGORIA" if payload.icono else "QUITAR_ICONO_CATEGORIA",
        detalles={"categoria_uuid": categoria.uuid, "nombre": categoria.nombre},
    )
    return categoria
