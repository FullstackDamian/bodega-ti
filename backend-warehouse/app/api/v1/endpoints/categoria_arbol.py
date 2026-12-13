import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import agencia_lectura_efectiva, require_role
from app.core.catalogo import ROLES_TODOS
from app.core.exceptions import RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.status_repository import StatusRepository
from app.schemas.categoria_arbol import CategoriaArbolResponse
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/categorias-arbol", tags=["categorias-arbol"])

_ROLES_LECTURA = ROLES_TODOS


@router.get("", response_model=CategoriaArbolResponse)
async def obtener_categorias_arbol(
    agencia_uuid: str = Query(...),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    if not agencia_uuid:
        raise RecursoNoEncontradoError("Indica una agencia para obtener el árbol de categorías.")
    arbol = await StatusRepository(conn).obtener_arbol_por_agencia(agencia_uuid)
    if arbol is None:
        raise RecursoNoEncontradoError(
            f"No existe árbol de categorías para agencia {agencia_uuid}"
        )
    return arbol
