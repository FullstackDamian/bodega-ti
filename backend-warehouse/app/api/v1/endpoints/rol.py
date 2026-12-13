"""Router de rol: lectura y edición de la etiqueta.

Los roles son cuatro y están en `core/catalogo.py`. Cada uno significa algo en el
código, así que uno nuevo no tendría permisos para nada: por eso no hay alta, y
al editar cambian el nombre y la descripción, nunca el código.
"""

import asyncpg
from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.core.catalogo import ROLES_TODOS
from app.core.exceptions import RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.rol_repository import RolRepository
from app.schemas.rol import RolResponse, RolUpdate
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("", response_model=list[RolResponse])
async def listar_roles(
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role(*ROLES_TODOS)),
):
    return await RolRepository(conn).listar()


@router.get("/{rol_uuid}", response_model=RolResponse)
async def obtener_rol(
    rol_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role(*ROLES_TODOS)),
):
    rol = await RolRepository(conn).obtener_por_uuid(rol_uuid)
    if rol is None:
        raise RecursoNoEncontradoError(f"No existe un rol con uuid {rol_uuid}")
    return rol


@router.put("/{rol_uuid}", response_model=RolResponse)
async def actualizar_rol(
    rol_uuid: str,
    payload: RolUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    resultado = await RolRepository(conn).actualizar(
        rol_uuid, payload.nombre, payload.descripcion
    )
    if resultado is None:
        raise RecursoNoEncontradoError(f"No existe un rol con uuid {rol_uuid}")
    return resultado
