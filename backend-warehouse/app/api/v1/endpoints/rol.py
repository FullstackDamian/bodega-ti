"""Router de rol — CRUD simple, sin lógica de negocio compleja.

Fíjate en el patrón: el router NUNCA sabe cómo se hace algo — solo recibe,
delega al repository (o service, si hubiera reglas de negocio) y devuelve.
Para "rol" no hace falta capa de service porque no hay reglas de negocio,
solo persistencia — eso también es una decisión consciente, no pereza.
"""

import asyncpg
from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.core.exceptions import RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.rol_repository import RolRepository
from app.schemas.rol import RolCreate, RolResponse
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("", response_model=list[RolResponse])
async def listar_roles(
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role("admin", "bodeguero", "colaborador")),
):
    return await RolRepository(conn).listar()


@router.get("/{rol_uuid}", response_model=RolResponse)
async def obtener_rol(
    rol_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role("admin", "bodeguero", "colaborador")),
):
    rol = await RolRepository(conn).obtener_por_uuid(rol_uuid)
    if rol is None:
        raise RecursoNoEncontradoError(f"No existe un rol con uuid {rol_uuid}")
    return rol


@router.post("", response_model=RolResponse, status_code=201)
async def crear_rol(
    payload: RolCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role("admin")),  # solo admin
):
    return await RolRepository(conn).crear(payload.nombre, payload.descripcion, payload.codigo)


@router.put("/{rol_uuid}", response_model=RolResponse)
async def actualizar_rol(
    rol_uuid: str,
    payload: RolCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    resultado = await RolRepository(conn).actualizar(
        rol_uuid, payload.nombre, payload.descripcion, payload.codigo
    )
    if resultado is None:
        raise RecursoNoEncontradoError(f"No existe un rol con uuid {rol_uuid}")
    return resultado
