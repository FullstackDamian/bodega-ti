"""Service de solicitud — carrito atómico + hitos por línea."""

import json
import shutil
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg

from app.core import avisos_vivos
from app.core.catalogo import CODIGO_DISPONIBLES, es_bodega
from app.core.exceptions import (
    AppError,
    ArticuloNoDisponibleError,
    ArticuloRelacionInvalidaError,
    DestinatarioNoValidoError,
    EstadoCatalogoFaltanteError,
    PermisoDenegadoError,
    RecursoNoEncontradoError,
)
from app.core.tenant import (
    assert_agencia_propia,
    assert_gestion_lider,
    es_lider,
)
from app.repositories.agencia_config_repository import AgenciaConfigRepository
from app.repositories.articulo_repository import ArticuloRepository
from app.repositories.asignacion_repository import (
    AsignacionRepository,
    CuadrillaRepository,
    PersonaRepository,
    ReasignacionRepository,
    RenovacionRepository,
)
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.repositories.notificacion_repository import (
    TIPO_APROBACION,
    TIPO_DEVOLUCION_CONFIRMADA,
    TIPO_DEVOLUCION_RECHAZADA,
    TIPO_PRORROGA_APROBADA,
    TIPO_PRORROGA_RECHAZADA,
    TIPO_RECHAZO,
    NotificacionRepository,
)
from app.repositories.reserva_repository import ReservaRepository
from app.repositories.solicitud_repository import (
    LineaAPersistir,
    SolicitudRepository,
)
from app.schemas.articulo import uuids_de_incluidos
from app.schemas.asignacion import (
    DESTINO_DEVOLVER,
    DESTINO_REASIGNAR,
    TIPO_PERMANENTE,
)
from app.schemas.solicitud import (
    DevolverLineaRequest,
    EntregarLineaRequest,
    LineaColaResponse,
    LineaSolicitudCreate,
    ProrrogarLineaRequest,
    ResumenSolicitudesResponse,
    SolicitudCreate,
    SolicitudResponse,
)
from app.schemas.usuario import UsuarioEnSesion
from app.services.devolucion_storage import (
    carpeta_devolucion,
    guardar_imagenes_devolucion,
    listar_rutas_publicas_devolucion,
)


class EstadoSolicitudInvalidoError(AppError):
    status_code = 409
    code = "ESTADO_SOLICITUD_INVALIDO"

    def __init__(self, detail: str = "La línea no está en el estado esperado para esta acción."):
        super().__init__(detail)


class LiderSinEquipoError(AppError):
    status_code = 409
    code = "LIDER_SIN_EQUIPO"


class ModalidadNoHabilitadaError(AppError):
    """Gate temporal: las asignaciones permanentes aún no están abiertas.

    Existe para poder añadir ck_solicitud_detalle_permanente_sin_plazo (F4) con
    la garantía de que no hay ni una línea permanente en la base. Sin este gate,
    entre el deploy del código y la migración podrían crearse permanentes que
    después el VALIDATE CONSTRAINT rechazaría.

    Se retira en F5, junto con el selector de modalidad del formulario.
    """

    status_code = 409
    code = "MODALIDAD_NO_HABILITADA"

    def __init__(self) -> None:
        super().__init__(
            "Las asignaciones permanentes todavía no están habilitadas. "
            "Solicita el equipo como préstamo por tiempo."
        )


async def _uuid_estado_linea(repo: SolicitudRepository, nombre: str) -> str:
    valor = await repo.uuid_estado_solicitud(nombre)
    if valor is None:
        raise EstadoCatalogoFaltanteError(nombre)
    return valor


def _generar_referencia() -> str:
    return f"REQ-{date.today().year}-{uuid.uuid4().hex[:6].upper()}"


_ESTADO_DISPONIBLES = CODIGO_DISPONIBLES


def _incluidos_de_fila(fila: dict[str, Any]) -> dict[str, Any]:
    raw = fila.get("incluidos")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else {}
    return {}


def _es_padre_kit(fila: dict[str, Any]) -> bool:
    return bool(uuids_de_incluidos(_incluidos_de_fila(fila)))


async def _padre_de_relacion(
    repo: ArticuloRepository, uuid_relacion: str
) -> dict[str, Any] | None:
    for fila in await repo.listar_por_relacion(uuid_relacion):
        if _es_padre_kit(fila):
            return fila
    return None


async def _uuids_kit_de_articulo(
    repo: ArticuloRepository, articulo_uuid: str
) -> list[str]:
    """Padre + incluidos del kit. Si no hay relación, solo el artículo."""
    filas = await repo.listar_campos_kit([articulo_uuid])
    if not filas:
        return [articulo_uuid]
    fila = filas[0]
    if _es_padre_kit(fila):
        hijos = [h for h in uuids_de_incluidos(_incluidos_de_fila(fila)) if h != articulo_uuid]
        return [articulo_uuid, *hijos]
    rel = fila.get("uuid_relacion")
    if not rel:
        return [articulo_uuid]
    padre = await _padre_de_relacion(repo, rel)
    if not padre:
        return [articulo_uuid]
    padre_uuid = padre["uuid"]
    hijos = [h for h in uuids_de_incluidos(_incluidos_de_fila(padre)) if h != padre_uuid]
    return [padre_uuid, *hijos]


async def uuids_del_kit(
    conn: asyncpg.Connection, articulo_uuid: str
) -> list[str]:
    """Padre y accesorios del kit al que pertenece el artículo.

    Si no forma kit devuelve solo el suyo, de modo que quien la llame no tenga
    que ramificar. Pública porque el dominio de asignación también necesita
    resolver kits —los traspasos se evalúan en bloque, igual que las líneas— y
    duplicar la lógica dejaría dos definiciones de «qué es un kit».
    """
    return await _uuids_kit_de_articulo(ArticuloRepository(conn), articulo_uuid)


async def _asegurar_accion_kit_desde_padre(
    art_repo: ArticuloRepository,
    articulo_uuid: str,
    *,
    detalle: str,
) -> None:
    """Acciones de kit (aprobar, prórroga, devolución) solo desde el equipo padre."""
    filas = await art_repo.listar_campos_kit([articulo_uuid])
    if not filas:
        return
    fila = filas[0]
    if _es_padre_kit(fila):
        return
    if fila.get("uuid_relacion"):
        raise EstadoSolicitudInvalidoError(detalle)


async def _asegurar_evaluacion_desde_padre(
    art_repo: ArticuloRepository,
    articulo_uuid: str,
) -> None:
    await _asegurar_accion_kit_desde_padre(
        art_repo,
        articulo_uuid,
        detalle=(
            "Este accesorio se aprueba o rechaza con el equipo principal. "
            "Usa la línea del padre del kit."
        ),
    )


async def _lineas_kit_en_estados(
    repo: SolicitudRepository,
    art_repo: ArticuloRepository,
    solicitud_uuid: str,
    articulo_uuid: str,
    estados: set[str],
) -> list:
    """Líneas del mismo kit en esta solicitud cuyo estado está en `estados`."""
    kit_uuids = set(await _uuids_kit_de_articulo(art_repo, articulo_uuid))
    return [
        ln
        for ln in await repo.listar_lineas(solicitud_uuid)
        if ln.estado_nombre in estados and ln.articulo_uuid in kit_uuids
    ]


async def _lineas_kit_pendientes(
    repo: SolicitudRepository,
    art_repo: ArticuloRepository,
    solicitud_uuid: str,
    articulo_uuid: str,
) -> list:
    """Líneas pendientes del mismo kit en esta solicitud (equipo + incluidos)."""
    return await _lineas_kit_en_estados(
        repo, art_repo, solicitud_uuid, articulo_uuid, {"pendiente"}
    )


async def _resolver_kit_solicitud(
    conn: asyncpg.Connection,
    pedidos_lineas: list[LineaSolicitudCreate],
    agencia_uuid: str,
) -> tuple[list[LineaAPersistir], int]:
    """Expande cada equipo a padre + incluidos. Devuelve (líneas a crear, unidades).

    Los accesorios heredan del equipo padre el integrante y el tipo: si el iMac
    es permanente y va para Ana, su cargador también. Sin esto el cargador
    quedaría sin destinatario y al entregarlo no nacería su asignación.

    Lo que NO se hereda es la renovación. `reemplaza_asignacion_uuid` apunta a
    UNA asignación concreta, y una asignación es de una línea: si los accesorios
    la heredaran, varias líneas reclamarían reemplazar la misma —y el índice
    `ux_renovacion_viva_por_asignacion` las rechazaría.

    Eso no significa que el kit viejo se parta: el enlace vive solo en la raíz,
    pero al aplicarse arrastra el kit entero. Un kit se renueva como unidad,
    igual que se aprueba, se prorroga y se devuelve. Ver `_aplicar_renovacion`.
    """
    repo = ArticuloRepository(conn)
    # Metadatos de lo que el usuario pidió explícitamente, por artículo.
    meta_pedida = {ln.articulo_uuid: ln for ln in pedidos_lineas}
    unicos = list(dict.fromkeys(ln.articulo_uuid for ln in pedidos_lineas))
    filas = await repo.listar_campos_kit(unicos)
    por_uuid = {f["uuid"]: f for f in filas}
    raices: list[str] = []
    meta_por_raiz: dict[str, LineaSolicitudCreate] = {}

    for articulo_uuid in unicos:
        fila = por_uuid.get(articulo_uuid)
        if fila is None:
            raise RecursoNoEncontradoError(f"No existe artículo {articulo_uuid}")
        if fila["agencia_uuid"] != agencia_uuid:
            raise ArticuloRelacionInvalidaError(
                f"El artículo «{fila['nombre']}» no pertenece a tu agencia."
            )
        raiz_uuid = articulo_uuid
        if not _es_padre_kit(fila) and fila.get("uuid_relacion"):
            padre = await _padre_de_relacion(repo, fila["uuid_relacion"])
            if padre:
                raiz_uuid = padre["uuid"]
                por_uuid[raiz_uuid] = padre
        if raiz_uuid not in raices:
            raices.append(raiz_uuid)
        # Si el usuario pidió un accesorio, su elección manda sobre todo el kit.
        meta_por_raiz.setdefault(raiz_uuid, meta_pedida[articulo_uuid])

    expandido: list[LineaAPersistir] = []
    vistos: set[str] = set()
    for raiz_uuid in raices:
        raiz = por_uuid.get(raiz_uuid)
        if raiz is None:
            cargadas = await repo.listar_campos_kit([raiz_uuid])
            if not cargadas:
                raise RecursoNoEncontradoError(f"No existe artículo {raiz_uuid}")
            raiz = cargadas[0]
            por_uuid[raiz_uuid] = raiz
        hijos = [h for h in uuids_de_incluidos(_incluidos_de_fila(raiz)) if h != raiz_uuid]
        miembros = [raiz_uuid, *hijos]
        filas_miembros = await repo.listar_campos_kit(miembros)
        hallados = {f["uuid"]: f for f in filas_miembros}
        for miembro_uuid in miembros:
            miembro = hallados.get(miembro_uuid)
            if miembro is None:
                raise RecursoNoEncontradoError(
                    f"No existe el accesorio {miembro_uuid} del equipo «{raiz['nombre']}»."
                )
            if miembro["agencia_uuid"] != agencia_uuid:
                raise ArticuloRelacionInvalidaError(
                    f"El artículo «{miembro['nombre']}» no pertenece a tu agencia."
                )
            if miembro.get("estado_codigo") != _ESTADO_DISPONIBLES:
                raise ArticuloRelacionInvalidaError(
                    f"No se puede solicitar «{raiz['nombre']}»: "
                    f"«{miembro['nombre']}» no está disponible."
                )
            if miembro_uuid in vistos:
                continue
            vistos.add(miembro_uuid)
            meta = meta_por_raiz[raiz_uuid]
            es_raiz = miembro_uuid == raiz_uuid
            expandido.append(
                LineaAPersistir(
                    articulo_uuid=miembro_uuid,
                    persona_uuid=meta.persona_uuid,
                    tipo_asignacion=meta.tipo_asignacion,
                    # Solo la raíz renueva; los accesorios no (ver docstring).
                    reemplaza_linea_uuid=(
                        meta.reemplaza_linea_uuid if es_raiz else None
                    ),
                    reemplaza_asignacion_uuid=(
                        meta.reemplaza_asignacion_uuid if es_raiz else None
                    ),
                    destino_equipo_reemplazado=(
                        meta.destino_equipo_reemplazado if es_raiz else None
                    ),
                    # Va con el destino: los tres campos de la renovación son
                    # uno solo repartido en tres columnas, y ck_solicitud_detalle_
                    # reasignar_destinatario los exige coherentes.
                    reasignar_a_persona_uuid=(
                        meta.reasignar_a_persona_uuid if es_raiz else None
                    ),
                )
            )

    return expandido, len(raices)


# Abierto en F5, una vez que ck_solicitud_detalle_permanente_sin_plazo está en
# la base y validado. Se deja la bandera para poder cerrar la modalidad sin
# desplegar código si algo saliera mal en producción.
PERMANENTES_HABILITADAS = True


async def _validar_integrantes(
    conn: asyncpg.Connection,
    lineas: list[LineaSolicitudCreate],
    usuario: UsuarioEnSesion,
) -> None:
    """Cada integrante indicado debe ser de una cuadrilla de quien pide.

    Sin esto, un líder podría solicitar equipos a nombre del integrante de otro
    con solo poner su uuid en el payload. `assert_gestion_lider` ya resuelve el
    reparto de roles: admin cruza, el líder solo lo suyo, y el bodeguero no pasa
    —si un bodeguero pide algo, es para sí mismo y va sin integrante.
    """
    # El destinatario del equipo VIEJO se valida igual que el del nuevo: es
    # otro integrante recibiendo un equipo, y sin esta comprobación un líder
    # podría empujarle un equipo al integrante de otro poniendo su uuid.
    uuids = {ln.persona_uuid for ln in lineas if ln.persona_uuid}
    uuids |= {ln.reasignar_a_persona_uuid for ln in lineas if ln.reasignar_a_persona_uuid}
    if not uuids:
        return
    repo = PersonaRepository(conn)
    for persona_uuid in uuids:
        persona = await repo.obtener_por_uuid(persona_uuid)
        if persona is None:
            raise RecursoNoEncontradoError(
                f"No existe integrante con uuid {persona_uuid}"
            )
        if not persona.activo:
            raise AppError(
                f"«{persona.nombre}» está dado de baja y no puede recibir equipos."
            )
        assert_gestion_lider(usuario, persona.agencia_uuid, persona.lider_uuid)


# Estados en los que la línea todavía sostiene el equipo y puede renovarse.
#
# Solo `entregada`. Los otros dos estados en los que el equipo sigue fuera de
# bodega quedan fuera, y por el mismo motivo: **hay algo a medio resolver**.
#
#   devolucion_solicitada — el equipo ya va camino de bodega; renovar sería
#                           reemplazar algo que se está soltando.
#   extension_solicitada  — hay una prórroga esperando decisión de bodega.
#
# Permitir aquí la prórroga sería un error: al entregar
# el reemplazo, `_aplicar_renovacion` intenta mover la línea vieja y se topa con
# una prórroga a medio resolver que nadie sabe qué hacer con — y por el camino
# «reasignar» la línea ni siquiera cambia de estado, así que a bodega le queda
# en la cola una prórroga de un equipo que ya cambió de manos.
#
# Se cierra ARRIBA, no abajo: es más barato no aceptar la renovación que
# inventar qué pasa con la prórroga. Que bodega resuelva la prórroga primero.
_ESTADOS_RENOVABLES = ("entregada",)


async def _validar_renovacion_de_linea(
    conn: asyncpg.Connection,
    sol_repo: "SolicitudRepository",
    asig_repo: AsignacionRepository,
    linea: LineaSolicitudCreate,
    usuario: UsuarioEnSesion,
) -> None:
    """Las mismas garantías que por custodia, pero apuntando a la LÍNEA.

    Existe porque la renovación por línea nació sin ellas: el bucle de
    `_validar_renovaciones` hacía `continue` cuando no había
    `reemplaza_asignacion_uuid`, así que la renovación del líder —que nunca la
    tiene— entraba sin que nadie comprobara nada: ni de quién era el equipo, ni
    si seguía en sus manos, ni si el reemplazo era el mismo artículo.

    Se valida contra la línea y no contra la custodia porque la línea existe en
    los dos casos: cuando el equipo lo tiene un integrante y cuando lo tiene el
    líder, que no es `persona` y por tanto no genera custodia.
    """
    vieja = await sol_repo.obtener_linea(str(linea.reemplaza_linea_uuid))
    if vieja is None:
        raise RecursoNoEncontradoError(
            f"No existe la línea {linea.reemplaza_linea_uuid} que dices renovar."
        )
    assert_gestion_lider(
        usuario,
        str(vieja["agencia_uuid"]),
        str(vieja["lider_uuid"]) if vieja["lider_uuid"] else None,
    )
    if vieja["estado_nombre"] not in _ESTADOS_RENOVABLES:
        # El mensaje dice qué hacer, no solo que no. El nombre interno del
        # estado no le sirve a nadie: quien pulsa «Renovar» necesita saber que
        # hay algo esperando a bodega y que se destraba solo.
        motivos = {
            "extension_solicitada": (
                "Ese equipo tiene una prórroga esperando a bodega. En cuanto la "
                "resuelvan podrás renovarlo."
            ),
            "devolucion_solicitada": (
                "Ese equipo ya está en devolución. Cuando bodega lo reciba, pide "
                "uno nuevo por el camino normal."
            ),
        }
        raise EstadoSolicitudInvalidoError(
            motivos.get(
                vieja["estado_nombre"],
                f"Ese equipo está «{vieja['estado_nombre']}»: no hay nada que renovar.",
            )
        )
    if str(vieja["articulo_uuid"]) == str(linea.articulo_uuid):
        raise AppError(
            "El equipo de reemplazo tiene que ser distinto del que se renueva."
        )
    if await sol_repo.hay_renovacion_viva_de_linea(str(linea.reemplaza_linea_uuid)):
        raise EstadoSolicitudInvalidoError(
            "Ese equipo ya tiene una renovación en curso. Espera a que bodega "
            "la resuelva antes de pedir otra."
        )
    # Reasignárselo a quien ya lo tiene no es un traspaso. Si lo tiene el líder
    # no hay custodia y cualquier integrante es destino válido.
    if linea.destino_equipo_reemplazado == DESTINO_REASIGNAR:
        actual = await asig_repo.obtener_activa_de_linea(
            str(linea.reemplaza_linea_uuid)
        )
        if (
            actual is not None
            and linea.reasignar_a_persona_uuid
            and str(linea.reasignar_a_persona_uuid) == str(actual.persona_uuid)
        ):
            raise AppError(
                f"{actual.persona_nombre} ya tiene ese equipo: elige a otro "
                "integrante o marca «devolver a bodega»."
            )


async def _validar_renovaciones(
    conn: asyncpg.Connection,
    lineas: list[LineaSolicitudCreate],
    usuario: UsuarioEnSesion,
) -> None:
    """La asignación que se dice reemplazar tiene que existir, estar viva y ser suya.

    El `FOR UPDATE` no está aquí sino en la entrega: aquí solo se comprueba que
    la petición tenga sentido cuando se levanta. La garantía dura de que no haya
    dos renovaciones vivas sobre el mismo equipo la da
    `ux_renovacion_viva_por_asignacion` en la base, porque dos líderes pulsando
    a la vez no los separa ningún `if`.
    """
    asig_repo = AsignacionRepository(conn)
    sol_repo = SolicitudRepository(conn)
    for linea in lineas:
        if linea.reemplaza_linea_uuid:
            await _validar_renovacion_de_linea(
                conn, sol_repo, asig_repo, linea, usuario
            )
            continue
        if not linea.reemplaza_asignacion_uuid:
            continue
        anterior = await asig_repo.obtener_por_uuid(linea.reemplaza_asignacion_uuid)
        if anterior is None:
            raise RecursoNoEncontradoError(
                f"No existe la asignación {linea.reemplaza_asignacion_uuid} que dices renovar."
            )
        assert_gestion_lider(usuario, anterior.agencia_uuid, anterior.lider_uuid)
        if not anterior.activa:
            raise EstadoSolicitudInvalidoError(
                f"El equipo {anterior.articulo_codigo} ya no está en manos de "
                f"{anterior.persona_nombre}: no hay nada que renovar."
            )
        if anterior.articulo_uuid == linea.articulo_uuid:
            raise AppError(
                "El equipo de reemplazo tiene que ser distinto del que se renueva."
            )
        # La MISMA guarda que el camino por línea, resuelta contra la línea de
        # esta custodia. El índice `ux_renovacion_viva_por_asignacion` solo ve
        # custodia contra custodia, así que sin esto una renovación por línea y
        # otra por custodia sobre el mismo equipo no se veían entre sí y bodega
        # acababa con dos reemplazos vivos de una sola máquina.
        if await sol_repo.hay_renovacion_viva_de_linea(
            str(anterior.solicitud_detalle_uuid)
        ):
            raise EstadoSolicitudInvalidoError(
                "Ese equipo ya tiene una renovación en curso. Espera a que bodega "
                "la resuelva antes de pedir otra."
            )
        # Reasignárselo a quien ya lo tiene no es un traspaso. Sin esta
        # comprobación lo pararía `ck_reasignacion_personas_distintas`, pero al
        # aplicarse en la entrega y sin traducción a error de negocio, el
        # bodeguero vería un 500 opaco a mitad de entregar.
        if (
            linea.destino_equipo_reemplazado == DESTINO_REASIGNAR
            and linea.reasignar_a_persona_uuid
            and str(linea.reasignar_a_persona_uuid) == str(anterior.persona_uuid)
        ):
            raise AppError(
                f"{anterior.persona_nombre} ya tiene {anterior.articulo_codigo}: "
                "elige a otro integrante o marca «devolver a bodega»."
            )


async def _aplicar_renovacion(
    conn: asyncpg.Connection,
    linea: dict[str, Any],
    asignacion_nueva_uuid: str | None,
    usuario: UsuarioEnSesion,
) -> None:
    """Cierra la custodia vieja, manda el equipo viejo a su destino y firma el recibo.

    Se llama DENTRO de la transacción de `entregar_linea`: o el equipo nuevo
    sale de bodega y el viejo queda resuelto, o no pasa ninguna de las dos cosas.
    Sin esa atomicidad el integrante podría quedar figurando con los dos.

    UN KIT SE RENUEVA ENTERO. El enlace `reemplaza_asignacion_uuid` apunta a una
    sola asignación —la del equipo principal— porque una asignación es de una
    línea. Pero al aplicarlo se arrastra todo el kit: si el iMac pasa a otro
    integrante, su cargador va con él. Dejar el accesorio a nombre de quien ya
    no tiene el equipo partiría el kit entre dos personas, y es la misma regla
    que ya rige al aprobar, prorrogar y devolver.

    LOS DOS DESTINOS PASAN POR BODEGA. «Devolver» manda el equipo viejo a
    `devolucion_solicitada` y bodega confirma la recepción; «reasignar» deja una
    petición en `reasignacion` y bodega la autoriza o la rechaza. Ninguno de los
    dos cambia de manos por su cuenta: es la misma regla que rige la
    desvinculación de un integrante.
    """
    repo = SolicitudRepository(conn)
    art_repo = ArticuloRepository(conn)
    asig_repo = AsignacionRepository(conn)

    # LO QUE SE REEMPLAZA ES UNA LÍNEA, NO UNA CUSTODIA.
    #
    # Una custodia solo existe cuando el equipo bajó al segundo escalón. Si lo
    # tiene el LÍDER —lo pidió para sí, le volvió al desvincular a alguien, o
    # está de paso esperando un traspaso— no hay ninguna, y hasta hoy eso
    # dejaba al líder sin poder renovar lo suyo: la pantalla ni pintaba el
    # botón, porque no tenía a qué apuntar.
    #
    # La línea existe en los dos casos, así que es lo canónico. La custodia se
    # DERIVA de ella, que es la doctrina de todo el proyecto.
    #
    # `reemplaza_asignacion_uuid` se sigue aceptando por las líneas que ya la
    # usan; de ahí también se saca la línea. Es deuda a retirar.
    linea_vieja_uuid = linea.get("reemplaza_linea_uuid")
    anterior_uuid = linea.get("reemplaza_asignacion_uuid")

    if not linea_vieja_uuid and anterior_uuid:
        vieja = await asig_repo.obtener_por_uuid(str(anterior_uuid))
        linea_vieja_uuid = vieja.solicitud_detalle_uuid if vieja else None
        if linea_vieja_uuid is None:
            raise RecursoNoEncontradoError(
                f"No existe la asignación {anterior_uuid} que esta línea renueva."
            )

    if not linea_vieja_uuid:
        return

    # La custodia viva de esa línea, SI la hay. Sin ella el equipo está en manos
    # del líder y no hay nada que cerrar: el bucle de abajo se salta el cierre y
    # el destino —devolver o reasignar— se aplica igual sobre la línea.
    anterior = await asig_repo.obtener_activa_de_linea(str(linea_vieja_uuid))
    if anterior is not None:
        # Bloqueo pesimista: dos entregas simultáneas se serializan aquí en vez
        # de descubrir el conflicto a medio escribir.
        anterior = await asig_repo.bloquear(anterior.uuid)
        if anterior is not None and not anterior.activa:
            raise EstadoSolicitudInvalidoError(
                f"El equipo {anterior.articulo_codigo} ya fue devuelto o "
                "reasignado: esta renovación ya no aplica. Anúlala y levanta "
                "una nueva."
            )

    destino = linea.get("destino_equipo_reemplazado")
    receptora_uuid = linea.get("reasignar_a_persona_uuid")
    if destino == DESTINO_REASIGNAR and not receptora_uuid:
        raise AppError(
            "La renovación dice «reasignar» pero no indica a qué integrante."
        )

    # El kit completo del equipo que se renueva: padre y accesorios, todos los
    # que sigan en préstamo. Si el artículo no forma kit, esto devuelve solo su
    # propia línea y el bucle de abajo se comporta igual que antes.
    linea_vieja = await repo.obtener_linea(str(linea_vieja_uuid))
    if linea_vieja is None:
        raise RecursoNoEncontradoError(
            "No se encontró la línea del equipo que se renueva."
        )
    lineas_kit = await _lineas_kit_en_estados(
        repo,
        art_repo,
        str(linea_vieja["solicitud_uuid"]),
        str(linea_vieja["articulo_uuid"]),
        {"entregada"},
    )
    if not lineas_kit:
        raise EstadoSolicitudInvalidoError(
            "El equipo que se renueva ya no está en préstamo."
        )

    estado_dev = (
        await _uuid_estado_linea(repo, "devolucion_solicitada")
        if destino == DESTINO_DEVOLVER
        else None
    )
    articulo_nuevo_uuid = str(linea["articulo_uuid"])
    ren_repo = RenovacionRepository(conn)
    reasig_repo = ReasignacionRepository(conn)

    for ln in lineas_kit:
        es_raiz = str(ln.uuid) == str(linea_vieja_uuid)
        activa = await asig_repo.obtener_activa_de_linea(ln.uuid)

        # El `WHERE` de `marcar_retorno_lider` exige que siga abierta. Si no
        # devuelve nada, alguien la cerró entre el SELECT y el UPDATE y este
        # reemplazo ya no tiene sentido: abortar antes de entregar nada.
        if activa is not None and not await asig_repo.marcar_retorno_lider(
            activa.uuid, "Cerrada al entregarse el equipo que la reemplaza."
        ):
            raise EstadoSolicitudInvalidoError(
                "La custodia de ese equipo cambió mientras se entregaba el "
                "reemplazo. Vuelve a intentarlo."
            )

        if destino == DESTINO_DEVOLVER:
            # A `devolucion_solicitada`, NO directo a devuelta: el equipo sigue
            # fuera de bodega hasta que el bodeguero lo reciba en mano. Pasarlo
            # a Disponibles aquí lo pondría en el catálogo estando en un
            # escritorio.
            if not await repo.solicitar_devolucion(
                ln.uuid,
                str(estado_dev),
                "Reemplazado por renovación",
                None,
            ):
                raise EstadoSolicitudInvalidoError(
                    "No se pudo poner en devolución el equipo reemplazado."
                )
        elif activa is not None:
            # «reasignar»: el equipo viejo no vuelve a bodega, pasa de mano a
            # mano dentro de la cuadrilla. Y ESO LO AUTORIZA BODEGA, igual que
            # al desvincular a un integrante: aquí solo queda la petición
            # esperando decisión.
            #
            # Antes la custodia nueva nacía en el acto, y este era el único de
            # los cuatro caminos de cambio de manos que no pasaba por bodega:
            # el mismo hecho resuelto por dos doctrinas distintas, y encima
            # este no aparecía en la cola de traspasos, así que bodega ni se
            # enteraba de que había ocurrido.
            #
            # Mientras la petición está pendiente el equipo queda en custodia
            # del líder: la del que lo tenía se acaba de cerrar arriba y la del
            # que lo recibe aún no nace. Si bodega rechaza, el líder lo devuelve
            # por el camino normal.
            #
            # La línea NO cambia de estado: sigue entregada y, si es por tiempo,
            # mantiene su plazo y sigue contando en KPIs — porque efectivamente
            # sigue fuera de bodega.
            await reasig_repo.crear(
                solicitud_detalle_uuid=ln.uuid,
                persona_origen_uuid=activa.persona_uuid,
                persona_destino_uuid=str(receptora_uuid),
                asignacion_origen_uuid=activa.uuid,
                motivo=(
                    f"Renovación del equipo de {activa.persona_nombre}: el "
                    "reemplazado pasa a otro integrante."
                ),
            )
        # Si `destino` es «reasignar» y la línea no tenía custodia viva, no hay
        # nada que traspasar: ese equipo estaba en manos del líder, no de un
        # integrante. Se queda con él, que es donde ya estaba.
        #
        # El líder no actúa en «Mi equipo», así que a esta rama no se llega desde la interfaz. Una
        # tarjeta de integrante SIEMPRE tiene custodia viva y entra por el
        # `elif` de arriba.

        # Un recibo por cada custodia cerrada, no uno por kit. Es lo que permite
        # que `reabrir_ultimo_retorno` distinga después «esto se cerró porque el
        # integrante entregó el equipo» de «esto se cerró por una devolución que
        # bodega acabó rechazando». Sin recibo del accesorio, el cargador se le
        # reabriría a quien ya no tiene el equipo.
        if activa is not None:
            await ren_repo.registrar(
                asignacion_anterior_uuid=activa.uuid,
                # Solo la raíz enlaza con la custodia nueva: los accesorios
                # nuevos nacen al entregarse sus propias líneas, después.
                asignacion_nueva_uuid=asignacion_nueva_uuid if es_raiz else None,
                solicitud_detalle_uuid=linea["uuid"],
                persona_uuid=activa.persona_uuid,
                articulo_anterior_uuid=str(activa.articulo_uuid),
                articulo_nuevo_uuid=articulo_nuevo_uuid,
                destino_equipo_reemplazado=str(destino),
                persona_receptora_uuid=(
                    str(receptora_uuid) if receptora_uuid else None
                ),
                bodeguero_uuid=usuario.uuid,
                # `persona_receptora_uuid` guarda a quién se DECIDIÓ pasarle el
                # equipo, que es el hecho que el recibo documenta. Si de verdad
                # llegó a sus manos lo dice la fila de `reasignacion`, que es
                # quien lleva la autorización de bodega. El motivo lo deja
                # explícito para que el recibo no se lea como un hecho
                # consumado.
                motivo=(
                    ("Accesorio del kit renovado. " if not es_raiz else "")
                    + (
                        "Traspaso al integrante receptor pendiente de "
                        "autorización de bodega."
                        if destino == DESTINO_REASIGNAR
                        else "Equipo reemplazado enviado a devolución."
                    )
                ),
            )


async def crear_solicitud(
    conn: asyncpg.Connection, payload: SolicitudCreate, usuario: UsuarioEnSesion
) -> SolicitudResponse:
    # Solo piden los líderes de equipo. Bodega evalúa y entrega, no solicita, y
    # un admin administra el sistema pero no retira equipos.
    #
    # Se comprueba por la ficha de líder y no por el rol: alguien es líder
    # cuando tiene ficha activa en `lider`, que es lo que le da cuadrilla e
    # integrantes. Un `team_leader` sin ficha no tendría a quién asignarle nada.
    if not es_lider(usuario):
        raise PermisoDenegadoError(
            "Solo un líder de equipo puede levantar solicitudes de equipos."
        )

    if not usuario.agencia_uuid:
        raise AppError("El usuario no tiene agencia asignada para solicitar.")

    # Entre un relevo y otro, un líder puede quedarse sin equipos. Sigue siendo
    # líder y puede devolver lo que tenga, pero no pedir más.
    if not await CuadrillaRepository(conn).listar(
        lider_uuid=usuario.lider_uuid, solo_activas=True
    ):
        raise LiderSinEquipoError(
            "Ahora mismo no diriges ningún equipo, así que no puedes pedir "
            "artículos. Pide a un administrador que te asigne uno."
        )

    if not PERMANENTES_HABILITADAS and any(
        linea.tipo_asignacion == TIPO_PERMANENTE for linea in payload.articulos
    ):
        raise ModalidadNoHabilitadaError()

    await _validar_integrantes(conn, payload.articulos, usuario)
    await _validar_renovaciones(conn, payload.articulos, usuario)

    config = await AgenciaConfigRepository(conn).obtener_por_agencia(usuario.agencia_uuid)
    lineas_kit, unidades = await _resolver_kit_solicitud(
        conn, payload.articulos, usuario.agencia_uuid
    )
    if unidades > config.max_equipos_por_solicitud:
        raise AppError(
            f"Esta agencia permite máximo {config.max_equipos_por_solicitud} "
            "equipo(s) por solicitud."
        )

    # La fecha necesaria solo aplica a los préstamos con plazo. Si TODAS las
    # líneas son permanentes no hay «hasta cuándo» que validar, y exigirla
    # obligaría al líder a inventar una fecha que después aparecería en el PDF.
    hay_por_tiempo = any(
        linea.tipo_asignacion != TIPO_PERMANENTE for linea in payload.articulos
    )
    if hay_por_tiempo:
        if payload.fecha_necesaria is None:
            raise AppError(
                "Indica hasta cuándo necesitas el equipo para un préstamo por tiempo."
            )
        hoy = date.today()
        if payload.fecha_necesaria < hoy:
            raise AppError("La fecha necesaria no puede ser anterior a hoy.")
        limite = hoy + timedelta(days=config.plazo_maximo_dias)
        if payload.fecha_necesaria > limite:
            raise AppError(
                f"La fecha necesaria no puede superar {config.plazo_maximo_dias} días "
                f"(límite de la agencia: {limite.isoformat()})."
            )

    reserva_repo = ReservaRepository(conn)
    lineas_reservadas: list[LineaAPersistir] = []

    try:
        for linea in lineas_kit:
            ok = await reserva_repo.reservar_articulo(linea.articulo_uuid, usuario.uuid)
            if not ok:
                raise ArticuloNoDisponibleError(linea.articulo_uuid)
            lineas_reservadas.append(linea)

        solicitud_repo = SolicitudRepository(conn)
        estado_pendiente_uuid = await _uuid_estado_linea(solicitud_repo, "pendiente")
        solicitud_uuid = await solicitud_repo.crear_con_lineas(
            referencia=_generar_referencia(),
            usuario_uuid=usuario.uuid,
            agencia_uuid=usuario.agencia_uuid,
            fecha_necesaria=payload.fecha_necesaria,
            motivo=payload.motivo,
            departamento=payload.departamento,
            notas_adicionales=payload.notas_adicionales,
            lineas=lineas_reservadas,
            estado_pendiente_uuid=estado_pendiente_uuid,
        )
    except Exception:
        # Cualquier fallo, no solo los previstos.
        #
        # `get_connection` NO abre transacción, así que cada `reservar_articulo`
        # se confirma solo. Si lo que revienta después es un error del driver
        # —una violación de constraint, por ejemplo— y no se captura aquí, el
        # INSERT hace rollback pero las reservas ya están escritas: el artículo
        # queda «Reservado» para siempre, sin solicitud que lo libere, y sale del
        # inventario disponible sin que nadie sepa por qué.
        #
        # La lista concreta de excepciones era una trampa: cada constraint nueva
        # en solicitud_detalle añadía una forma de fugarse inventario.
        for linea in lineas_reservadas:
            await reserva_repo.liberar_articulo(linea.articulo_uuid)
        raise

    respuesta = await SolicitudRepository(conn).obtener_respuesta(solicitud_uuid)
    if respuesta is None:
        raise RecursoNoEncontradoError("No se pudo leer la solicitud creada.")

    # Bodega tiene algo nuevo en su cola. No se le escribe ninguna fila: su
    # campana deriva de la cola en vivo, así que basta con decirle que vuelva a
    # preguntar.
    #
    # Sin esto se enteraba hasta 45 s después, mientras que abrir la pantalla de
    # Solicitudes se lo enseñaba al instante — dos caminos al mismo dato a
    # velocidades distintas, y el que avisa era el lento.
    if usuario.agencia_uuid:
        await avisos_vivos.avisar_a_bodega(
            conn, usuario.agencia_uuid, "solicitud_nueva"
        )
    return respuesta


async def obtener_solicitud(
    conn: asyncpg.Connection, solicitud_uuid: str, usuario: UsuarioEnSesion
) -> SolicitudResponse:
    repo = SolicitudRepository(conn)
    respuesta = await repo.obtener_respuesta(solicitud_uuid)
    if respuesta is None:
        raise RecursoNoEncontradoError(f"No existe solicitud {solicitud_uuid}")
    _assert_puede_ver(respuesta, usuario)
    return respuesta


async def listar_mis_lineas(
    conn: asyncpg.Connection, usuario: UsuarioEnSesion
) -> list[LineaColaResponse]:
    lineas = await SolicitudRepository(conn).listar_lineas_usuario(usuario.uuid)
    return _enriquecer_imagenes_devolucion(lineas)


async def listar_cola_agencia(
    conn: asyncpg.Connection,
    agencia_uuid: str,
    estados: list[str] | None,
) -> list[LineaColaResponse]:
    lineas = await SolicitudRepository(conn).listar_lineas_agencia(agencia_uuid, estados)
    return _enriquecer_imagenes_devolucion(lineas)


def _enriquecer_imagenes_devolucion(
    lineas: list[LineaColaResponse],
) -> list[LineaColaResponse]:
    """Adjunta rutas reales de evidencia (evita que el front pruebe 25 URLs fantasma)."""
    out: list[LineaColaResponse] = []
    for linea in lineas:
        rutas = listar_rutas_publicas_devolucion(linea.linea_uuid)
        urls = [("/" + r.lstrip("/")) for r in rutas]
        out.append(linea.model_copy(update={"imagenes_devolucion": urls}))
    return out


async def resumen_por_agencia(
    conn: asyncpg.Connection, agencia_uuid: str | None = None
) -> ResumenSolicitudesResponse:
    alerta_dias = 7
    if agencia_uuid:
        alerta_dias = (
            await AgenciaConfigRepository(conn).obtener_por_agencia(agencia_uuid)
        ).alerta_vencimiento_dias
    return await SolicitudRepository(conn).resumen_por_agencia(agencia_uuid, alerta_dias)


def _assert_puede_ver(respuesta: SolicitudResponse, usuario: UsuarioEnSesion) -> None:
    if es_bodega(usuario.rol):
        # Bodeguero solo su agencia; admin cruza (assert_agencia_propia ya lo
        # contempla). Sin esto, conocer un UUID bastaba para leer la solicitud
        # de otra agencia y descargar su PDF.
        assert_agencia_propia(usuario, respuesta.agencia_uuid)
        return
    if respuesta.usuario_uuid != usuario.uuid:
        raise RecursoNoEncontradoError(f"No existe solicitud {respuesta.uuid}")


async def _cargar_linea_pendiente(
    repo: SolicitudRepository,
    linea_uuid: str,
    solicitud_uuid: str,
    usuario: UsuarioEnSesion,
) -> dict:
    """Carga la línea validando que pertenezca a la solicitud y a la agencia.

    Es la puerta de entrada de todas las acciones sobre una línea (aprobar,
    entregar, prorrogar, devolver…), así que el filtro de agencia va aquí una
    sola vez en vez de repetirse en cada acción.
    """
    linea = await repo.obtener_linea(linea_uuid)
    if linea is None or linea["solicitud_uuid"] != solicitud_uuid:
        raise RecursoNoEncontradoError(f"No existe la línea {linea_uuid} en la solicitud.")
    assert_agencia_propia(usuario, linea.get("agencia_uuid"))
    return linea


async def aprobar_linea(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """Aprueba la línea. Si es un kit, aprueba también las demás pendientes del kit.

    En kits, la acción solo se acepta desde el equipo padre (un clic).
    Los artículos siguen Reservados hasta la entrega (esa sí es por línea).
    """
    repo = SolicitudRepository(conn)
    art_repo = ArticuloRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)
    if linea["estado_nombre"] != "pendiente":
        raise EstadoSolicitudInvalidoError("Solo se pueden aprobar líneas en estado pendiente.")

    await _asegurar_evaluacion_desde_padre(art_repo, linea["articulo_uuid"])

    lineas_kit = await _lineas_kit_pendientes(
        repo, art_repo, solicitud_uuid, linea["articulo_uuid"]
    )
    estado_uuid = await _uuid_estado_linea(repo, "aprobada")
    ahora = datetime.now(UTC)

    notif_repo = NotificacionRepository(conn)

    async with conn.transaction():
        for ln in lineas_kit:
            ok = await repo.marcar_evaluacion(ln.uuid, estado_uuid, usuario.uuid, ahora)
            if not ok:
                raise EstadoSolicitudInvalidoError()
            # El aviso nace en la MISMA transacción que la decisión: o bodega
            # aprueba y el líder se entera, o no pasa ninguna de las dos cosas.
            # Un aviso de algo que no ocurrió sería peor que no avisar.
            #
            # Una por línea, también en los kits: el líder ve «te aprobaron el
            # iMac» y «te aprobaron su cargador», que es lo que le van a
            # entregar. El destinatario lo deriva el propio INSERT.
            await notif_repo.crear(ln.uuid, TIPO_APROBACION)

    respuesta = await repo.obtener_respuesta(solicitud_uuid)
    if respuesta is None:
        raise RecursoNoEncontradoError(f"No existe solicitud {solicitud_uuid}")

    config = await AgenciaConfigRepository(conn).obtener_por_agencia(respuesta.agencia_uuid)
    if config.notificar_confirmacion_mail:
        LogAccesoRepository.registrar_en_background(
            usuario_correo=usuario.correo,
            accion="NOTIFICAR_CONFIRMACION_MAIL_PENDIENTE",
            detalles={
                "solicitud_uuid": solicitud_uuid,
                "linea_uuid": linea_uuid,
                "lineas_aprobadas": [ln.uuid for ln in lineas_kit],
                "solicitante_uuid": respuesta.usuario_uuid,
                "nota": "Flag activo; envío SMTP aún no implementado.",
            },
        )

    return respuesta


async def rechazar_linea(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """Rechaza la línea y deja el artículo en No disponible (fuera de catálogo).

    Si el artículo forma un kit, rechaza también las demás líneas pendientes
    del mismo kit en esta solicitud (p. ej. iMac + cargador). En kits, la
    acción solo se acepta desde el equipo padre.
    """
    repo = SolicitudRepository(conn)
    reserva_repo = ReservaRepository(conn)
    art_repo = ArticuloRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)
    if linea["estado_nombre"] != "pendiente":
        raise EstadoSolicitudInvalidoError("Solo se pueden rechazar líneas en estado pendiente.")

    await _asegurar_evaluacion_desde_padre(art_repo, linea["articulo_uuid"])

    lineas_kit = await _lineas_kit_pendientes(
        repo, art_repo, solicitud_uuid, linea["articulo_uuid"]
    )

    estado_uuid = await _uuid_estado_linea(repo, "rechazada")
    ahora = datetime.now(UTC)

    async with conn.transaction():
        for ln in lineas_kit:
            ok_linea = await repo.marcar_evaluacion(ln.uuid, estado_uuid, usuario.uuid, ahora)
            if not ok_linea:
                raise EstadoSolicitudInvalidoError()
            ok_art = await reserva_repo.rechazar_a_no_disponible(ln.articulo_uuid)
            if not ok_art:
                raise EstadoSolicitudInvalidoError(
                    "No se pudo pasar el artículo a No disponible. "
                    "Verifica que exista el estado 'No disponible' y que el artículo estuviera Reservado."
                )
            # Mismo criterio que al aprobar: el rechazo también hay que
            # contarlo, y en la misma transacción que lo decide.
            await NotificacionRepository(conn).crear(ln.uuid, TIPO_RECHAZO)

    return await obtener_solicitud(conn, solicitud_uuid, usuario)


async def entregar_linea(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    payload: EntregarLineaRequest,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    repo = SolicitudRepository(conn)
    reserva_repo = ReservaRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)
    if linea["estado_nombre"] != "aprobada":
        raise EstadoSolicitudInvalidoError("Solo se pueden entregar líneas aprobadas.")

    estado_uuid = await _uuid_estado_linea(repo, "entregada")
    ahora = datetime.now(UTC)
    fecha_entrega_dia = ahora.astimezone(UTC).date()

    # La modalidad decide qué plazos lleva la línea. Se lee de la línea y no del
    # payload: el tipo se fijó al solicitar y bodega no lo cambia al entregar.
    es_permanente = linea.get("tipo_asignacion") == TIPO_PERMANENTE
    if es_permanente:
        if payload.fecha_devolucion_prevista is not None:
            raise AppError(
                "Una asignación permanente no lleva fecha de devolución prevista."
            )
        prevista = None
        dias_prestamo = 0
    else:
        if payload.fecha_devolucion_prevista is None:
            raise AppError(
                "Indica la fecha de devolución prevista para entregar este préstamo."
            )
        prevista = payload.fecha_devolucion_prevista
        # dias_prestamo = días desde la entrega hasta la prevista base.
        # dias_prorroga se ingresa después y se suma en la vista.
        dias_prestamo = max(0, (prevista - fecha_entrega_dia).days)

    persona_uuid = linea.get("persona_uuid")

    async with conn.transaction():
        ok_linea = await repo.marcar_entrega(
            linea_uuid, estado_uuid, ahora, prevista, dias_prestamo
        )
        if not ok_linea:
            raise EstadoSolicitudInvalidoError()
        ok_art = await reserva_repo.pasar_a_en_uso(linea["articulo_uuid"])
        if not ok_art:
            raise EstadoSolicitudInvalidoError(
                "No se pudo marcar el artículo En uso (¿ya no estaba Reservado?)."
            )
        # Aquí nace la asignación, en la MISMA transacción que la entrega: o el
        # equipo sale de bodega y queda registrado a nombre del integrante, o no
        # pasa ninguna de las dos cosas. Si la línea no lleva integrante (el
        # líder pidió para sí, o fue admin/bodeguero), no hay a quién asignar.
        asignacion_nueva_uuid: str | None = None
        if persona_uuid:
            persona_repo = PersonaRepository(conn)
            asignacion_nueva_uuid = await AsignacionRepository(conn).crear(
                linea_uuid,
                str(persona_uuid),
                "Creada al confirmar la entrega de bodega.",
            )
            if asignacion_nueva_uuid is None:
                # El INSERT es condicional sobre «la ficha puede recibir». Entre
                # que se pidió el equipo y bodega lo entrega cabe una baja, un
                # archivado o el apagado del líder. Se relee solo para decir
                # cuál de las tres; la entrega entera se revierte.
                raise DestinatarioNoValidoError(
                    await persona_repo.motivo_no_puede_recibir(str(persona_uuid))
                    or "El integrante indicado ya no puede recibir equipos."
                )

        # Si esta línea renueva otra, el intercambio ocurre aquí dentro: se
        # cierra la custodia vieja, el equipo reemplazado va a su destino y se
        # firma el recibo. Si algo de eso falla, la entrega entera se revierte
        # antes que dejar al integrante con dos equipos.
        await _aplicar_renovacion(conn, linea, asignacion_nueva_uuid, usuario)

    return await obtener_solicitud(conn, solicitud_uuid, usuario)


async def prorrogar_linea(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    payload: ProrrogarLineaRequest,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """El líder solicita prórroga. Bodega debe confirmar después.

    Solo guarda fecha_extension_solicitada + motivo y pasa a extension_solicitada.
    No escribe dias_prorroga ni pisa fecha_devolucion_prevista (primera prevista).
    Solo se permite si aún no hubo prórroga aprobada (dias_prorroga = 0).
    En kits: solo desde el padre; cascada a hijos en préstamo sin prórroga previa.
    """
    repo = SolicitudRepository(conn)
    art_repo = ArticuloRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)

    if not es_bodega(usuario.rol) and linea["usuario_uuid"] != usuario.uuid:
        raise RecursoNoEncontradoError(f"No existe la línea {linea_uuid} en la solicitud.")

    if linea["estado_nombre"] != "entregada":
        raise EstadoSolicitudInvalidoError(
            "Solo se puede solicitar prórroga de una línea en préstamo (entregada)."
        )

    # Una permanente no tiene plazo que extender: no hay fecha de devolución
    # prevista de la que partir, y el CHECK de la base prohíbe escribirle días.
    if linea.get("tipo_asignacion") == TIPO_PERMANENTE:
        raise EstadoSolicitudInvalidoError(
            "Una asignación permanente no vence, así que no admite prórroga. "
            "Si el integrante necesita otro equipo, usa la renovación."
        )

    if int(linea.get("dias_prorroga") or 0) > 0:
        raise EstadoSolicitudInvalidoError(
            "Esta línea ya tiene una prórroga aprobada; solo se permite una."
        )

    await _asegurar_accion_kit_desde_padre(
        art_repo,
        linea["articulo_uuid"],
        detalle=(
            "La prórroga del kit se solicita desde el equipo principal. "
            "Usa la línea del padre."
        ),
    )

    candidatas = await _lineas_kit_en_estados(
        repo, art_repo, solicitud_uuid, linea["articulo_uuid"], {"entregada"}
    )
    lineas_ok = [ln for ln in candidatas if int(ln.dias_prorroga or 0) == 0]
    if not lineas_ok:
        raise EstadoSolicitudInvalidoError(
            "No hay líneas del kit en préstamo elegibles para prórroga."
        )

    for ln in lineas_ok:
        fecha_base = _fecha_base_prestamo(ln.model_dump())
        if fecha_base is None:
            raise EstadoSolicitudInvalidoError(
                f"La línea de «{ln.articulo_nombre or ln.articulo_uuid}» no tiene fecha de entrega."
            )
        if (payload.fecha_extension_solicitada - fecha_base).days < 1:
            raise AppError(
                "La fecha de extensión debe ser posterior a la devolución prevista base "
                f"de «{ln.articulo_nombre or 'accesorio'}» ({fecha_base.isoformat()})."
            )

    estado_uuid = await _uuid_estado_linea(repo, "extension_solicitada")
    motivo = (payload.motivo_extension or "").strip() or None

    async with conn.transaction():
        for ln in lineas_ok:
            ok = await repo.solicitar_prorroga(
                ln.uuid,
                estado_uuid,
                payload.fecha_extension_solicitada,
                motivo,
            )
            if not ok:
                raise EstadoSolicitudInvalidoError(
                    "No se pudo solicitar la prórroga (¿ya aprobada o estado inválido?)."
                )

        # La regla es simétrica: si el líder pide algo, bodega se entera; si
        # bodega decide algo, el líder se entera. Va DENTRO de la transacción
        # para que Postgres lo descarte si la petición no llega a cuajar.
        if usuario.agencia_uuid:
            await avisos_vivos.avisar_a_bodega(
                conn, usuario.agencia_uuid, "prorroga_pedida"
            )

    return await obtener_solicitud(conn, solicitud_uuid, usuario)


async def confirmar_prorroga(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """Bodega aprueba la prórroga: calcula y guarda dias_prorroga una sola vez.

    En kits: solo desde el padre; cascada a hijos con prórroga solicitada.
    """
    repo = SolicitudRepository(conn)
    art_repo = ArticuloRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)

    if linea["estado_nombre"] != "extension_solicitada":
        raise EstadoSolicitudInvalidoError(
            "Solo se pueden confirmar líneas con prórroga solicitada."
        )

    await _asegurar_accion_kit_desde_padre(
        art_repo,
        linea["articulo_uuid"],
        detalle=(
            "La prórroga del kit se aprueba desde el equipo principal. "
            "Usa la línea del padre."
        ),
    )

    lineas_kit = await _lineas_kit_en_estados(
        repo,
        art_repo,
        solicitud_uuid,
        linea["articulo_uuid"],
        {"extension_solicitada"},
    )
    estado_uuid = await _uuid_estado_linea(repo, "entregada")

    async with conn.transaction():
        for ln in lineas_kit:
            data = ln.model_dump()
            if int(data.get("dias_prorroga") or 0) > 0:
                raise EstadoSolicitudInvalidoError(
                    "Una línea del kit ya tiene prórroga aprobada; solo se permite una."
                )
            fecha_ext = data.get("fecha_extension_solicitada")
            if fecha_ext is None:
                raise EstadoSolicitudInvalidoError(
                    "Una línea del kit no tiene fecha de extensión solicitada."
                )
            if isinstance(fecha_ext, datetime):
                fecha_ext = fecha_ext.date()

            fecha_base = _fecha_base_prestamo(data)
            if fecha_base is None:
                raise EstadoSolicitudInvalidoError(
                    "Una línea del kit no tiene fecha de entrega."
                )

            dias_prorroga = (fecha_ext - fecha_base).days
            if dias_prorroga < 1:
                raise AppError(
                    "La fecha de extensión no es válida respecto a la prevista base "
                    f"({fecha_base.isoformat()})."
                )

            ok = await repo.confirmar_prorroga(ln.uuid, estado_uuid, dias_prorroga)
            if not ok:
                raise EstadoSolicitudInvalidoError()
            # La prórroga tiene la misma forma que la solicitud —el líder pide,
            # bodega decide— y era la única de las dos que no avisaba. Aquí el
            # líder está esperando ACTIVAMENTE una respuesta que él pidió.
            await NotificacionRepository(conn).crear(
                ln.uuid, TIPO_PRORROGA_APROBADA
            )

    return await obtener_solicitud(conn, solicitud_uuid, usuario)


async def rechazar_prorroga(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """Bodega rechaza la petición: limpia extensión y vuelve a entregada.

    En kits: solo desde el padre; cascada a hijos con prórroga solicitada.
    """
    repo = SolicitudRepository(conn)
    art_repo = ArticuloRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)

    if linea["estado_nombre"] != "extension_solicitada":
        raise EstadoSolicitudInvalidoError(
            "Solo se pueden rechazar líneas con prórroga solicitada."
        )

    await _asegurar_accion_kit_desde_padre(
        art_repo,
        linea["articulo_uuid"],
        detalle=(
            "La prórroga del kit se rechaza desde el equipo principal. "
            "Usa la línea del padre."
        ),
    )

    lineas_kit = await _lineas_kit_en_estados(
        repo,
        art_repo,
        solicitud_uuid,
        linea["articulo_uuid"],
        {"extension_solicitada"},
    )
    estado_uuid = await _uuid_estado_linea(repo, "entregada")

    async with conn.transaction():
        for ln in lineas_kit:
            ok = await repo.rechazar_prorroga(ln.uuid, estado_uuid)
            if not ok:
                raise EstadoSolicitudInvalidoError()
            # Este aviso es el más necesario de los dos: al rechazar se limpian
            # `fecha_extension_solicitada` y `motivo_extension`, así que la
            # ficha queda idéntica a una que nunca pidió prórroga. Sin el
            # aviso, el líder no tiene NADA que mirar para saber que sigue con
            # la fecha original, y puede devolver tarde creyéndose ampliado.
            await NotificacionRepository(conn).crear(
                ln.uuid, TIPO_PRORROGA_RECHAZADA
            )

    return await obtener_solicitud(conn, solicitud_uuid, usuario)


def _fecha_base_prestamo(linea: dict) -> date | None:
    """Primera prevista = entrega + dias_prestamo (igual a fecha_devolucion_prevista guardada)."""
    fecha_entrega = linea.get("fecha_entrega")
    if fecha_entrega is None:
        return None
    if isinstance(fecha_entrega, datetime):
        fecha_entrega_dia = (
            fecha_entrega.astimezone(UTC).date()
            if fecha_entrega.tzinfo
            else fecha_entrega.date()
        )
    else:
        fecha_entrega_dia = fecha_entrega
    dias_prestamo = int(linea.get("dias_prestamo") or 0)
    return fecha_entrega_dia + timedelta(days=dias_prestamo)


async def solicitar_devolucion(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    payload: DevolverLineaRequest,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """El líder avisa que devolverá el artículo. No cierra el préstamo.

    La línea pasa a devolucion_solicitada; el artículo sigue En uso.
    Las fotos (opcionales) se guardan en public/images/devoluciones del frontend (no en BD).
    En kits: solo desde el padre; cascada a hijos en préstamo (misma evidencia en disco).
    """
    repo = SolicitudRepository(conn)
    art_repo = ArticuloRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)

    # Líder dueño o bodega/admin
    if not es_bodega(usuario.rol) and linea["usuario_uuid"] != usuario.uuid:
        raise RecursoNoEncontradoError(f"No existe la línea {linea_uuid} en la solicitud.")

    if linea["estado_nombre"] != "entregada":
        raise EstadoSolicitudInvalidoError(
            "Solo se puede solicitar la devolución de líneas en préstamo (entregada)."
        )

    await _asegurar_accion_kit_desde_padre(
        art_repo,
        linea["articulo_uuid"],
        detalle=(
            "La devolución del kit se solicita desde el equipo principal. "
            "Usa la línea del padre."
        ),
    )

    lineas_kit = await _lineas_kit_en_estados(
        repo, art_repo, solicitud_uuid, linea["articulo_uuid"], {"entregada"}
    )
    # Disco del front (public/images); misma evidencia en cada línea del kit.
    guardar_imagenes_devolucion(linea_uuid, payload.imagenes)
    src = carpeta_devolucion(linea_uuid)
    for ln in lineas_kit:
        if ln.uuid == linea_uuid:
            continue
        dest = carpeta_devolucion(ln.uuid)
        for old in dest.glob("*"):
            if old.is_file():
                old.unlink(missing_ok=True)
        for f in src.iterdir():
            if f.is_file():
                shutil.copy2(f, dest / f.name)

    motivo = payload.motivo.strip()
    comentarios = payload.comentarios
    estado_uuid = await _uuid_estado_linea(repo, "devolucion_solicitada")
    asig_repo = AsignacionRepository(conn)

    # Un equipo con un traspaso esperando a bodega NO se puede devolver todavía.
    #
    # Mientras esa petición vive, el equipo está en manos del líder —la custodia
    # del origen ya se cerró y la del destino aún no nace—, así que aparece en
    # «Mi equipo» como si fuera suyo a secas y el botón de devolver se ofrece.
    # Si lo pulsa, el traspaso queda IRRESOLUBLE: bodega recibe un 409 al
    # aprobarlo («ya no está en el equipo») y otro 409 al rechazarlo, porque el
    # rechazo intenta poner la línea en devolución y ya lo está.
    #
    # Y si bodega llega a confirmar la devolución, el artículo vuelve a
    # Disponibles con el traspaso todavía vivo: el mismo equipo físico contado
    # dos veces, en la estantería y bajo una petición pendiente. De ahí no se
    # vuelve.
    #
    # La guarda estaba escrita desde el principio —`hay_pendiente_de_linea`— y
    # no la llamaba nadie. El roadmap la tenía como «usarla o borrarla» (A6·2).
    reasig_repo = ReasignacionRepository(conn)
    for ln in lineas_kit:
        if await reasig_repo.hay_pendiente_de_linea(ln.uuid):
            raise EstadoSolicitudInvalidoError(
                f"{ln.articulo_codigo or 'Este equipo'} tiene un traspaso "
                "esperando la decisión de bodega. No se puede devolver hasta "
                "que lo aprueben o lo rechacen."
            )

    async with conn.transaction():
        for ln in lineas_kit:
            ok = await repo.solicitar_devolucion(
                ln.uuid, estado_uuid, motivo, comentarios
            )
            if not ok:
                raise EstadoSolicitudInvalidoError()
            # El líder solo puede devolver a bodega lo que ya tiene en la mano,
            # así que pedir la devolución cierra la asignación del integrante.
            # Es un solo movimiento registrado —integrante → líder → bodega— y
            # no un paso extra que alguien tenga que acordarse de hacer.
            abierta = await asig_repo.obtener_activa_de_linea(ln.uuid)
            if abierta is not None:
                await asig_repo.marcar_retorno_lider(
                    abierta.uuid, "Retornada al pedir la devolución a bodega."
                )

        # Bodega tiene que recibir el equipo en mano: es una tarea suya, y hasta
        # ahora se enteraba por el sondeo mientras que abrir la pantalla se lo
        # enseñaba al instante.
        if usuario.agencia_uuid:
            await avisos_vivos.avisar_a_bodega(
                conn, usuario.agencia_uuid, "devolucion_pedida"
            )

    return await obtener_solicitud(conn, solicitud_uuid, usuario)


async def confirmar_devolucion(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """Bodega confirma la recepción física: cierra el préstamo y libera el artículo."""
    repo = SolicitudRepository(conn)
    reserva_repo = ReservaRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)

    if linea["estado_nombre"] != "devolucion_solicitada":
        raise EstadoSolicitudInvalidoError(
            "Solo se pueden confirmar líneas con devolución solicitada."
        )

    # Red de seguridad. En el camino normal la asignación ya se cerró al pedir
    # la devolución; esto cubre datos que llegaran por otra vía. Sin ello el
    # artículo pasaba a Disponibles con la asignación abierta, y el sistema
    # decía a la vez «está en bodega» y «lo tiene Ana».
    asig_repo = AsignacionRepository(conn)
    abierta = await asig_repo.obtener_activa_de_linea(linea_uuid)
    if abierta is not None:
        raise EstadoSolicitudInvalidoError(
            f"«{abierta.persona_nombre}» todavía tiene este equipo. "
            "Registra el retorno al líder antes de cerrar la devolución."
        )

    estado_uuid = await _uuid_estado_linea(repo, "devuelta")
    ahora = datetime.now(UTC)

    async with conn.transaction():
        ok_linea = await repo.marcar_devolucion(linea_uuid, estado_uuid, ahora)
        if not ok_linea:
            raise EstadoSolicitudInvalidoError()
        ok_art = await reserva_repo.devolver_a_disponibles(linea["articulo_uuid"])
        if not ok_art:
            raise EstadoSolicitudInvalidoError(
                "No se pudo devolver el artículo a Disponibles."
            )
        # El acuse de recibo. El líder pidió esta devolución hace días y estaba
        # esperando saber que quedó cerrada. Su hermana, el rechazo, ya avisaba:
        # que solo llegara la mala noticia le dejaba sin distinguir «todo bien»
        # de «todavía no lo han mirado».
        await NotificacionRepository(conn).crear(
            linea_uuid, TIPO_DEVOLUCION_CONFIRMADA
        )

    return await obtener_solicitud(conn, solicitud_uuid, usuario)


async def rechazar_devolucion(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    linea_uuid: str,
    usuario: UsuarioEnSesion,
) -> SolicitudResponse:
    """Bodega rechaza la solicitud de devolución (el artículo no llegó).

    La línea vuelve a entregada, el artículo sigue En uso y el atraso continúa.
    """
    repo = SolicitudRepository(conn)
    linea = await _cargar_linea_pendiente(repo, linea_uuid, solicitud_uuid, usuario)

    if linea["estado_nombre"] != "devolucion_solicitada":
        raise EstadoSolicitudInvalidoError(
            "Solo se pueden rechazar líneas con devolución solicitada."
        )

    estado_uuid = await _uuid_estado_linea(repo, "entregada")

    async with conn.transaction():
        ok = await repo.rechazar_solicitud_devolucion(linea_uuid, estado_uuid)
        if not ok:
            raise EstadoSolicitudInvalidoError()
        # El equipo nunca llegó: sigue con quien lo tenía. `solicitar_devolucion`
        # cerró su custodia al pedirla, así que hay que reabrirla o el sistema
        # diría que el equipo no está en manos de nadie. El repositorio se
        # encarga de no reabrir lo que se cerró por una renovación.
        await AsignacionRepository(conn).reabrir_ultimo_retorno(linea_uuid)
        # El líder dio el equipo por devuelto y el sistema acaba de ponérselo
        # otra vez a su nombre, con el plazo corriendo. No es información que
        # falte: es una creencia falsa que le perjudica, y solo él puede
        # resolverla.
        await NotificacionRepository(conn).crear(
            linea_uuid, TIPO_DEVOLUCION_RECHAZADA
        )

    return await obtener_solicitud(conn, solicitud_uuid, usuario)
