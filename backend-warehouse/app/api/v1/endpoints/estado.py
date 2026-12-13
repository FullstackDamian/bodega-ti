import asyncpg
from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.core.catalogo import ROLES_TODOS
from app.db.db_manager import get_connection
from app.repositories.estado_repository import EstadoRepository
from app.schemas.estado import EstadoResponse
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/estados", tags=["estados"])

_ROLES_LECTURA = ROLES_TODOS


@router.get("", response_model=list[EstadoResponse])
async def listar_estados(
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    return await EstadoRepository(conn).listar()
