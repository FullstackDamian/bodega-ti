from pydantic import BaseModel, EmailStr, Field


class UsuarioCreate(BaseModel):
    nombre: str
    correo: EmailStr
    password: str = Field(..., min_length=8)
    rol_uuid: str
    agencia_uuid: str
    bodega_uuid: str | None = None  # sin uso activo — se ignora en service/repository
    # El equipo, obligatorio para los dos roles que trabajan en uno. Un líder
    # recibe uno nuevo (nombre) o uno que ya existe (uuid); un miembro, solo uuid.
    cuadrilla_nombre: str | None = Field(default=None, max_length=120)
    cuadrilla_uuid: str | None = None


class UsuarioUpdate(BaseModel):
    nombre: str
    correo: EmailStr
    rol_uuid: str
    agencia_uuid: str
    activo: bool
    # Solo si cambia: sin ellos, cada uno se queda en el equipo que tiene.
    cuadrilla_nombre: str | None = Field(default=None, max_length=120)
    cuadrilla_uuid: str | None = None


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
    # Ficha de líder activa, si la tiene.
    lider_uuid: str | None = None
    # Equipo del que es integrante. Nulo en un líder: puede dirigir varios.
    cuadrilla_uuid: str | None = None
    cuadrilla_nombre: str | None = None

    class Config:
        from_attributes = True


class UsuarioConHash(UsuarioResponse):
    """Solo para uso interno del repository/service — nunca sale por la API."""

    password_hash: str
    debe_cambiar_password: bool = False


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
