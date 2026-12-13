"""Routers del dominio de asignación: líderes, cuadrillas y personas.

Tres routers en un archivo porque comparten el mismo contrato de autorización y
se leen juntos. El alcance se aplica en dos niveles y siempre en este orden:
primero la agencia, después el líder — un recurso de otra agencia ya está
descartado antes de mirar de qué líder es.

No hay ningún DELETE: las bajas son lógicas. Borrar una persona se llevaría por
delante el historial de qué equipos tuvo.
"""

import asyncpg
from fastapi import APIRouter, Depends, Query

from app.api.deps import (
    agencia_lectura_efectiva,
    assert_agencia_propia,
    assert_alcance_lider,
    assert_gestion_lider,
    lider_lectura_efectiva,
    require_role,
)
from app.core import avisos_vivos
from app.core.catalogo import CODIGOS_QUE_NO_POSEEN
from app.core.exceptions import (
    AppError,
    DestinatarioNoValidoError,
    EstadoCatalogoFaltanteError,
    LiderConCuadrillasError,
    RecursoNoEncontradoError,
)
from app.db.db_manager import get_connection
from app.repositories.asignacion_repository import (
    ArticulosDelLiderRepository,
    AsignacionRepository,
    CuadrillaRepository,
    LiderRepository,
    PersonaRepository,
    ReasignacionRepository,
    TipoAsignacionRepository,
)
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.repositories.notificacion_repository import (
    TIPO_TRASPASO_APROBADO,
    TIPO_TRASPASO_RECHAZADO,
    NotificacionRepository,
)
from app.repositories.solicitud_repository import SolicitudRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.asignacion import (
    DESTINO_DEVOLVER,
    DESTINO_REASIGNAR,
    ArticuloDelLiderResponse,
    AsignacionResponse,
    CuadrillaCreate,
    CuadrillaResponse,
    CuadrillaUpdate,
    DesvincularPersonaRequest,
    EvaluarReasignacionRequest,
    LiderCreate,
    LiderResponse,
    PersonaCreate,
    PersonaResponse,
    PersonaUpdate,
    ReasignacionResponse,
    TipoAsignacionResponse,
    TraspasarCuadrillaRequest,
)
from app.schemas.usuario import UsuarioEnSesion
from app.services.solicitud_service import (
    EstadoSolicitudInvalidoError,
    uuids_del_kit,
)

# `colaborador` en la lista hace que pase cualquier rol que no sea bodega —
# hoy, team_leader. Mismo idioma que el resto de los routers.
_ROLES_LIDER = ("admin", "bodeguero", "colaborador")
_ROLES_BODEGA = ("admin", "bodeguero")

# Roles de gestión: nunca piden ni poseen equipos, así que tampoco pueden ser
# líderes. Es la misma regla que ya aplica `assert_gestion_lider` al revés.
_ROLES_QUE_NO_POSEEN = CODIGOS_QUE_NO_POSEEN

# Estados en los que el equipo sigue fuera de bodega Y dentro de la cadena de
# custodia del líder, o sea: puede cambiar de manos entre integrantes.
#
# `devolucion_solicitada` NO está a propósito. Ahí el equipo también está fuera,
# pero ya se le pidió al líder que lo lleve a bodega: autorizar un traspaso
# entonces contradiría la devolución en curso.
_ESTADOS_EQUIPO_FUERA = frozenset({"entregada", "extension_solicitada"})


class PersonaConEquiposError(AppError):
    status_code = 409
    code = "PERSONA_CON_EQUIPOS"


class TraspasoInvalidoError(AppError):
    status_code = 409
    code = "TRASPASO_INVALIDO"


class CuadrillaConGenteError(AppError):
    """Archivada significa vacía. No es un almacén de personas apartadas."""

    status_code = 409
    code = "CUADRILLA_CON_GENTE"


class CuadrillaNoAdmiteGenteError(AppError):
    """Cerrar la puerta de atrás del guardián de `desactivar_lider`.

    Prohibir apagar a un líder con gente no basta si luego se le puede meter
    gente: vaciar la cuadrilla, apagar al líder y volver a poblarla llega al
    mismo estado —integrantes con equipos y nadie que pueda moverlos— por otro
    camino. El invariante real no es «un líder siempre tiene cuadrilla», es
    **toda persona activa pertenece a una cuadrilla con líder activo**.
    """

    status_code = 409
    code = "CUADRILLA_NO_ADMITE_GENTE"


class UsuarioNoHabilitableError(AppError):
    """El usuario no puede ser líder: no existe, está inactivo, no tiene
    agencia, o su rol es de gestión (admin y bodeguero nunca poseen equipos)."""

    status_code = 409
    code = "USUARIO_NO_HABILITABLE"


class DestinoEquiposInvalidoError(AppError):
    """Falta decir qué pasa con los equipos, o el destino no tiene sentido."""

    status_code = 409
    code = "DESTINO_EQUIPOS_INVALIDO"


class EquiposEnCaminoError(AppError):
    """No se desvincula a alguien con equipos viajando hacia él.

    Son líneas `pendiente` o `aprobada`: todavía no existe su asignación, así
    que cerrar custodias no las toca. Si se ignoraran, bodega acabaría
    entregando un equipo a nombre de alguien que ya no está en el equipo.
    """

    status_code = 409
    code = "EQUIPOS_EN_CAMINO"


# ---------------------------------------------------------------------------
# Tipos de asignación — catálogo del selector del formulario
# ---------------------------------------------------------------------------
router_tipos = APIRouter(prefix="/tipos-asignacion", tags=["asignacion"])


@router_tipos.get(
    "",
    response_model=list[TipoAsignacionResponse],
    summary="Listar tipos de asignación",
    description=(
        "Alimenta el selector del formulario de solicitud: permanente (indefinida, "
        "termina al renovar o desvincular) y por tiempo (con plazo, prórroga y "
        "devolución). Catálogo cerrado, sin escritura."
    ),
)
async def listar_tipos(
    conn: asyncpg.Connection = Depends(get_connection),
    _usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    return await TipoAsignacionRepository(conn).listar()


# ---------------------------------------------------------------------------
# Líderes
# ---------------------------------------------------------------------------
router_lideres = APIRouter(prefix="/lideres", tags=["asignacion"])


@router_lideres.get("", response_model=list[LiderResponse])
async def listar_lideres(
    agencia_uuid: str | None = Query(default=None),
    solo_activos: bool = Query(
        default=False,
        description=(
            "Para los selectores. Un líder desactivado no puede recibir una "
            "cuadrilla, así que ofrecerlo es enseñar una opción que el backend "
            "va a rechazar. La pantalla de administración los quiere todos."
        ),
    ),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    return await LiderRepository(conn).listar(
        agencia_uuid=agencia_lectura_efectiva(usuario, agencia_uuid),
        solo_activos=solo_activos,
    )


@router_lideres.get(
    "/mis-articulos",
    response_model=list[ArticuloDelLiderResponse],
    summary="Equipos en manos del líder",
    description=(
        "Lo que bodega le entregó y ningún integrante tiene ahora: lo que pidió "
        "para sí, lo que le volvió al desvincular a alguien y lo que dejó un "
        "traspaso rechazado. Es el escalón intermedio de la custodia."
    ),
)
async def listar_mis_articulos(
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    # Sin ficha de líder no hay nada que devolver: quien no dirige una cuadrilla
    # no tiene equipos en custodia intermedia. Lista vacía y no 403, porque no
    # es un error —simplemente no aplica.
    if not usuario.lider_uuid:
        return []
    return await ArticulosDelLiderRepository(conn).listar(usuario.lider_uuid)


@router_lideres.post(
    "",
    response_model=LiderResponse,
    status_code=201,
    summary="Habilitar a un usuario como líder",
    description=(
        "Solo admin: decidir quién dirige un equipo no es una operación de bodega. "
        "Un líder nace **con al menos una cuadrilla**, así que `cuadrilla_nombre` es "
        "obligatorio salvo que se esté reactivando a uno que ya tiene. Ambas cosas "
        "ocurren en la misma transacción: o queda operativo, o no queda nada."
    ),
)
async def crear_lider(
    payload: LiderCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    repo = LiderRepository(conn)

    # El usuario tiene que poder ser líder. Sin esto un uuid inexistente
    # revienta con ForeignKeyViolation y sale un 500 sin explicación.
    candidato = await UsuarioRepository(conn).obtener_respuesta_por_uuid(
        payload.usuario_uuid
    )
    if candidato is None:
        raise RecursoNoEncontradoError(
            f"No existe usuario con uuid {payload.usuario_uuid}"
        )
    if not candidato.activo:
        raise UsuarioNoHabilitableError(
            f"{candidato.nombre} está desactivado. Reactívalo antes de hacerlo líder."
        )
    if candidato.agencia_uuid is None:
        raise UsuarioNoHabilitableError(
            f"{candidato.nombre} no tiene agencia. La de un líder se hereda de su "
            "usuario, y sin ella sus equipos quedan fuera de todo alcance."
        )
    if candidato.rol_codigo in _ROLES_QUE_NO_POSEEN:
        raise UsuarioNoHabilitableError(
            f"Un {candidato.rol_nombre.lower()} no puede ser líder: administración "
            "y bodega gestionan equipos, no los reciben ni los reparten."
        )

    ya_era = await repo.obtener_por_usuario(payload.usuario_uuid)
    nombre_cuadrilla = (payload.cuadrilla_nombre or "").strip()
    crepo = CuadrillaRepository(conn)

    # Trasladarle una que ya existe es el camino normal cuando alguien entra a
    # hacerse cargo de un equipo en marcha. Se valida antes de crear nada para
    # no dejar una ficha de líder huérfana si el traslado no es posible.
    existente = None
    if payload.cuadrilla_uuid:
        existente = await crepo.obtener_por_uuid(payload.cuadrilla_uuid)
        if existente is None:
            raise RecursoNoEncontradoError(
                f"No existe equipo con uuid {payload.cuadrilla_uuid}"
            )
        if not existente.activa:
            raise TraspasoInvalidoError(
                f"«{existente.nombre}» está archivado. Desarchívalo antes de "
                "asignárselo a alguien."
            )
        if existente.agencia_uuid != candidato.agencia_uuid:
            raise TraspasoInvalidoError(
                f"«{existente.nombre}» es de otra agencia. Un equipo no "
                "cambia de agencia al cambiar de líder."
            )
        # NO se comprueba que al de origen le quede alguna. Se evaluó y se
        # descartó: bloquearlo hacía imposible el relevo —el saliente tiene una
        # sola cuadrilla, así que al entrante habría que inventarle otra, que es
        # justo el fantasma que esto viene a evitar—. Y un líder sin cuadrillas
        # no rompe nada: no tiene a nadie a cargo. La pantalla avisa; decide el
        # admin. Se bloquea lo que rompe, se avisa lo que solo es raro.
    # La cuadrilla se exige al CREAR la ficha, NUNCA al reactivarla.
    #
    # Crear un líder sin nada que dirigir es crear una ficha inútil, así que ahí
    # se pide. Reactivar es otra cosa: la ficha ya existe y tiene historia.
    #
    # Exigirlo también al volver hacía la regla simétrica donde no debía serlo.
    # Al apagar a un líder obligamos a traspasar sus equipos hacia fuera —eso sí
    # protege a alguien: su gente necesita ancla—. Al reactivarlo estábamos
    # obligando al traspaso de vuelta, que no protege a nadie: le quita el
    # equipo a quien lleva meses dirigiéndolo, y puede dejar a ESE en cero. La
    # regla se mordía la cola.
    #
    # Relajarlo es seguro porque un líder sin equipos no tiene gente, y sin
    # gente no hay nadie huérfano: el invariante ni se entera. El estado «líder
    # activo sin equipos» es legítimo.
    #
    # Lo que lo hace seguro de verdad es la regla de al lado: un equipo con
    # gente no se puede archivar ni quedar bajo un líder apagado. Así que lo
    # único que puede quedar suelto es un equipo VACÍO, y que alguien vuelva sin
    # ninguno significa que su gente ya está a salvo con otro líder.
    if ya_era is None and not nombre_cuadrilla and existente is None:
        raise UsuarioNoHabilitableError(
            "Dale un equipo: asígnale uno que ya exista o créale uno nuevo. "
            "Un líder sin equipo no puede hacer nada, y crearlo es una acción "
            "de administrador."
        )

    async with conn.transaction():
        creado = await repo.crear(payload.usuario_uuid)
        if nombre_cuadrilla:
            await crepo.crear(creado.uuid, nombre_cuadrilla)
        elif existente is not None:
            # Traslado, no copia: la cuadrilla y su gente son las mismas, solo
            # cambia quién las dirige. Crear una igual duplicaría integrantes.
            #
            # `traspasar` lleva la guarda en el WHERE, así que un None significa
            # que el destino no sirve. Aquí no debería pasar —acabamos de
            # encenderlo y su fila está bloqueada por el INSERT de arriba hasta
            # el commit—, pero si pasa, la habilitación entera se revierte antes
            # que dejar al líder encendido y sin el equipo que iba a dirigir.
            if await crepo.traspasar(existente.uuid, creado.uuid) is None:
                raise TraspasoInvalidoError(
                    f"No se pudo asignarle «{existente.nombre}». Comprueba que "
                    "sigue existiendo y que es de su misma agencia."
                )
        # Se relee para que `cantidad_cuadrillas` refleje la recién creada.
        creado = await repo.obtener_por_uuid(creado.uuid)
        assert creado is not None

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="REACTIVAR_LIDER" if ya_era and not ya_era.activo else "CREAR_LIDER",
        detalles={
            "lider_uuid": creado.uuid,
            "usuario_uuid": creado.usuario_uuid,
            "cuadrilla_nueva": nombre_cuadrilla or None,
            "cuadrilla_trasladada": existente.uuid if existente else None,
        },
    )
    return creado


@router_lideres.post(
    "/{lider_uuid}/desactivar",
    summary="Desactivar un líder",
    description=(
        "Baja lógica; nunca se borra. Falla con 409 si alguna de sus cuadrillas "
        "todavía tiene integrantes: hay que traspasarlas a otro líder primero, o "
        "sus equipos quedarían sin nadie que pueda moverlos. Las cuadrillas "
        "**vacías** no bloquean, y quedan colgando de un líder apagado hasta que "
        "el admin decida archivarlas o traspasarlas."
    ),
)
async def desactivar_lider(
    lider_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    repo = LiderRepository(conn)
    lider = await repo.obtener_por_uuid(lider_uuid)
    if lider is None:
        raise RecursoNoEncontradoError(f"No existe líder con uuid {lider_uuid}")
    if not await repo.desactivar(lider_uuid):
        # El UPDATE es condicional sobre «ninguna cuadrilla suya tiene gente»,
        # así que un False significa o que ya estaba apagado, o que aún dirige
        # a alguien. Se relee para decir cuál de las dos, con los nombres.
        pobladas = await repo.cuadrillas_con_integrantes(lider_uuid)
        if pobladas:
            raise LiderConCuadrillasError(
                f"{lider.usuario_nombre} todavía dirige "
                f"{len(pobladas)} equipo(s) con integrantes: "
                f"{', '.join(pobladas)}. Traspásalos a otro líder antes de "
                "desactivarlo."
            )
        # Segundo motivo, que antes no se contemplaba: la cuadrilla está vacía
        # pero él tiene equipos en la mano. Sin esta rama se respondía «ya
        # estaba desactivado», que era falso y dejaba al admin sin saber qué
        # hacer — el peor final posible para una guarda que sí funcionó.
        propios = await repo.articulos_en_su_poder(lider_uuid)
        if propios:
            raise LiderConCuadrillasError(
                f"{lider.usuario_nombre} tiene {len(propios)} artículo(s) en su "
                f"poder: {', '.join(propios)}. Si lo desactivas nadie podría "
                "moverlos: ni él, que ya no entraría, ni otro líder, porque no "
                "son suyos. Que los devuelva —o entrégaselos a un integrante— "
                "antes de desactivarlo."
            )
        return {"detail": "El líder ya estaba desactivado."}
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="DESACTIVAR_LIDER",
        detalles={"lider_uuid": lider_uuid},
    )
    return {"detail": "Líder desactivado."}


# ---------------------------------------------------------------------------
# Cuadrillas
# ---------------------------------------------------------------------------
router_cuadrillas = APIRouter(prefix="/cuadrillas", tags=["asignacion"])


@router_cuadrillas.get(
    "",
    response_model=list[CuadrillaResponse],
    summary="Listar cuadrillas",
    description=(
        "Admin ve todas; bodeguero las de su agencia; un líder solo las suyas. "
        "Dos líderes de la misma agencia no se ven las cuadrillas entre sí."
    ),
)
async def listar_cuadrillas(
    lider_uuid: str | None = Query(default=None),
    agencia_uuid: str | None = Query(default=None),
    solo_activas: bool = Query(
        default=False,
        description="Deja fuera las archivadas. La administración las quiere ver.",
    ),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    return await CuadrillaRepository(conn).listar(
        lider_uuid=lider_lectura_efectiva(usuario, lider_uuid),
        agencia_uuid=agencia_lectura_efectiva(usuario, agencia_uuid),
        solo_activas=solo_activas,
    )


@router_cuadrillas.get("/{cuadrilla_uuid}", response_model=CuadrillaResponse)
async def obtener_cuadrilla(
    cuadrilla_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    cuadrilla = await CuadrillaRepository(conn).obtener_por_uuid(cuadrilla_uuid)
    if cuadrilla is None:
        raise RecursoNoEncontradoError(f"No existe equipo con uuid {cuadrilla_uuid}")
    assert_alcance_lider(usuario, cuadrilla.agencia_uuid, cuadrilla.lider_uuid)
    return cuadrilla


@router_cuadrillas.post(
    "",
    response_model=CuadrillaResponse,
    status_code=201,
    summary="Crear una cuadrilla y asignarla a un líder",
    description=(
        "Solo admin. Un líder no crea su propia cuadrilla ni se asigna gente: "
        "quién dirige a quién es una decisión de organización, no del propio líder. "
        "Bodega tampoco interviene — solo evalúa, entrega y recepciona."
    ),
)
async def crear_cuadrilla(
    payload: CuadrillaCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    lider = await LiderRepository(conn).obtener_por_uuid(payload.lider_uuid)
    if lider is None:
        raise RecursoNoEncontradoError(f"No existe líder con uuid {payload.lider_uuid}")
    if not lider.activo:
        raise RecursoNoEncontradoError("El líder indicado está desactivado.")
    creada = await CuadrillaRepository(conn).crear(payload.lider_uuid, payload.nombre)
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_CUADRILLA",
        detalles={"cuadrilla_uuid": creada.uuid, "lider_uuid": creada.lider_uuid},
    )
    return creada


@router_cuadrillas.put(
    "/{cuadrilla_uuid}",
    response_model=CuadrillaResponse,
    summary="Editar una cuadrilla",
    description="Solo admin, igual que la creación: la cuadrilla es estructura organizativa.",
)
async def actualizar_cuadrilla(
    cuadrilla_uuid: str,
    payload: CuadrillaUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    repo = CuadrillaRepository(conn)
    actual = await repo.obtener_por_uuid(cuadrilla_uuid)
    if actual is None:
        raise RecursoNoEncontradoError(f"No existe equipo con uuid {cuadrilla_uuid}")
    actualizada = await repo.actualizar(cuadrilla_uuid, payload.nombre, payload.activa)
    if actualizada is None:
        # El UPDATE es condicional sobre «archivar solo si está vacía», así que
        # un None puede ser eso y no que la cuadrilla haya desaparecido.
        if not payload.activa and actual.cantidad_integrantes > 0:
            raise CuadrillaConGenteError(
                f"«{actual.nombre}» todavía tiene {actual.cantidad_integrantes} "
                "integrante(s). Archivada significa vacía: da de baja a su gente o "
                "muévelos a otro equipo antes de archivarlo."
            )
        raise RecursoNoEncontradoError(f"No existe equipo con uuid {cuadrilla_uuid}")
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_CUADRILLA",
        detalles={"cuadrilla_uuid": cuadrilla_uuid, "activa": payload.activa},
    )
    return actualizada


@router_cuadrillas.post(
    "/{cuadrilla_uuid}/traspasar",
    response_model=CuadrillaResponse,
    summary="Traspasar una cuadrilla a otro líder",
    description=(
        "Absorción: cuando un líder deja el cargo, otro pasa a dirigir su cuadrilla. "
        "No mueve gente ni equipos — los integrantes siguen donde están y conservan "
        "lo que tienen. Solo cambia quién la dirige; el alcance, los avisos y quién "
        "responde ante bodega se derivan de ahí. "
        "Solo admin: si un líder pudiera hacerlo, se apropiaría del equipo de otro."
    ),
)
async def traspasar_cuadrilla(
    cuadrilla_uuid: str,
    payload: TraspasarCuadrillaRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role("admin")),
):
    repo = CuadrillaRepository(conn)
    cuadrilla = await repo.obtener_por_uuid(cuadrilla_uuid)
    if cuadrilla is None:
        raise RecursoNoEncontradoError(f"No existe equipo con uuid {cuadrilla_uuid}")

    destino = await LiderRepository(conn).obtener_por_uuid(payload.lider_uuid)
    if destino is None:
        raise RecursoNoEncontradoError(f"No existe líder con uuid {payload.lider_uuid}")
    if not destino.activo:
        raise TraspasoInvalidoError("El líder de destino está desactivado.")
    if destino.uuid == cuadrilla.lider_uuid:
        raise TraspasoInvalidoError("Ese líder ya dirige este equipo.")
    # La agencia de una cuadrilla se deriva de su líder. Traspasarla a un líder
    # de otra agencia arrastraría a sus integrantes y a los equipos que tienen
    # fuera de la agencia donde bodega los prestó.
    if destino.agencia_uuid != cuadrilla.agencia_uuid:
        raise TraspasoInvalidoError(
            "El líder de destino es de otra agencia. Un equipo no cambia de agencia."
        )

    traspasada = await repo.traspasar(cuadrilla_uuid, payload.lider_uuid)
    if traspasada is None:
        # Los `if` de arriba solo redactan el mensaje del caso normal; la regla
        # vive en el WHERE del UPDATE. Llegar aquí significa que el destino dejó
        # de servir entre aquella lectura y esta escritura —otro admin lo
        # desactivó o lo cambió de agencia—, que es justo la carrera que el
        # `if` por sí solo no cerraba.
        raise TraspasoInvalidoError(
            "El líder de destino dejó de estar disponible mientras se traspasaba "
            "el equipo. Vuelve a comprobarlo e inténtalo de nuevo."
        )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="TRASPASAR_CUADRILLA",
        detalles={
            "cuadrilla_uuid": cuadrilla_uuid,
            "lider_anterior": cuadrilla.lider_uuid,
            "lider_nuevo": payload.lider_uuid,
            "integrantes": cuadrilla.cantidad_integrantes,
        },
    )
    return traspasada


# ---------------------------------------------------------------------------
# Personas (integrantes)
# ---------------------------------------------------------------------------
router_personas = APIRouter(prefix="/personas", tags=["asignacion"])
router_reasignaciones = APIRouter(prefix="/reasignaciones", tags=["asignacion"])


async def _cuadrilla_o_404(conn: asyncpg.Connection, cuadrilla_uuid: str):
    cuadrilla = await CuadrillaRepository(conn).obtener_por_uuid(cuadrilla_uuid)
    if cuadrilla is None:
        raise RecursoNoEncontradoError(f"No existe equipo con uuid {cuadrilla_uuid}")
    return cuadrilla


@router_personas.get(
    "",
    response_model=list[PersonaResponse],
    summary="Listar integrantes",
    description=(
        "Fichas de integrantes. No son usuarios: no acceden al sistema. Cada una "
        "informa cuántos equipos tiene en la mano ahora mismo."
    ),
)
async def listar_personas(
    cuadrilla_uuid: str | None = Query(default=None),
    lider_uuid: str | None = Query(default=None),
    agencia_uuid: str | None = Query(default=None),
    incluir_inactivas: bool = Query(default=False),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    return await PersonaRepository(conn).listar(
        cuadrilla_uuid=cuadrilla_uuid,
        lider_uuid=lider_lectura_efectiva(usuario, lider_uuid),
        agencia_uuid=agencia_lectura_efectiva(usuario, agencia_uuid),
        incluir_inactivas=incluir_inactivas,
    )


@router_personas.get("/{persona_uuid}", response_model=PersonaResponse)
async def obtener_persona(
    persona_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    persona = await PersonaRepository(conn).obtener_por_uuid(persona_uuid)
    if persona is None:
        raise RecursoNoEncontradoError(f"No existe integrante con uuid {persona_uuid}")
    assert_alcance_lider(usuario, persona.agencia_uuid, persona.lider_uuid)
    return persona


@router_personas.get(
    "/{persona_uuid}/asignaciones",
    response_model=list[AsignacionResponse],
    summary="Equipos que tiene un integrante",
    description=(
        "Por defecto solo los que tiene ahora. Es lo que hay que resolver antes "
        "de darlo de baja."
    ),
)
async def listar_asignaciones_persona(
    persona_uuid: str,
    solo_activas: bool = Query(default=True),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    persona = await PersonaRepository(conn).obtener_por_uuid(persona_uuid)
    if persona is None:
        raise RecursoNoEncontradoError(f"No existe integrante con uuid {persona_uuid}")
    assert_alcance_lider(usuario, persona.agencia_uuid, persona.lider_uuid)
    return await AsignacionRepository(conn).listar(
        persona_uuid=persona_uuid, solo_activas=solo_activas
    )


@router_personas.post("", response_model=PersonaResponse, status_code=201)
async def crear_persona(
    payload: PersonaCreate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    cuadrilla = await _cuadrilla_o_404(conn, payload.cuadrilla_uuid)
    assert_gestion_lider(usuario, cuadrilla.agencia_uuid, cuadrilla.lider_uuid)
    repo = PersonaRepository(conn)
    creada = await repo.crear(
        payload.cuadrilla_uuid,
        payload.nombre,
        payload.rut,
        payload.correo,
        payload.cargo,
    )
    if creada is None:
        # El INSERT es condicional sobre «la cuadrilla admite gente». Se relee
        # para decir por qué no, en vez de devolver un 404 que no explica nada.
        _, motivo = await repo.cuadrilla_admite_gente(payload.cuadrilla_uuid)
        raise CuadrillaNoAdmiteGenteError(motivo)
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="CREAR_PERSONA",
        detalles={"persona_uuid": creada.uuid, "cuadrilla_uuid": creada.cuadrilla_uuid},
    )
    return creada


@router_personas.put("/{persona_uuid}", response_model=PersonaResponse)
async def actualizar_persona(
    persona_uuid: str,
    payload: PersonaUpdate,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    repo = PersonaRepository(conn)
    actual = await repo.obtener_por_uuid(persona_uuid)
    if actual is None:
        raise RecursoNoEncontradoError(f"No existe integrante con uuid {persona_uuid}")
    # Se valida el origen y el destino: sin lo segundo, un líder podría mover a
    # un integrante suyo a la cuadrilla de otro.
    assert_gestion_lider(usuario, actual.agencia_uuid, actual.lider_uuid)
    destino = await _cuadrilla_o_404(conn, payload.cuadrilla_uuid)
    assert_gestion_lider(usuario, destino.agencia_uuid, destino.lider_uuid)

    actualizada = await repo.actualizar(
        persona_uuid,
        payload.cuadrilla_uuid,
        payload.nombre,
        payload.rut,
        payload.correo,
        payload.cargo,
    )
    if actualizada is None:
        # El UPDATE es condicional sobre «la cuadrilla de destino admite gente»,
        # así que un None puede ser eso y no que la ficha haya desaparecido.
        admite, motivo = await repo.cuadrilla_admite_gente(payload.cuadrilla_uuid)
        if not admite:
            raise CuadrillaNoAdmiteGenteError(motivo)
        raise RecursoNoEncontradoError(f"No existe integrante con uuid {persona_uuid}")
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="ACTUALIZAR_PERSONA",
        detalles={"persona_uuid": persona_uuid},
    )
    return actualizada


@router_personas.post(
    "/{persona_uuid}/desactivar",
    summary="Dar de baja a un integrante",
    description=(
        "Baja lógica: la ficha se conserva porque el historial de asignaciones la "
        "referencia. Falla con 409 si el integrante todavía tiene equipos."
    ),
)
async def desactivar_persona(
    persona_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    repo = PersonaRepository(conn)
    persona = await repo.obtener_por_uuid(persona_uuid)
    if persona is None:
        raise RecursoNoEncontradoError(f"No existe integrante con uuid {persona_uuid}")
    assert_gestion_lider(usuario, persona.agencia_uuid, persona.lider_uuid)

    if not await repo.desactivar(persona_uuid):
        # El UPDATE es condicional sobre «sin equipos en la mano» y «sin equipos
        # en camino», así que un False significa una de tres. Se relee para
        # poder decir cuál, con los equipos concretos.
        actual = await repo.obtener_por_uuid(persona_uuid)
        if actual and actual.asignaciones_activas > 0:
            equipos = await AsignacionRepository(conn).listar_activas_por_persona(
                persona_uuid
            )
            detalle = ", ".join(a.articulo_codigo or "?" for a in equipos)
            raise PersonaConEquiposError(
                f"{persona.nombre} todavía tiene {actual.asignaciones_activas} "
                f"equipo(s): {detalle}. Resuélvelos antes de darle de baja."
            )
        # Ni un equipo pedido y aprobado ni uno que está devolviendo son una
        # custodia viva, así que no salen en el recuento de arriba. Pero la
        # línea ya lleva su nombre: el primero puede entregarse mañana, y del
        # segundo bodega todavía no ha acusado recibo. La baja simple es para
        # quien no tiene nada pendiente; con algo abierto, se desvincula.
        sin_cerrar = await repo.lineas_en_camino(
            persona_uuid, repo.ESTADOS_SIN_CERRAR
        )
        if sin_cerrar:
            detalle = ", ".join(
                f"{ln['articulo_codigo']} ({ln['referencia']}, {ln['estado_nombre']})"
                for ln in sin_cerrar
            )
            raise EquiposEnCaminoError(
                f"{persona.nombre} tiene {len(sin_cerrar)} equipo(s) sin cerrar: "
                f"{detalle}. Resuélvelos, o usa «desvincular» para que el sistema "
                "los resuelva contigo."
            )
        return {"detail": "El integrante ya estaba dado de baja."}

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="DESACTIVAR_PERSONA",
        detalles={"persona_uuid": persona_uuid, "nombre": persona.nombre},
    )
    return {"detail": "Integrante dado de baja."}


@router_personas.post(
    "/{persona_uuid}/desvincular",
    summary="Desvincular a un integrante del equipo",
    description=(
        "Da de baja la ficha y resuelve TODOS los equipos que tenga, según el "
        "destino que se indique: `devolver` los deja en devolución esperando a "
        "bodega, `reasignar` los pasa a otro integrante de la cuadrilla. Si la "
        "persona no tiene equipos, el destino sobra. Falla con 409 si hay "
        "equipos en camino hacia ella: eso hay que resolverlo antes."
    ),
)
async def desvincular_persona(
    persona_uuid: str,
    payload: DesvincularPersonaRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    repo = PersonaRepository(conn)
    asig_repo = AsignacionRepository(conn)
    sol_repo = SolicitudRepository(conn)
    reasig_repo = ReasignacionRepository(conn)

    persona = await repo.obtener_por_uuid(persona_uuid)
    if persona is None:
        raise RecursoNoEncontradoError(f"No existe integrante con uuid {persona_uuid}")
    assert_gestion_lider(usuario, persona.agencia_uuid, persona.lider_uuid)

    receptora = None
    if payload.destino_equipos == DESTINO_REASIGNAR:
        if payload.persona_receptora_uuid == persona_uuid:
            raise DestinoEquiposInvalidoError(
                "No puedes reasignarle los equipos a la misma persona que estás "
                "desvinculando."
            )
        receptora = await repo.obtener_por_uuid(str(payload.persona_receptora_uuid))
        if receptora is None:
            raise RecursoNoEncontradoError(
                f"No existe integrante con uuid {payload.persona_receptora_uuid}"
            )
        # Mismo alcance que al solicitar: un líder no le empuja equipos a la
        # gente de otro poniendo su uuid en el payload.
        assert_gestion_lider(usuario, receptora.agencia_uuid, receptora.lider_uuid)
        if not receptora.activo:
            raise DestinoEquiposInvalidoError(
                f"«{receptora.nombre}» está dado de baja y no puede recibir equipos."
            )

    resueltos: list[str] = []
    # Un traspaso puede nacer varias veces en el bucle de abajo —uno por equipo—
    # pero el aviso a bodega es UNO: le dice «mira la cola», no «mira esta fila».
    # Empujar seis veces solo produciria seis recargas identicas.
    traspasos_pedidos = False

    async with conn.transaction():
        # Bloquear la ficha primero: serializa contra una entrega en curso, que
        # si no podría crear una custodia entre el recuento y la baja.
        bloqueada = await repo.bloquear(persona_uuid)
        if bloqueada is None:
            raise RecursoNoEncontradoError(
                f"No existe integrante con uuid {persona_uuid}"
            )

        # Los equipos que aún no le han llegado no se pueden resolver: no existen
        # como custodia. O se entregan o se anula la solicitud, pero decidirlo no
        # es parte de esta acción.
        en_camino = await repo.lineas_en_camino(persona_uuid)
        if en_camino:
            detalle = ", ".join(
                f"{ln['articulo_codigo']} ({ln['referencia']}, {ln['estado_nombre']})"
                for ln in en_camino
            )
            raise EquiposEnCaminoError(
                f"{persona.nombre} tiene {len(en_camino)} equipo(s) en camino: "
                f"{detalle}. Resuelve esas solicitudes antes de desvincularle."
            )

        activas = await asig_repo.listar_activas_por_persona(persona_uuid)

        # El destino solo es obligatorio si hay algo que resolver. Exigirlo
        # siempre obligaría al líder a contestar una pregunta sin objeto.
        if activas and payload.destino_equipos is None:
            raise DestinoEquiposInvalidoError(
                f"{persona.nombre} tiene {len(activas)} equipo(s). Indica si los "
                "devuelves a bodega o los reasignas a otro integrante."
            )

        estado_dev = (
            await sol_repo.uuid_estado_solicitud("devolucion_solicitada")
            if payload.destino_equipos == DESTINO_DEVOLVER
            else None
        )
        if payload.destino_equipos == DESTINO_DEVOLVER and estado_dev is None:
            raise EstadoCatalogoFaltanteError("devolucion_solicitada")

        for asignacion in activas:
            # Todas, no una: desvincular a medias deja equipos a nombre de
            # alguien que ya no está en el equipo.
            if not await asig_repo.marcar_retorno_lider(
                asignacion.uuid,
                f"Cerrada al desvincular a {persona.nombre}.",
            ):
                raise EstadoSolicitudInvalidoError(
                    f"No se pudo cerrar la custodia de {asignacion.articulo_codigo}."
                )

            if payload.destino_equipos == DESTINO_DEVOLVER:
                # Mismo camino que una devolución normal: la línea queda a la
                # espera de que bodega reciba el equipo en mano. No pasa a
                # Disponibles por su cuenta.
                if not await sol_repo.solicitar_devolucion(
                    asignacion.solicitud_detalle_uuid,
                    str(estado_dev),
                    f"Devuelto al desvincular a {persona.nombre}",
                    None,
                ):
                    raise EstadoSolicitudInvalidoError(
                        f"No se pudo poner en devolución {asignacion.articulo_codigo}."
                    )
            else:
                # El traspaso NO se aplica aquí: queda esperando a que bodega lo
                # apruebe. Todo cambio de manos lo evalúa bodega, y al
                # desvincular no hay ninguna línea de solicitud que aprobar, así
                # que la petición viaja en su propia tabla.
                #
                # Mientras tanto el equipo está con el líder: la custodia del
                # que se va ya se cerró y la del que la recibe aún no nace. Si
                # bodega rechaza, se queda con el líder y podrá devolverlo por
                # el camino normal.
                await reasig_repo.crear(
                    solicitud_detalle_uuid=asignacion.solicitud_detalle_uuid,
                    persona_origen_uuid=persona_uuid,
                    persona_destino_uuid=str(payload.persona_receptora_uuid),
                    asignacion_origen_uuid=asignacion.uuid,
                    motivo=f"Desvinculación de {persona.nombre}.",
                )
                traspasos_pedidos = True

            resueltos.append(asignacion.articulo_codigo or "?")

        if not await repo.desactivar_tras_desvincular(persona_uuid):
            # El UPDATE es condicional sobre «sin custodias activas», y acaban de
            # cerrarse todas. Un False aquí solo puede ser que ya estuviera de baja.
            if bloqueada.activo:
                raise PersonaConEquiposError(
                    f"No se pudo desvincular a {persona.nombre}. Vuelve a intentarlo."
                )

        # Dentro de la transaccion a proposito: Postgres solo entrega un NOTIFY
        # al hacer commit, asi que si la desvinculacion se revierte el aviso se
        # descarta solo. Es la misma razon por la que se eligio LISTEN/NOTIFY
        # y no una cola aparte: no hay avisos fantasma que limpiar.
        if traspasos_pedidos and usuario.agencia_uuid:
            await avisos_vivos.avisar_a_bodega(
                conn, usuario.agencia_uuid, "traspaso_pedido"
            )

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="DESVINCULAR_PERSONA",
        detalles={
            "persona_uuid": persona_uuid,
            "nombre": persona.nombre,
            "destino_equipos": payload.destino_equipos,
            "persona_receptora": receptora.nombre if receptora else None,
            "equipos": resueltos,
        },
    )

    if not resueltos:
        return {
            "detail": f"{persona.nombre} quedó desvinculado. No tenía equipos.",
            "equipos": [],
        }
    if payload.destino_equipos == DESTINO_DEVOLVER:
        detalle = (
            f"{persona.nombre} quedó desvinculado. {len(resueltos)} equipo(s) "
            f"quedaron en devolución: {', '.join(resueltos)}. Llévalos a bodega "
            "para que confirmen la recepción."
        )
    else:
        detalle = (
            f"{persona.nombre} quedó desvinculado. Pediste que sus "
            f"{len(resueltos)} equipo(s) pasen a "
            f"{receptora.nombre if receptora else 'otro integrante'}: "
            f"{', '.join(resueltos)}. Bodega tiene que aprobar el traspaso; "
            "mientras tanto los equipos quedan en tu custodia."
        )
    return {"detail": detalle, "equipos": resueltos}


@router_personas.post("/{persona_uuid}/reactivar", response_model=PersonaResponse)
async def reactivar_persona(
    persona_uuid: str,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    repo = PersonaRepository(conn)
    persona = await repo.obtener_por_uuid(persona_uuid)
    if persona is None:
        raise RecursoNoEncontradoError(f"No existe integrante con uuid {persona_uuid}")
    assert_gestion_lider(usuario, persona.agencia_uuid, persona.lider_uuid)
    if not await repo.reactivar(persona_uuid):
        # El UPDATE exige que su cuadrilla pueda recibirlo: reactivar es un alta
        # más. Se relee para decir por qué no, con el mismo mensaje del alta.
        _, motivo = await repo.cuadrilla_admite_gente(persona.cuadrilla_uuid)
        raise CuadrillaNoAdmiteGenteError(
            f"No se puede reactivar a {persona.nombre}. {motivo}"
        )
    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="REACTIVAR_PERSONA",
        detalles={"persona_uuid": persona_uuid},
    )
    reactivada = await repo.obtener_por_uuid(persona_uuid)
    assert reactivada is not None
    return reactivada


# ---------------------------------------------------------------------------
# Reasignaciones — traspasos internos que bodega evalúa
# ---------------------------------------------------------------------------
# Bodega sigue cada cambio de manos dentro de las cuadrillas. En una renovación
# eso ya se cumple (aprueba la línea y el destino del equipo viejo va dentro),
# pero al desvincular a un integrante no hay línea que aprobar: el traspaso
# viaja por aquí.


async def _traspasos_del_kit(
    conn: asyncpg.Connection,
    peticion: ReasignacionResponse,
) -> list[ReasignacionResponse]:
    """El traspaso pedido y los del resto de su kit, todos sin resolver.

    Un kit se evalúa entero desde el equipo principal, igual que al aprobar,
    prorrogar y devolver. Si bodega pudiera resolver el iMac y el cargador por
    separado, el kit acabaría partido entre un integrante y la bodega.

    Si el artículo no forma kit, devuelve solo el suyo y el bucle de arriba se
    comporta igual que antes.
    """
    if peticion.es_accesorio_kit:
        raise EstadoSolicitudInvalidoError(
            "Este accesorio se resuelve junto con el equipo principal del kit. "
            "Usa la tarjeta del equipo."
        )
    if not peticion.solicitud_uuid or not peticion.articulo_uuid:
        return [peticion]

    uuids = await uuids_del_kit(conn, peticion.articulo_uuid)
    if len(uuids) <= 1:
        return [peticion]

    hermanos = await ReasignacionRepository(conn).listar_pendientes_del_kit(
        peticion.solicitud_uuid, uuids
    )
    # El pedido primero: si algo falla, el mensaje habla del equipo que el
    # bodeguero tenía delante.
    return [peticion] + [h for h in hermanos if h.uuid != peticion.uuid]


@router_reasignaciones.get(
    "",
    response_model=list[ReasignacionResponse],
    summary="Traspasos de equipo entre integrantes",
    description=(
        "Bodega ve los de su agencia; un líder solo los de su cuadrilla. "
        "Con `solo_pendientes` se acota a los que esperan decisión."
    ),
)
async def listar_reasignaciones(
    agencia_uuid: str | None = Query(default=None),
    solo_pendientes: bool = Query(default=False),
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LIDER)),
):
    agencia = agencia_lectura_efectiva(usuario, agencia_uuid)
    return await ReasignacionRepository(conn).listar(
        agencia_uuid=agencia,
        lider_uuid=lider_lectura_efectiva(usuario, None),
        solo_pendientes=solo_pendientes,
    )


@router_reasignaciones.post(
    "/{reasignacion_uuid}/aprobar",
    response_model=ReasignacionResponse,
    summary="Aprobar un traspaso entre integrantes",
    description=(
        "Solo bodega. Al aprobar nace la custodia del integrante que recibe. "
        "El equipo nunca vuelve a bodega: no salió de la cuadrilla."
    ),
)
async def aprobar_reasignacion(
    reasignacion_uuid: str,
    payload: EvaluarReasignacionRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    repo = ReasignacionRepository(conn)
    asig_repo = AsignacionRepository(conn)
    persona_repo = PersonaRepository(conn)

    peticion = await repo.obtener_por_uuid(reasignacion_uuid)
    if peticion is None:
        raise RecursoNoEncontradoError(
            f"No existe el traspaso {reasignacion_uuid}"
        )
    assert_agencia_propia(usuario, peticion.agencia_uuid)
    if not peticion.pendiente:
        raise EstadoSolicitudInvalidoError(
            f"Este traspaso ya está {peticion.estado}."
        )

    destino = await persona_repo.obtener_por_uuid(peticion.persona_destino_uuid)
    if destino is None:
        raise RecursoNoEncontradoError("El integrante que recibe ya no existe.")
    if not destino.activo:
        # Puede haberse dado de baja entre la petición y la evaluación.
        raise DestinoEquiposInvalidoError(
            f"«{destino.nombre}» fue dado de baja: no puede recibir el equipo. "
            "Rechaza el traspaso y el líder decidirá qué hacer."
        )

    del_kit = await _traspasos_del_kit(conn, peticion)
    sol_repo = SolicitudRepository(conn)

    async with conn.transaction():
        for t in del_kit:
            # El equipo tiene que seguir fuera de bodega para poder cambiar de
            # manos. Sin esta comprobación se podía crear una custodia sobre una
            # línea ya devuelta:
            #
            #   1. el traspaso queda pendiente y la línea sigue «entregada»
            #   2. el líder pide la devolución y bodega la confirma
            #      —`confirmar_devolucion` solo mira custodias ACTIVAS, y la del
            #      origen ya se cerró al crearse el traspaso, así que no la frena—
            #   3. el artículo pasa a Disponibles
            #   4. bodega aprueba el traspaso: el equipo consta en la estantería
            #      y en manos de un integrante a la vez.
            #
            # `ux_asignacion_activa` no lo cubre: impide dos custodias vivas
            # sobre la misma línea, no una custodia sobre una línea devuelta.
            linea = await sol_repo.obtener_linea(t.solicitud_detalle_uuid)
            if linea is None:
                raise RecursoNoEncontradoError(
                    f"No se encontró la línea de {t.articulo_codigo}."
                )
            if linea["estado_nombre"] not in _ESTADOS_EQUIPO_FUERA:
                raise EstadoSolicitudInvalidoError(
                    f"{t.articulo_codigo} ya no está en el equipo: su línea "
                    f"está «{linea['estado_nombre']}». El traspaso quedó sin "
                    "efecto, recházalo."
                )

            # La custodia nace primero para poder guardar su uuid en la
            # petición: si el índice `ux_asignacion_activa` la rechaza (alguien
            # más tiene ya ese equipo), la aprobación entera se revierte.
            nueva_uuid = await asig_repo.crear(
                t.solicitud_detalle_uuid,
                t.persona_destino_uuid,
                f"Recibida al aprobar bodega el traspaso desde "
                f"{t.persona_origen_nombre}.",
            )
            if nueva_uuid is None:
                # El INSERT es condicional sobre «la ficha puede recibir».
                # Entre pedir el traspaso y aprobarlo cabe una baja, un
                # archivado o el apagado del líder de destino. La aprobación
                # entera se revierte; esto solo nombra el motivo.
                raise DestinatarioNoValidoError(
                    await PersonaRepository(conn).motivo_no_puede_recibir(
                        t.persona_destino_uuid
                    )
                    or f"{t.persona_destino_nombre} ya no puede recibir equipos."
                )
            # El líder pidió este cambio de manos y bodega acaba de
            # autorizarlo. Una por línea, igual que en la aprobación de una
            # solicitud: en un kit se traspasan padre y accesorios.
            await NotificacionRepository(conn).crear(
                t.solicitud_detalle_uuid, TIPO_TRASPASO_APROBADO
            )
            if not await repo.aprobar(
                t.uuid, usuario.uuid, nueva_uuid, payload.comentario
            ):
                # El UPDATE es condicional sobre «sigue pendiente»: si no tocó
                # nada, otro bodeguero lo resolvió mientras tanto.
                raise EstadoSolicitudInvalidoError(
                    "Otro usuario resolvió este traspaso mientras lo evaluabas."
                )

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="APROBAR_REASIGNACION",
        detalles={
            "reasignacion_uuid": reasignacion_uuid,
            "articulo": peticion.articulo_codigo,
            "de": peticion.persona_origen_nombre,
            "a": peticion.persona_destino_nombre,
            "kit": [t.articulo_codigo for t in del_kit],
        },
    )
    return await repo.obtener_por_uuid(reasignacion_uuid)


@router_reasignaciones.post(
    "/{reasignacion_uuid}/rechazar",
    response_model=ReasignacionResponse,
    summary="Rechazar un traspaso entre integrantes",
    description=(
        "Solo bodega. Al rechazar, el equipo queda automáticamente en "
        "devolución: la persona que lo tenía ya no está y no va a pasar a "
        "nadie, así que vuelve a bodega. El líder tiene que llevarlo y el "
        "bodeguero confirmar la recepción."
    ),
)
async def rechazar_reasignacion(
    reasignacion_uuid: str,
    payload: EvaluarReasignacionRequest,
    conn: asyncpg.Connection = Depends(get_connection),
    usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_BODEGA)),
):
    repo = ReasignacionRepository(conn)
    peticion = await repo.obtener_por_uuid(reasignacion_uuid)
    if peticion is None:
        raise RecursoNoEncontradoError(
            f"No existe el traspaso {reasignacion_uuid}"
        )
    assert_agencia_propia(usuario, peticion.agencia_uuid)
    if not peticion.pendiente:
        raise EstadoSolicitudInvalidoError(
            f"Este traspaso ya está {peticion.estado}."
        )

    sol_repo = SolicitudRepository(conn)
    estado_dev = await sol_repo.uuid_estado_solicitud("devolucion_solicitada")
    if estado_dev is None:
        raise EstadoCatalogoFaltanteError("devolucion_solicitada")

    motivo = (
        f"Traspaso rechazado por bodega. El equipo era de "
        f"{peticion.persona_origen_nombre}, que fue desvinculado."
    )
    comentario = (payload.comentario or "").strip() or None

    del_kit = await _traspasos_del_kit(conn, peticion)

    async with conn.transaction():
        for t in del_kit:
            if not await repo.rechazar(t.uuid, usuario.uuid, comentario):
                raise EstadoSolicitudInvalidoError(
                    "Otro usuario resolvió este traspaso mientras lo evaluabas."
                )
            # Este pesa más que la aprobación: el equipo se queda con el líder,
            # y sin aviso sigue creyendo que ya cambió de manos.
            await NotificacionRepository(conn).crear(
                t.solicitud_detalle_uuid, TIPO_TRASPASO_RECHAZADO
            )

            # El equipo VUELVE a bodega, no se queda con el líder.
            #
            # Al rechazar, la persona que lo tenía ya no está en la cuadrilla y
            # el equipo no va a pasar a nadie: dejarlo indefinidamente en manos
            # del líder es como se pierden los computadores. Se manda a
            # devolución para que bodega recupere el control y confirme la
            # recepción en mano.
            #
            # A `devolucion_solicitada` y no directo a Disponibles: el equipo
            # sigue físicamente fuera de bodega hasta que lo reciba.
            # Solo si la línea sigue «entregada». Si ya está en devolución o
            # devuelta, el equipo va camino de bodega igual y el objetivo del
            # rechazo está cumplido: lo que hay que registrar es el rechazo, no
            # el estado.
            #
            # Antes se exigía sin mirar, y eso dejaba el traspaso IRRESOLUBLE:
            # aprobar daba 409 porque la línea ya no estaba entregada, y
            # rechazar daba otro 409 al no poder moverla, revirtiendo el rechazo
            # entero. Cerrado por los dos lados y sin salida.
            linea_actual = await sol_repo.obtener_linea(t.solicitud_detalle_uuid)
            sigue_entregada = (
                linea_actual is not None
                and linea_actual["estado_nombre"] == "entregada"
            )
            if sigue_entregada and not await sol_repo.solicitar_devolucion(
                t.solicitud_detalle_uuid, estado_dev, motivo, comentario
            ):
                raise EstadoSolicitudInvalidoError(
                    f"No se pudo poner {t.articulo_codigo} en devolución. "
                    "Revisa el estado de la línea."
                )

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="RECHAZAR_REASIGNACION",
        detalles={
            "reasignacion_uuid": reasignacion_uuid,
            "articulo": peticion.articulo_codigo,
            "motivo": comentario,
            "resultado": "equipo enviado a devolución",
            "kit": [t.articulo_codigo for t in del_kit],
        },
    )
    return await repo.obtener_por_uuid(reasignacion_uuid)
