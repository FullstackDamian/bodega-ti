import asyncpg
from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.core.catalogo import ROLES_TODOS
from app.db.db_manager import get_connection
from app.repositories.estado_inicial_articulo_repository import (
    EstadoInicialArticuloRepository,
)
from app.schemas.estado_inicial_articulo import EstadoInicialArticuloResponse
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/estados-iniciales", tags=["estados-iniciales"])

_ROLES_LECTURA = ROLES_TODOS


@router.get("", response_model=list[EstadoInicialArticuloResponse])
async def listar_estados_iniciales(
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    return await EstadoInicialArticuloRepository(conn).listar()
