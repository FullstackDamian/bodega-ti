import asyncpg
from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.core.catalogo import es_admin
from app.core.exceptions import PermisoDenegadoError, RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.agencia_config_repository import AgenciaConfigRepository
from app.repositories.agencia_repository import AgenciaRepository
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.schemas.agencia import AgenciaCreate, AgenciaResponse, AgenciaUpdate
from app.schemas.agencia_config import AgenciaConfigResponse, AgenciaConfigUpdate
from app.schemas.usuario import UsuarioEnSesion

router = APIRouter(prefix="/agencias", tags=["agencias"])

_ROLES_LECTURA = ("admin", "bodeguero", "colaborador")
_ROLES_ESCRITURA = ("admin",)
_ROLES_CONFIG = ("admin", "bodeguero")


def _assert_puede_configurar_agencia(usuario: UsuarioEnSesion, agencia_uuid: str) -> None:
    if es_admin(usuario.rol):
        return
    if usuario.agencia_uuid != agencia_uuid:
        raise PermisoDenegadoError()


def _assert_puede_leer_config(usuario: UsuarioEnSesion, agencia_uuid: str) -> None:
    if es_admin(usuario.rol):
        return
    if usuario.agencia_uuid and usuario.agencia_uuid != agencia_uuid:
        raise PermisoDenegadoError()


@router.get("", response_model=list[AgenciaResponse])
async def listar_agencias(
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    return await AgenciaRepository(conn).listar()


@router.get("/{agencia_uuid}", response_model=AgenciaResponse)
async def obtener_agencia(
    agencia_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    agencia = await AgenciaRepository(conn).obtener_por_uuid(agencia_uuid)
    if agencia is None:
        raise RecursoNoEncontradoError(f"No existe agencia con uuid {agencia_uuid}")
    return agencia


@router.post("", response_model=AgenciaResponse, status_code=201)
async def crear_agencia(
    payload: AgenciaCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_ESCRITURA)),
):
    agencia = await AgenciaRepository(conn).crear(
        payload.nombre, payload.codigo, payload.activa
    )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_AGENCIA",
        detalles={
            "agencia_uuid": agencia.uuid,
            "nombre": agencia.nombre,
            "codigo": agencia.codigo,
        },
    )
    return agencia


@router.put("/{agencia_uuid}", response_model=AgenciaResponse)
async def actualizar_agencia(
    agencia_uuid: str,
    payload: AgenciaUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_ESCRITURA)),
):
    agencia = await AgenciaRepository(conn).actualizar(
        agencia_uuid, payload.nombre, payload.codigo, payload.activa
    )
    if agencia is None:
        raise RecursoNoEncontradoError(f"No existe agencia con uuid {agencia_uuid}")
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_AGENCIA",
        detalles={
            "agencia_uuid": agencia.uuid,
            "nombre": agencia.nombre,
            "codigo": agencia.codigo,
            "activa": agencia.activa,
        },
    )
    return agencia


@router.get("/{agencia_uuid}/config", response_model=AgenciaConfigResponse)
async def obtener_config_agencia(
    agencia_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    agencia = await AgenciaRepository(conn).obtener_por_uuid(agencia_uuid)
    if agencia is None:
        raise RecursoNoEncontradoError(f"No existe agencia con uuid {agencia_uuid}")
    _assert_puede_leer_config(usuario, agencia_uuid)
    return await AgenciaConfigRepository(conn).obtener_por_agencia(agencia_uuid)


@router.put("/{agencia_uuid}/config", response_model=AgenciaConfigResponse)
async def actualizar_config_agencia(
    agencia_uuid: str,
    payload: AgenciaConfigUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_CONFIG)),
):
    agencia = await AgenciaRepository(conn).obtener_por_uuid(agencia_uuid)
    if agencia is None:
        raise RecursoNoEncontradoError(f"No existe agencia con uuid {agencia_uuid}")
    _assert_puede_configurar_agencia(usuario, agencia_uuid)

    config = await AgenciaConfigRepository(conn).upsert(
        agencia_uuid,
        payload.plazo_maximo_dias,
        payload.alerta_vencimiento_dias,
        payload.max_equipos_por_solicitud,
        payload.notificar_confirmacion_mail,
    )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_AGENCIA_CONFIG",
        detalles={
            "agencia_uuid": agencia_uuid,
            "plazo_maximo_dias": config.plazo_maximo_dias,
            "alerta_vencimiento_dias": config.alerta_vencimiento_dias,
            "max_equipos_por_solicitud": config.max_equipos_por_solicitud,
            "notificar_confirmacion_mail": config.notificar_confirmacion_mail,
        },
    )
    return config
