import asyncpg

from app.core.exceptions import CredencialesInvalidasError, PasswordIncorrectaError
from app.core.security import (
    crear_access_token,
    crear_refresh_token,
    hash_password,
    verify_password,
)
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.usuario import TokenResponse


async def login(conn: asyncpg.Connection, correo: str, password: str) -> TokenResponse:
    usuario = await UsuarioRepository(conn).obtener_por_correo(correo)
    if usuario is None or not usuario.activo:
        raise CredencialesInvalidasError()

    if not await verify_password(password, usuario.password_hash):
        raise CredencialesInvalidasError()

    return TokenResponse(
        access_token=crear_access_token(usuario.uuid, usuario.rol_codigo),
        refresh_token=crear_refresh_token(usuario.uuid),
    )


async def refrescar_token(conn: asyncpg.Connection, refresh_token: str) -> TokenResponse:
    from jose import JWTError

    from app.core.security import decodificar_token

    try:
        payload = decodificar_token(refresh_token, tipo_esperado="refresh")
    except JWTError:
        raise CredencialesInvalidasError()

    usuario = await UsuarioRepository(conn).obtener_por_uuid(payload["sub"])
    if usuario is None or not usuario.activo:
        raise CredencialesInvalidasError()

    return TokenResponse(
        access_token=crear_access_token(usuario.uuid, usuario.rol_codigo),
        refresh_token=crear_refresh_token(usuario.uuid),
    )


async def cambiar_password(
    conn: asyncpg.Connection,
    *,
    usuario_uuid: str,
    password_actual: str,
    password_nueva: str,
) -> None:
    usuario = await UsuarioRepository(conn).obtener_por_uuid(usuario_uuid)
    if usuario is None or not usuario.activo:
        raise CredencialesInvalidasError()

    if not await verify_password(password_actual, usuario.password_hash):
        raise PasswordIncorrectaError()

    if len(password_nueva) < 8:
        raise PasswordIncorrectaError(
            "La nueva contraseña debe tener al menos 8 caracteres."
        )

    nuevo_hash = await hash_password(password_nueva)
    ok = await UsuarioRepository(conn).actualizar_password(usuario_uuid, nuevo_hash)
    if not ok:
        raise CredencialesInvalidasError()
