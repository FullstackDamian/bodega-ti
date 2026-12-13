from pydantic import BaseModel, EmailStr, Field


class UsuarioCreate(BaseModel):
    nombre: str
    correo: EmailStr
    password: str = Field(..., min_length=8)
    rol_uuid: str
    agencia_uuid: str
    bodega_uuid: str | None = None  # sin uso activo — se ignora en service/repository


class UsuarioUpdate(BaseModel):
    nombre: str
    correo: EmailStr
    rol_uuid: str
    agencia_uuid: str
    activo: bool


class PerfilUpdate(BaseModel):
    """Campos que el usuario autenticado puede editar de su propia cuenta."""

    nombre: str = Field(..., min_length=1)
    correo: EmailStr


class UsuarioResponse(BaseModel):
    uuid: str
    nombre: str
    correo: str
    rol_nombre: str
    rol_codigo: str
    rol_uuid: str
    agencia_uuid: str | None = None
    bodega_uuid: str | None = None
    activo: bool

    class Config:
        from_attributes = True


class UsuarioConHash(UsuarioResponse):
    """Solo para uso interno del repository/service — nunca sale por la API."""

    password_hash: str
    debe_cambiar_password: bool = False
    # Resuelto por LEFT JOIN en el mismo SELECT: nulo si el usuario no es líder
    # o si su ficha de líder está desactivada.
    lider_uuid: str | None = None


class UsuarioEnSesion(BaseModel):
    """Lo que queda disponible en request.state tras pasar por get_current_user."""

    uuid: str
    nombre: str
    correo: str
    rol: str  # codigo estable (admin, bodeguero, team_leader, …)
    rol_nombre: str
    agencia_uuid: str | None = None
    agencia_nombre: str | None = None
    agencia_codigo: str | None = None
    bodega_uuid: str | None = None
    debe_cambiar_password: bool = False
    # Ficha de líder del usuario, si la tiene y está activa. Es lo que permite
    # acotar cuadrillas y personas al líder dueño, no solo a su agencia.
    lider_uuid: str | None = None


class LoginRequest(BaseModel):
    correo: EmailStr
    password: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AuthCookieResponse(BaseModel):
    """Respuesta de login/refresh cuando los tokens viven solo en cookies httpOnly."""

    token_type: str = "bearer"
    detail: str = "Sesión iniciada. Los tokens se entregaron únicamente en cookies."
