import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import agencia_lectura_efectiva, assert_agencia_propia, require_role
from app.core.catalogo import ROLES_TODOS
from app.core.exceptions import RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.repositories.subcategoria_repository import SubcategoriaRepository
from app.schemas.subcategoria import SubcategoriaCreate, SubcategoriaResponse
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/subcategorias", tags=["subcategorias"])

_ROLES_LECTURA = ROLES_TODOS


@router.get("", response_model=list[SubcategoriaResponse])
async def listar_subcategorias(
    categoria_uuid: str | None = Query(default=None),
    agencia_uuid: str | None = Query(default=None),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    filtro = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await SubcategoriaRepository(conn).listar(
        categoria_uuid=categoria_uuid,
        agencia_uuid=filtro,
    )


@router.get("/{subcategoria_uuid}", response_model=SubcategoriaResponse)
async def obtener_subcategoria(
    subcategoria_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    subcategoria = await SubcategoriaRepository(conn).obtener_por_uuid(subcategoria_uuid)
    if subcategoria is None:
        raise RecursoNoEncontradoError(f"No existe subcategoría con uuid {subcategoria_uuid}")
    assert_agencia_propia(usuario, subcategoria.agencia_uuid)
    return subcategoria


@router.post("", response_model=SubcategoriaResponse, status_code=201)
async def crear_subcategoria(
    payload: SubcategoriaCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    subcategoria = await SubcategoriaRepository(conn).crear(
        payload.nombre,
        payload.categoria_uuid,
    )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_SUBCATEGORIA",
        detalles={
            "subcategoria_uuid": subcategoria.uuid,
            "nombre": subcategoria.nombre,
            "categoria_uuid": subcategoria.categoria_uuid,
            "agencia_uuid": subcategoria.agencia_uuid,
        },
    )
    return subcategoria
