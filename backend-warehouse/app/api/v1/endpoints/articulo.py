import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import agencia_lectura_efectiva, assert_agencia_propia, require_role
from app.core.catalogo import ROLES_TODOS
from app.core.exceptions import RecursoNoEncontradoError
from app.db.db_manager import get_connection
from app.repositories.articulo_repository import ArticuloRepository
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.schemas.articulo import (
    ArticuloBusquedaResponse,
    ArticuloCreate,
    ArticuloResponse,
    ArticuloUpdate,
)
from app.schemas.usuario import UsuarioEnSesion
from app.services import articulo_service

router = APIRouter(prefix="/articulos", tags=["articulos"])

_ROLES_LECTURA = ROLES_TODOS
_ROLES_ESCRITURA = ("admin", "bodeguero")


@router.get("", response_model=list[ArticuloResponse])
async def listar_articulos(
    subcategoria_uuid: str | None = Query(default=None),
    bodega_uuid: str | None = Query(default=None),
    agencia_uuid: str | None = Query(default=None),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await ArticuloRepository(conn).listar(
        subcategoria_uuid=subcategoria_uuid,
        bodega_uuid=bodega_uuid,
        agencia_uuid=agencia_uuid,
    )


@router.get(
    "/busqueda",
    response_model=list[ArticuloBusquedaResponse],
    summary="Listado enriquecido desde v_articulo_busqueda",
)
async def buscar_articulos(
    agencia_uuid: str | None = Query(default=None),
    marca: str | None = Query(default=None, description="Filtro parcial ILIKE por marca"),
    bodega_uuid: str | None = Query(default=None),
    categoria_uuid: str | None = Query(default=None),
    subcategoria_uuid: str | None = Query(default=None),
    uuid_estado: str | None = Query(default=None),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await ArticuloRepository(conn).listar_busqueda(
        agencia_uuid=agencia_uuid,
        marca=marca,
        bodega_uuid=bodega_uuid,
        categoria_uuid=categoria_uuid,
        subcategoria_uuid=subcategoria_uuid,
        uuid_estado=uuid_estado,
    )


@router.get(
    "/reporte",
    summary="Descargar PDF de inventario por agencia",
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "Archivo PDF del inventario de la agencia",
        }
    },
)
async def descargar_reporte_inventario(
    agencia_uuid: str = Query(
        ...,
        min_length=1,
        description="UUID de la agencia cuyos artículos se incluirán.",
    ),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_ESCRITURA)),
):
    from app.services import articulo_documento

    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    contenido, nombre = await articulo_documento.generar_reporte_agencia(
        conn,
        usuario,
        agencia_uuid=agencia_uuid,
    )
    return articulo_documento.response_descarga(contenido, nombre)


@router.get("/{articulo_uuid}", response_model=ArticuloResponse)
async def obtener_articulo(
    articulo_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    articulo = await ArticuloRepository(conn).obtener_por_uuid(articulo_uuid)
    if articulo is None:
        raise RecursoNoEncontradoError(f"No existe artículo con uuid {articulo_uuid}")
    assert_agencia_propia(usuario, articulo.agencia_uuid)
    return articulo


@router.post("", response_model=ArticuloResponse, status_code=201)
async def crear_articulo(
    payload: ArticuloCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_ESCRITURA)),
):
    articulo = await articulo_service.crear_articulo(conn, payload, usuario)
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_ARTICULO",
        detalles={
            "articulo_uuid": articulo.uuid,
            "codigo": articulo.codigo,
            "bodega_uuid": articulo.bodega_uuid,
            "subcategoria_uuid": articulo.subcategoria_uuid,
        },
    )
    return articulo


@router.put("/{articulo_uuid}", response_model=ArticuloResponse)
async def actualizar_articulo(
    articulo_uuid: str,
    payload: ArticuloUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_ESCRITURA)),
):
    articulo = await articulo_service.actualizar_articulo(
        conn, articulo_uuid, payload, usuario
    )
    if articulo is None:
        raise RecursoNoEncontradoError(f"No existe artículo con uuid {articulo_uuid}")
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_ARTICULO",
        detalles={
            "articulo_uuid": articulo.uuid,
            "codigo": articulo.codigo,
            "bodega_uuid": articulo.bodega_uuid,
            "subcategoria_uuid": articulo.subcategoria_uuid,
        },
    )
    return articulo
