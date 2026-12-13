"""Service de usuario — aquí vive la regla de negocio que dejamos pendiente
en el diccionario de datos: todo usuario (admin, bodeguero, colaborador)
requiere agencia_uuid. bodega_uuid queda sin uso por ahora (columna nullable
en BD). Se validó aquí (capa de aplicación), no con un CHECK/trigger
en la BD — decisión: mantener la regla en un solo lugar legible en Python,
más fácil de ajustar que un trigger SQL si el negocio cambia esta regla.
"""

import asyncpg

from app.core.exceptions import (
    AppError,
    CorreoDuplicadoError,
    RecursoNoEncontradoError,
)
from app.core.security import hash_password
from app.core.tenant import agencia_lectura_efectiva, assert_agencia_propia
from app.repositories.rol_repository import RolRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.usuario import (
    UsuarioCreate,
    UsuarioEnSesion,
    UsuarioResponse,
    UsuarioUpdate,
)


class ReglaDeRolInvalidaError(AppError):
    status_code = 422
    code = "REGLA_ROL_INVALIDA"


async def _validar_reglas_usuario(
    conn: asyncpg.Connection,
    rol_uuid: str,
    agencia_uuid: str | None,
) -> None:
    rol = await RolRepository(conn).obtener_por_uuid(rol_uuid)
    if rol is None:
        raise ReglaDeRolInvalidaError("El rol indicado no existe.")
    if agencia_uuid is None:
        raise ReglaDeRolInvalidaError("Todo usuario requiere una agencia asignada.")


async def listar_visibles(
    conn: asyncpg.Connection,
    usuario: UsuarioEnSesion,
    agencia_uuid: str | None = None,
) -> list[UsuarioResponse]:
    repo = UsuarioRepository(conn)
    return await repo.listar(agencia_uuid=agencia_lectura_efectiva(usuario, agencia_uuid))


async def obtener_visible(
    conn: asyncpg.Connection,
    usuario: UsuarioEnSesion,
    usuario_uuid: str,
) -> UsuarioResponse:
    encontrado = await UsuarioRepository(conn).obtener_respuesta_por_uuid(usuario_uuid)
    if encontrado is None:
        raise RecursoNoEncontradoError(f"No existe usuario con uuid {usuario_uuid}")
    assert_agencia_propia(usuario, encontrado.agencia_uuid)
    return encontrado


async def crear_usuario(conn: asyncpg.Connection, payload: UsuarioCreate) -> UsuarioResponse:
    await _validar_reglas_usuario(conn, payload.rol_uuid, payload.agencia_uuid)

    password_hash = await hash_password(payload.password)

    return await UsuarioRepository(conn).crear(
        nombre=payload.nombre,
        correo=payload.correo,
        password_hash=password_hash,
        rol_uuid=payload.rol_uuid,
        agencia_uuid=payload.agencia_uuid,
    )


async def actualizar_usuario(
    conn: asyncpg.Connection,
    usuario_uuid: str,
    payload: UsuarioUpdate,
) -> UsuarioResponse | None:
    await _validar_reglas_usuario(conn, payload.rol_uuid, payload.agencia_uuid)

    return await UsuarioRepository(conn).actualizar(
        usuario_uuid=usuario_uuid,
        nombre=payload.nombre,
        correo=payload.correo,
        rol_uuid=payload.rol_uuid,
        agencia_uuid=payload.agencia_uuid,
        activo=payload.activo,
    )


async def actualizar_perfil_propio(
    conn: asyncpg.Connection,
    usuario_uuid: str,
    nombre: str,
    correo: str,
) -> UsuarioResponse:
    try:
        actualizado = await UsuarioRepository(conn).actualizar_perfil(
            usuario_uuid,
            nombre.strip(),
            str(correo).strip(),
        )
    except asyncpg.UniqueViolationError:
        raise CorreoDuplicadoError()
    if actualizado is None:
        raise RecursoNoEncontradoError(f"No existe usuario con uuid {usuario_uuid}")
    return actualizado
