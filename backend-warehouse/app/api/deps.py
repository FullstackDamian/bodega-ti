"""Dependencias compartidas de autenticación y autorización.

Patrón replicado: get_current_user es la dependencia base (¿quién eres?);
require_role() es un factory que construye guards específicos (¿tienes
permiso?) encadenados sobre la base.
"""

import asyncpg
from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError

from app.core.catalogo import rol_permitido
from app.core.cookies import ACCESS_TOKEN_COOKIE
from app.core.exceptions import CredencialesInvalidasError, PermisoDenegadoError
from app.core.security import decodificar_token

# Re-export deliberado: los routers importan estos ayudantes desde `deps`, que
# es su puerta de entrada natural, y no desde `core.tenant`. Van en `__all__`
# para que ruff no los borre por «no usados» — ya lo hizo una vez.
from app.core.tenant import (
    MSG_AGENCIA_SIN_ACCESO,
    MSG_LIDER_SIN_ACCESO,
    MSG_NO_ES_LIDER,
    agencia_lectura_efectiva,
    assert_agencia_propia,
    assert_alcance_lider,
    assert_gestion_lider,
    es_lider,
    lider_lectura_efectiva,
)
from app.db.db_manager import get_connection

__all__ = [
    "MSG_AGENCIA_SIN_ACCESO",
    "MSG_LIDER_SIN_ACCESO",
    "MSG_NO_ES_LIDER",
    "agencia_lectura_efectiva",
    "assert_agencia_propia",
    "assert_alcance_lider",
    "assert_gestion_lider",
    "es_lider",
    "get_connection",
    "lider_lectura_efectiva",
    "get_current_user",
    "require_role",
]
from app.repositories.agencia_repository import AgenciaRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.usuario import UsuarioEnSesion

_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


async def get_current_user(
    request: Request,
    token: str | None = Depends(_oauth2_scheme),
    conn: asyncpg.Connection = Depends(get_connection),
) -> UsuarioEnSesion:
    raw_token = request.cookies.get(ACCESS_TOKEN_COOKIE) or token
    if not raw_token:
        raise CredencialesInvalidasError()

    try:
        payload = decodificar_token(raw_token, tipo_esperado="access")
    except JWTError:
        raise CredencialesInvalidasError()

    repo = UsuarioRepository(conn)
    usuario = await repo.obtener_por_uuid(payload["sub"])
    if usuario is None or not usuario.activo:
        raise CredencialesInvalidasError()

    agencia_nombre: str | None = None
    agencia_codigo: str | None = None
    if usuario.agencia_uuid:
        agencia = await AgenciaRepository(conn).obtener_por_uuid(usuario.agencia_uuid)
        if agencia is not None:
            agencia_nombre = agencia.nombre
            agencia_codigo = agencia.codigo

    return UsuarioEnSesion(
        uuid=usuario.uuid,
        nombre=usuario.nombre,
        correo=usuario.correo,
        rol=usuario.rol_codigo,
        rol_nombre=usuario.rol_nombre,
        agencia_uuid=usuario.agencia_uuid,
        agencia_nombre=agencia_nombre,
        agencia_codigo=agencia_codigo,
        bodega_uuid=usuario.bodega_uuid,
        debe_cambiar_password=bool(usuario.debe_cambiar_password),
        # Sin consulta extra: viene del mismo SELECT, por LEFT JOIN.
        lider_uuid=usuario.lider_uuid,
    )


def require_role(*roles_permitidos: str):
    """Factory: construye un guard que exige uno de los roles indicados.

    Uso: Depends(require_role("admin", "bodeguero"))
    """

    async def _guard(usuario: UsuarioEnSesion = Depends(get_current_user)) -> UsuarioEnSesion:
        if not rol_permitido(usuario.rol, roles_permitidos):
            raise PermisoDenegadoError()
        return usuario

    return _guard
