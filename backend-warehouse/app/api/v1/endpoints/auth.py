import asyncpg
from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.core.cookies import apply_auth_cache_headers, clear_auth_cookies, set_auth_cookies
from app.core.exceptions import CredencialesInvalidasError
from app.db.db_manager import get_connection
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.schemas.usuario import (
    AuthCookieResponse,
    PerfilUpdate,
    RefreshTokenRequest,
    UsuarioEnSesion,
)
from app.services import auth_service, usuario_service

router = APIRouter(prefix="/auth", tags=["auth"])


class ChangePasswordRequest(BaseModel):
    password_actual: str = Field(..., min_length=1)
    password_nueva: str = Field(..., min_length=8)


def _finalize_auth_response(response: Response) -> None:
    apply_auth_cache_headers(response)


@router.post("/login", response_model=AuthCookieResponse)
async def login(
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    conn: asyncpg.Connection = Depends(get_connection),
    remember_session: bool = True,
):
    # OAuth2PasswordRequestForm usa "username" — ahí llega el correo.
    tokens = await auth_service.login(conn, correo=form.username, password=form.password)
    set_auth_cookies(
        response,
        tokens.access_token,
        tokens.refresh_token,
        remember_session=remember_session,
    )
    _finalize_auth_response(response)
    return AuthCookieResponse()


@router.post("/refresh", response_model=AuthCookieResponse)
async def refresh(
    request: Request,
    response: Response,
    body: RefreshTokenRequest | None = None,
    conn: asyncpg.Connection = Depends(get_connection),
    remember_session: bool = True,
):
    refresh_token = request.cookies.get("refresh_token")
    if body and body.refresh_token:
        refresh_token = body.refresh_token
    if not refresh_token:
        raise CredencialesInvalidasError()

    tokens = await auth_service.refrescar_token(conn, refresh_token=refresh_token)
    set_auth_cookies(
        response,
        tokens.access_token,
        tokens.refresh_token,
        remember_session=remember_session,
    )
    _finalize_auth_response(response)
    return AuthCookieResponse(
        detail="Sesión renovada. Los tokens se entregaron únicamente en cookies."
    )


@router.get("/me", response_model=UsuarioEnSesion)
async def me(response: Response, usuario: UsuarioEnSesion = Depends(get_current_user)):
    _finalize_auth_response(response)
    return usuario


@router.put("/me", response_model=UsuarioEnSesion)
async def actualizar_me(
    payload: PerfilUpdate,
    response: Response,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(get_current_user),
):
    actualizado = await usuario_service.actualizar_perfil_propio(
        conn,
        usuario.uuid,
        payload.nombre,
        str(payload.correo),
    )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=actualizado.correo,
        accion="ACTUALIZAR_PERFIL",
        detalles={"usuario_uuid": usuario.uuid},
    )
    _finalize_auth_response(response)
    return UsuarioEnSesion(
        uuid=actualizado.uuid,
        nombre=actualizado.nombre,
        correo=actualizado.correo,
        rol=actualizado.rol_codigo,
        rol_nombre=actualizado.rol_nombre,
        agencia_uuid=actualizado.agencia_uuid,
        agencia_nombre=usuario.agencia_nombre,
        agencia_codigo=usuario.agencia_codigo,
        bodega_uuid=actualizado.bodega_uuid,
        debe_cambiar_password=usuario.debe_cambiar_password,
    )


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(get_current_user),
):
    await auth_service.cambiar_password(
        conn,
        usuario_uuid=usuario.uuid,
        password_actual=payload.password_actual,
        password_nueva=payload.password_nueva,
    )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CAMBIAR_PASSWORD",
        detalles={"usuario_uuid": usuario.uuid},
    )
    return {"detail": "Contraseña actualizada correctamente."}


@router.post("/logout")
async def logout(response: Response):
    clear_auth_cookies(response)
    _finalize_auth_response(response)
    return {"detail": "Sesión cerrada."}
