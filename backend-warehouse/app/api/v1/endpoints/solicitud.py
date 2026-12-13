import asyncpg
from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import agencia_lectura_efectiva, require_role
from app.db.db_manager import get_connection
from app.repositories.solicitud_repository import SolicitudRepository
from app.schemas.solicitud import (
    DevolverLineaRequest,
    EntregarLineaRequest,
    LineaColaResponse,
    MovimientoRecienteResponse,
    ProrrogarLineaRequest,
    ResumenSolicitudesResponse,
    SolicitudCreate,
    SolicitudResponse,
)
from app.schemas.usuario import UsuarioEnSesion
from app.services import solicitud_documento, solicitud_service

router = APIRouter(prefix="/solicitudes", tags=["solicitudes"])

_ROLES_LECTURA = ("admin", "bodeguero", "colaborador")
_ROLES_BODEGA = ("admin", "bodeguero")


@router.get(
    "/movimientos-recientes",
    response_model=list[MovimientoRecienteResponse],
    summary="Listar movimientos recientes",
    description=(
        "Últimos hitos de líneas de solicitud de una agencia (evaluación, entrega "
        "o devolución). En la plataforma alimenta el panel de actividad reciente "
        "en Inventario y Movimientos para dar visibilidad operativa sin abrir la cola completa."
    ),
)
async def listar_movimientos_recientes(
    agencia_uuid: str = Query(
        ..., min_length=1, description="UUID de la agencia que se desea consultar."
    ),
    limit: int = Query(
        default=6,
        ge=1,
        le=20,
        description="Cantidad máxima de movimientos que se devolverán.",
    ),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await SolicitudRepository(conn).listar_movimientos_recientes(agencia_uuid, limit)


@router.get(
    "/resumen",
    response_model=ResumenSolicitudesResponse,
    summary="Resumen KPI de movimientos",
    description=(
        "Agrega estadísticas de préstamos contando líneas de "
        "solicitud_detalle según su estado actual: activas (entregada / "
        "devolucion_solicitada), por vencer (plazo ≤ 7 días), vencidas y "
        "devueltas. Sin agencia_uuid = KPIs globales de toda la plataforma; "
        "con agencia_uuid = solo esa agencia. En la plataforma alimenta las "
        "cards del Resumen en Movimientos."
    ),
)
async def resumen_solicitudes(
    agencia_uuid: str | None = Query(
        default=None,
        min_length=1,
        description=(
            "UUID de agencia (opcional). Si se omite, el resumen es global."
        ),
    ),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await solicitud_service.resumen_por_agencia(conn, agencia_uuid)


@router.get(
    "/mias",
    response_model=list[LineaColaResponse],
    summary="Listar mis solicitudes",
    description=(
        "Líneas de solicitud del usuario autenticado. En la plataforma permite "
        "al colaborador (y roles con acceso) revisar pendientes, aprobaciones, "
        "préstamos activos y devoluciones en Mis movimientos / portal."
    ),
)
async def listar_mis_lineas(
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("colaborador", "admin", "bodeguero")),
):
    return await solicitud_service.listar_mis_lineas(conn, usuario)


@router.get(
    "/cola",
    response_model=list[LineaColaResponse],
    summary="Listar cola de solicitudes",
    description=(
        "Cola operativa por agencia (vista plana por línea). En la plataforma "
        "es la bandeja de bodeguero/admin para evaluar, entregar y cerrar "
        "devoluciones de artículos."
    ),
)
async def listar_cola_agencia(
    agencia_uuid: str = Query(
        ..., min_length=1, description="UUID de la agencia cuya cola se consultará."
    ),
    estado: list[str] | None = Query(
        default=None,
        description="Filtrar por nombre de estado_solicitud (ej. pendiente, aprobada)",
    ),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await solicitud_service.listar_cola_agencia(conn, agencia_uuid, estado)


@router.get(
    "/reporte",
    summary="Descargar reporte global PDF de movimientos",
    description=(
        "Genera un PDF horizontal con el listado completo de líneas de solicitud "
        "(filtros opcionales de agencia y estado). Incluye paleta BodegaTI, icono de "
        "marca y logos de agencias en el pie. Registra GENERAR_REPORTE_MOVIMIENTOS "
        "en log_acceso."
    ),
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "Archivo PDF del reporte global",
        }
    },
)
async def descargar_reporte_movimientos(
    agencia_uuid: str | None = Query(
        default=None,
        min_length=1,
        description="UUID de agencia (opcional). Si se omite, incluye todas.",
    ),
    estado: list[str] | None = Query(
        default=None,
        description="Filtrar por nombre de estado_solicitud (repetible).",
    ),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
) -> Response:
    agencia_uuid = agencia_lectura_efectiva(usuario, agencia_uuid)
    contenido, nombre = await solicitud_documento.generar_reporte_global(
        conn,
        usuario,
        agencia_uuid=agencia_uuid,
        estados=estado,
    )
    return solicitud_documento.response_descarga(contenido, nombre)


@router.post(
    "",
    response_model=SolicitudResponse,
    status_code=201,
    summary="Crear una solicitud",
    description=(
        "Confirma el carrito como una solicitud con N líneas y reserva los "
        "artículos (orden de llegada). Persiste motivo, departamento y "
        "notas_adicionales en columnas de texto separadas de la cabecera "
        "(motivo no se concatena). En la plataforma es el punto de entrada "
        "del colaborador para pedir equipo a bodega; si un artículo ya no está "
        "disponible, no se crea la solicitud."
    ),
)
async def crear_solicitud(
    payload: SolicitudCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("colaborador", "admin", "bodeguero")),
):
    return await solicitud_service.crear_solicitud(conn, payload, usuario)


@router.get(
    "/{solicitud_uuid}",
    response_model=SolicitudResponse,
    summary="Obtener una solicitud",
    description=(
        "Detalle de cabecera y líneas (estados y fechas). En la plataforma "
        "sirve para consultar el expediente completo de un pedido antes de "
        "actuar sobre una línea concreta."
    ),
)
async def obtener_solicitud(
    solicitud_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    return await solicitud_service.obtener_solicitud(conn, solicitud_uuid, usuario)


@router.get(
    "/{solicitud_uuid}/documento",
    summary="Descargar documento PDF de solicitud",
    description=(
        "Genera un PDF (cabecera + bloques por línea de artículo) "
        "y lo descarga. Registra la acción en log_acceso "
        "(GENERAR_DOCUMENTO_SOLICITUD)."
    ),
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "Archivo PDF de la solicitud",
        }
    },
)
async def descargar_documento_solicitud(
    solicitud_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
) -> Response:
    contenido, nombre = await solicitud_documento.generar_y_registrar(
        conn, solicitud_uuid, usuario
    )
    return solicitud_documento.response_descarga(contenido, nombre)


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/aprobar",
    response_model=SolicitudResponse,
    summary="Aprobar una línea",
    description=(
        "Aprueba un artículo pendiente; permanece reservado hasta la entrega. "
        "Si es un equipo con kit, también aprueba los accesorios pendientes de "
        "la misma solicitud. En kits, la acción se hace solo desde el padre."
    ),
)
async def aprobar_linea(
    solicitud_uuid: str,
    linea_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await solicitud_service.aprobar_linea(conn, solicitud_uuid, linea_uuid, usuario)


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/rechazar",
    response_model=SolicitudResponse,
    summary="Rechazar una línea",
    description=(
        "Rechaza un artículo pendiente y lo pasa a No disponible. Si es un "
        "equipo con kit, también rechaza los accesorios pendientes de la misma "
        "solicitud. En kits, la acción se hace solo desde el padre."
    ),
)
async def rechazar_linea(
    solicitud_uuid: str,
    linea_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await solicitud_service.rechazar_linea(conn, solicitud_uuid, linea_uuid, usuario)


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/entregar",
    response_model=SolicitudResponse,
    summary="Registrar entrega de una línea",
    description=(
        "Registra la entrega física, fija la devolución prevista y pone el "
        "artículo En uso. En la plataforma formaliza el préstamo activo que "
        "luego alimenta los KPI de movimientos."
    ),
)
async def entregar_linea(
    solicitud_uuid: str,
    linea_uuid: str,
    payload: EntregarLineaRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await solicitud_service.entregar_linea(
        conn, solicitud_uuid, linea_uuid, payload, usuario
    )


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/prorrogar",
    response_model=SolicitudResponse,
    summary="Solicitar prórroga de una línea",
    description=(
        "El colaborador pide extender el plazo. Guarda "
        "`fecha_extension_solicitada` + motivo y pasa a `extension_solicitada`. "
        "No calcula `dias_prorroga` ni modifica `fecha_devolucion_prevista` "
        "(primera prevista, inmutable). Solo se permite una prórroga en la vida "
        "de la línea. En kits: solo desde el padre; cascada a hijos en préstamo. "
        "Bodega debe confirmar o rechazar después."
    ),
)
async def prorrogar_linea(
    solicitud_uuid: str,
    linea_uuid: str,
    payload: ProrrogarLineaRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("colaborador", "admin", "bodeguero")),
):
    return await solicitud_service.prorrogar_linea(
        conn, solicitud_uuid, linea_uuid, payload, usuario
    )


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/confirmar-prorroga",
    response_model=SolicitudResponse,
    summary="Confirmar prórroga de una línea",
    description=(
        "Bodega aprueba la prórroga pendiente. Calcula y guarda `dias_prorroga` "
        "una sola vez; la vista suma esos días a la prevista efectiva. "
        "No pisa `fecha_devolucion_prevista` guardada. La línea vuelve a entregada. "
        "En kits: solo desde el padre; cascada a hijos con prórroga solicitada."
    ),
)
async def confirmar_prorroga(
    solicitud_uuid: str,
    linea_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await solicitud_service.confirmar_prorroga(
        conn, solicitud_uuid, linea_uuid, usuario
    )


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/rechazar-prorroga",
    response_model=SolicitudResponse,
    summary="Rechazar prórroga de una línea",
    description=(
        "Bodega rechaza la petición: limpia fecha/motivo de extensión y la línea "
        "vuelve a entregada sin cambiar dias_prorroga ni la prevista guardada. "
        "En kits: solo desde el padre; cascada a hijos con prórroga solicitada."
    ),
)
async def rechazar_prorroga(
    solicitud_uuid: str,
    linea_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await solicitud_service.rechazar_prorroga(
        conn, solicitud_uuid, linea_uuid, usuario
    )


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/devolver",
    response_model=SolicitudResponse,
    summary="Solicitar devolución de una línea",
    description=(
        "El colaborador avisa la devolución (fotos opcionales). La línea pasa a "
        "devolucion_solicitada; el artículo sigue En uso hasta confirmación. "
        "En kits: solo desde el padre; cascada a hijos en préstamo. "
        "Las fotos se guardan en public/images/devoluciones del frontend (no en BD)."
    ),
)
async def solicitar_devolucion(
    solicitud_uuid: str,
    linea_uuid: str,
    payload: DevolverLineaRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("colaborador", "admin", "bodeguero")),
):
    return await solicitud_service.solicitar_devolucion(
        conn, solicitud_uuid, linea_uuid, payload, usuario
    )


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/confirmar-devolucion",
    response_model=SolicitudResponse,
    summary="Confirmar recepción de una devolución",
    description=(
        "Bodega confirma recepción física, cierra la línea como devuelta y "
        "libera el artículo a Disponibles. En la plataforma es el único paso "
        "que termina el préstamo y actualiza el KPI de Devueltas."
    ),
)
async def confirmar_devolucion(
    solicitud_uuid: str,
    linea_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await solicitud_service.confirmar_devolucion(
        conn, solicitud_uuid, linea_uuid, usuario
    )


@router.post(
    "/{solicitud_uuid}/lineas/{linea_uuid}/rechazar-devolucion",
    response_model=SolicitudResponse,
    summary="Rechazar una solicitud de devolución",
    description=(
        "Bodega rechaza la devolución (no llegó el artículo). La línea vuelve a "
        "entregada y el atraso sigue. En la plataforma mantiene el préstamo "
        "activo cuando la evidencia o la recepción no son válidas."
    ),
)
async def rechazar_devolucion(
    solicitud_uuid: str,
    linea_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await solicitud_service.rechazar_devolucion(
        conn, solicitud_uuid, linea_uuid, usuario
    )
