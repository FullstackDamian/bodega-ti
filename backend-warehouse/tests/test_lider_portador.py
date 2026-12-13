"""El líder como PORTADOR: lo que pasa cuando el equipo se queda en su mano.

El modelo tiene dos escalones —bodega → líder → integrante— y el líder no es
una `persona`, así que cuando él tiene algo NO hay fila en `asignacion`. Su
tenencia se deriva: «bodega se lo entregó y ningún integrante lo tiene».

Ese estado no es raro ni excepcional. Se llega a él por cuatro caminos, y uno
es fácil de pasar por alto: **mientras un traspaso espera decisión de
bodega**, la custodia del origen ya se cerró y la del destino aún no nace, así
que el equipo está en manos del líder. Ahí es donde se abría el callejón.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.core.config import settings
from app.core.exceptions import AppError
from app.repositories.asignacion_repository import (
    AsignacionRepository,
    ReasignacionRepository,
)
from app.schemas.solicitud import (
    DevolverLineaRequest,
    LineaSolicitudCreate,
    SolicitudCreate,
)
from app.services import solicitud_service
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA


async def _con_traspaso_pendiente(conexion, agencia):
    """Monta el estado exacto que crea una renovación con destino «reasignar».

    La custodia del origen cerrada, la línea todavía «entregada», y una
    petición de traspaso esperando a bodega. Es cuando el equipo está en manos
    del líder sin que nadie lo haya dicho.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    origen = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Camila")
    destino = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Pedro")
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, origen, "entregada"
    )
    asig_repo = AsignacionRepository(conexion)
    custodia = await asig_repo.crear(linea.linea_uuid, origen, "prueba")
    await asig_repo.marcar_retorno_lider(custodia, "cerrada al renovar")
    await ReasignacionRepository(conexion).crear(
        solicitud_detalle_uuid=linea.linea_uuid,
        persona_origen_uuid=origen,
        persona_destino_uuid=destino,
        asignacion_origen_uuid=custodia,
    )
    return equipo, linea


async def test_el_equipo_con_traspaso_pendiente_esta_en_manos_del_lider(
    conexion: asyncpg.Connection, agencia: str
):
    """La derivación es correcta: sin custodia viva, lo tiene el líder.

    Se afirma para que nadie lo «arregle»: es un estado legítimo y transitorio,
    no un fallo. El fallo era lo que se podía hacer desde ahí.
    """
    equipo, linea = await _con_traspaso_pendiente(conexion, agencia)
    assert await AsignacionRepository(conexion).contar_activas_por_linea(
        linea.linea_uuid
    ) == 0
    assert await ReasignacionRepository(conexion).hay_pendiente_de_linea(
        linea.linea_uuid
    )


async def test_no_se_devuelve_un_equipo_con_traspaso_esperando_a_bodega(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """El callejón sin salida, cerrado.

    Sin esta guarda: el líder pide la devolución, y a partir de ahí bodega no
    puede APROBAR el traspaso —409, «ya no está en el equipo»— ni RECHAZARLO
    —otro 409, porque el rechazo intenta poner la línea en devolución y ya lo
    está—. Cerrado por los dos lados.

    Y si bodega confirmaba la devolución, el artículo volvía a Disponibles con
    el traspaso vivo: el mismo equipo contado dos veces, en la estantería y bajo
    una petición pendiente. De ahí no se vuelve.
    """
    equipo, linea = await _con_traspaso_pendiente(conexion, agencia)

    with pytest.raises(AppError) as caso:
        await solicitud_service.solicitar_devolucion(
            conexion,
            linea.solicitud_uuid,
            linea.linea_uuid,
            DevolverLineaRequest(motivo="ya no lo necesito"),
            sesion_admin,
        )
    assert "traspaso" in str(caso.value.detail).lower()

    # Y lo que importa: la línea NO se movió, así que bodega todavía puede
    # resolver el traspaso por cualquiera de las dos vías.
    actual = await conexion.fetchval(
        f"""SELECT es.nombre FROM {ESQUEMA}.solicitud_detalle sd
            JOIN {ESQUEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            WHERE sd.uuid = $1""",
        linea.linea_uuid,
    )
    assert actual == "entregada"


async def test_sin_traspaso_pendiente_la_devolucion_sigue_funcionando(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """La otra mitad: la guarda no puede volverse celosa.

    Un equipo que el líder tiene sin ningún traspaso de por medio —lo pidió
    para sí— se devuelve como siempre.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "entregada"
    )

    await solicitud_service.solicitar_devolucion(
        conexion,
        linea.solicitud_uuid,
        linea.linea_uuid,
        DevolverLineaRequest(motivo="ya no lo necesito"),
        sesion_admin,
    )

    actual = await conexion.fetchval(
        f"""SELECT es.nombre FROM {ESQUEMA}.solicitud_detalle sd
            JOIN {ESQUEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            WHERE sd.uuid = $1""",
        linea.linea_uuid,
    )
    assert actual == "devolucion_solicitada"


async def test_la_lista_del_lider_dice_a_quien_espera_pasar_el_equipo(
    conexion: asyncpg.Connection, agencia: str
):
    """Sin esto, un equipo de paso salía igual que uno propio.

    Y el líder no tenía NINGUNA pantalla donde ver ese traspaso: la lista de
    reasignaciones solo la consume la pantalla de bodega. Podía pedir la
    devolución sin saber que dejaba el traspaso sin salida.
    """
    from app.repositories.asignacion_repository import ArticulosDelLiderRepository

    equipo, linea = await _con_traspaso_pendiente(conexion, agencia)
    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)

    de_esta_linea = [a for a in suyos if a.solicitud_detalle_uuid == linea.linea_uuid]
    assert len(de_esta_linea) == 1, "el equipo debería salir en manos del líder"
    assert de_esta_linea[0].traspaso_pendiente_a == "Pedro"


async def test_un_equipo_propio_del_lider_no_dice_nada_de_traspasos(
    conexion: asyncpg.Connection, agencia: str
):
    """La otra mitad: el campo solo aparece cuando hay algo que contar."""
    from app.repositories.asignacion_repository import ArticulosDelLiderRepository

    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "entregada"
    )
    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)
    de_esta_linea = [a for a in suyos if a.solicitud_detalle_uuid == linea.linea_uuid]
    assert len(de_esta_linea) == 1
    assert de_esta_linea[0].traspaso_pendiente_a is None


async def test_el_lider_puede_renovar_lo_que_tiene_en_la_mano(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """El caso que no existía: renovar sin custodia de por medio.

    Antes, la renovación apuntaba a la custodia del integrante. Si el equipo lo
    tenía el líder no había ninguna, así que la pantalla no pintaba el botón y
    el equipo se quedaba sin salida. Ahora se apunta a la LÍNEA, que existe en
    los dos casos, y la custodia se deriva de ella si la hay.
    """
    from app.schemas.solicitud import EntregarLineaRequest

    equipo = await F.montar_equipo(conexion, agencia)
    vieja = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "entregada"
    )
    nueva = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "aprobada"
    )
    # La línea nueva reemplaza a la vieja, que está en manos del líder.
    await conexion.execute(
        f"""UPDATE {ESQUEMA}.solicitud_detalle
            SET reemplaza_linea_uuid = $2, destino_equipo_reemplazado = 'devolver'
            WHERE uuid = $1""",
        nueva.linea_uuid,
        vieja.linea_uuid,
    )
    await F.poner_articulo_en(conexion, nueva.articulo_uuid, "reservado")

    from datetime import date, timedelta

    await solicitud_service.entregar_linea(
        conexion,
        nueva.solicitud_uuid,
        nueva.linea_uuid,
        # La línea es `por_tiempo`, así que el service exige la fecha.
        EntregarLineaRequest(fecha_devolucion_prevista=date.today() + timedelta(days=30)),
        sesion_admin,
    )

    # Lo que importa: el equipo VIEJO se resolvió. Antes se quedaba colgado
    # para siempre, porque sin custodia la renovación se salía sin hacer nada.
    estado_viejo = await conexion.fetchval(
        f"""SELECT es.nombre FROM {ESQUEMA}.solicitud_detalle sd
            JOIN {ESQUEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
            WHERE sd.uuid = $1""",
        vieja.linea_uuid,
    )
    assert estado_viejo == "devolucion_solicitada", (
        "el equipo del líder se quedó colgado tras renovarlo"
    )


async def test_el_ciclo_completo_de_un_equipo_del_lider(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """Pedir para sí, que bodega entregue, devolver y cerrar. Sin integrante.

    Es el recorrido que antes se atascaba: el líder podía pedir y recibir, pero
    la pantalla no le daba salida. Aquí se comprueba que el flujo del backend
    está entero, para que la pantalla pueda apoyarse en él.
    """
    from datetime import date, timedelta

    from app.schemas.solicitud import DevolverLineaRequest, EntregarLineaRequest

    equipo = await F.montar_equipo(conexion, agencia)
    # Sin `persona_uuid`: el líder lo pide para él.
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "pendiente"
    )
    await F.poner_articulo_en(conexion, linea.articulo_uuid, "reservado")

    async def estado() -> str:
        return await conexion.fetchval(
            f"""SELECT es.nombre FROM {ESQUEMA}.solicitud_detalle sd
                JOIN {ESQUEMA}.estado_solicitud es ON es.uuid = sd.estado_uuid
                WHERE sd.uuid = $1""",
            linea.linea_uuid,
        )

    await solicitud_service.aprobar_linea(
        conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin
    )
    assert await estado() == "aprobada"

    await solicitud_service.entregar_linea(
        conexion,
        linea.solicitud_uuid,
        linea.linea_uuid,
        EntregarLineaRequest(fecha_devolucion_prevista=date.today() + timedelta(days=30)),
        sesion_admin,
    )
    assert await estado() == "entregada"

    # Ninguna custodia: nadie por debajo lo tiene, así que es del líder. Ese es
    # el estado que la pantalla tiene que saber pintar.
    from app.repositories.asignacion_repository import ArticulosDelLiderRepository

    assert await AsignacionRepository(conexion).contar_activas_por_linea(
        linea.linea_uuid
    ) == 0
    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)
    assert any(a.solicitud_detalle_uuid == linea.linea_uuid for a in suyos)

    await solicitud_service.solicitar_devolucion(
        conexion,
        linea.solicitud_uuid,
        linea.linea_uuid,
        DevolverLineaRequest(motivo="ya no lo necesito"),
        sesion_admin,
    )
    assert await estado() == "devolucion_solicitada"

    # Y sigue saliendo como suyo: el equipo está fuera de bodega hasta que lo
    # reciban en mano. La pantalla lo marca con un aviso en vez de esconderlo.
    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)
    en_devolucion = [a for a in suyos if a.solicitud_detalle_uuid == linea.linea_uuid]
    assert len(en_devolucion) == 1
    assert en_devolucion[0].estado_linea == "devolucion_solicitada"

    await solicitud_service.confirmar_devolucion(
        conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin
    )
    assert await estado() == "devuelta"

    # Cerrado del todo: ya no es suyo y el artículo vuelve a la estantería.
    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)
    assert not any(a.solicitud_detalle_uuid == linea.linea_uuid for a in suyos)
    estado_art = await conexion.fetchval(
        f"""SELECT e.codigo FROM {ESQUEMA}.articulo a
            JOIN {ESQUEMA}.estado e ON e.uuid_estado = a.uuid_estado
            WHERE a.uuid = $1""",
        linea.articulo_uuid,
    )
    assert estado_art == "disponibles"


async def test_al_pedir_la_devolucion_la_ficha_dice_de_quien_viene(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """La pantalla decía «es del líder» y afirmaba algo que no sabe.

    Al pedir la devolución se cierra la custodia del integrante en el acto, así
    que el equipo salta a la fila del líder. Pero puede seguir físicamente en el
    escritorio de quien lo usaba: el sistema no sabe cuándo cambió de manos, solo
    cuándo se pidió la devolución.

    «De dónde viene» sí es cierto siempre, y es lo que el líder necesita para
    saber a quién ir a buscarlo.
    """
    from app.repositories.asignacion_repository import ArticulosDelLiderRepository
    from app.schemas.solicitud import DevolverLineaRequest

    equipo = await F.montar_equipo(conexion, agencia)
    camila = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Camila")
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, camila, "entregada"
    )
    await AsignacionRepository(conexion).crear(linea.linea_uuid, camila, "entregada")

    # Antes de pedir la devolución el equipo es de Camila, no del líder.
    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)
    assert not any(a.solicitud_detalle_uuid == linea.linea_uuid for a in suyos)

    await solicitud_service.solicitar_devolucion(
        conexion,
        linea.solicitud_uuid,
        linea.linea_uuid,
        DevolverLineaRequest(motivo="cambio de equipo"),
        sesion_admin,
    )

    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)
    ficha = [a for a in suyos if a.solicitud_detalle_uuid == linea.linea_uuid]
    assert len(ficha) == 1, "tras pedir la devolución pasa a la fila del líder"
    assert ficha[0].estado_linea == "devolucion_solicitada"
    assert ficha[0].venia_de == "Camila", "la ficha no dice a quién ir a buscarlo"


async def test_lo_que_el_lider_pidio_para_si_no_viene_de_nadie(
    conexion: asyncpg.Connection, agencia: str
):
    """La otra mitad: sin integrante previo, no hay nada que contar."""
    from app.repositories.asignacion_repository import ArticulosDelLiderRepository

    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "entregada"
    )
    suyos = await ArticulosDelLiderRepository(conexion).listar(equipo.lider_uuid)
    ficha = [a for a in suyos if a.solicitud_detalle_uuid == linea.linea_uuid]
    assert len(ficha) == 1
    assert ficha[0].venia_de is None


# --------------------------------------------------------------------------
# Renovar lo que tiene el líder: la referencia que se perdía por el camino
# --------------------------------------------------------------------------
#
# La renovación por LÍNEA nació para dar salida al equipo que tiene
# el líder, que al no ser `persona` no genera custodia y por tanto no tenía a
# qué apuntar. El campo se añadió a la tabla, al esquema, al contrato con el
# repositorio y al INSERT... pero NO al punto donde el servicio expande el kit
# y construye la línea a persistir. Ahí se quedaba.
#
# Y se quedaba en silencio, que es lo peor: `LineaAPersistir` es un NamedTuple
# «para que un campo mal escrito falle al construirlo», pero el campo llevaba
# valor por defecto `None`, y omitir no es escribir mal. El INSERT metía NULL,
# el CHECK `ck_solicitud_detalle_destino_reemplazo` veía un destino sin
# referencia, y el líder recibía un 500 opaco.
#
# Estas pruebas van por la puerta de delante —`crear_solicitud`— justo porque
# el fallo vivía entre capas: cada una por separado estaba bien.


async def _escenario_renovacion(conexion):
    """Un líder con un equipo suyo en mano, y otro artículo de su misma agencia.

    Devuelve (agencia, equipo, linea_vieja, articulo_nuevo). Salta la prueba
    si los datos no dan para dos artículos en una agencia.
    """
    trio = await F.agencia_con_dos_articulos(conexion)
    if trio is None:
        pytest.skip("hace falta una agencia con dos artículos para renovar")
    agencia, viejo, nuevo = trio
    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "entregada", articulo_uuid=viejo
    )
    # El artículo nuevo tiene que poder pedirse. Cuál es su estado real en la
    # base no lo decide esta prueba, y la transacción se revierte al terminar.
    await F.poner_articulo_en(conexion, nuevo, "disponibles")
    return agencia, equipo, linea, nuevo


def _renovacion(articulo_nuevo, linea_vieja, destino="devolver", reasignar_a=None):
    return SolicitudCreate(
        fecha_necesaria=None,
        motivo="Renovación de prueba",
        articulos=[
            LineaSolicitudCreate(
                articulo_uuid=articulo_nuevo,
                tipo_asignacion="permanente",
                reemplaza_linea_uuid=linea_vieja,
                destino_equipo_reemplazado=destino,
                reasignar_a_persona_uuid=reasignar_a,
            )
        ],
    )


@pytest.mark.asyncio
async def test_la_renovacion_del_lider_llega_a_la_base_con_su_referencia(conexion):
    """La prueba de regresión: el campo tiene que sobrevivir al viaje entero.

    Sin el arreglo esto no falla por aserción sino por `CheckViolationError`,
    que es exactamente lo que veía el líder.
    """
    _, equipo, vieja, nuevo = await _escenario_renovacion(conexion)
    sesion = await F.sesion_de(conexion, equipo.usuario_uuid)

    creada = await solicitud_service.crear_solicitud(
        conexion, _renovacion(nuevo, vieja.linea_uuid), sesion
    )

    guardado = await conexion.fetchval(
        f"""
        SELECT sd.reemplaza_linea_uuid
        FROM {ESQUEMA}.solicitud_detalle sd
        JOIN {ESQUEMA}.solicitud s ON s.uuid = sd.solicitud_uuid
        WHERE s.referencia = $1 AND sd.articulo_uuid = $2
        """,
        creada.referencia,
        nuevo,
    )
    assert guardado is not None, (
        "la línea nueva no dice a qué reemplaza: el campo se perdió entre el "
        "servicio y la base"
    )
    assert str(guardado) == vieja.linea_uuid


@pytest.mark.asyncio
async def test_no_se_renueva_una_linea_de_otro_lider(conexion):
    """La validación por línea existe. Antes se saltaba entera."""
    agencia, _duenio, ajena, nuevo = await _escenario_renovacion(conexion)
    intruso = await F.montar_equipo(conexion, agencia)
    sesion = await F.sesion_de(conexion, intruso.usuario_uuid)

    with pytest.raises(AppError):
        await solicitud_service.crear_solicitud(
            conexion, _renovacion(nuevo, ajena.linea_uuid), sesion
        )


@pytest.mark.asyncio
async def test_no_se_renueva_dos_veces_el_mismo_equipo(conexion):
    """Dos pulsaciones seguidas pedirían dos equipos para sustituir uno.

    El caso por custodia lo para un índice, pero ése cuelga de `asignacion` y
    aquí no hay: el equipo lo tiene el líder.
    """
    _, equipo, vieja, nuevo = await _escenario_renovacion(conexion)
    sesion = await F.sesion_de(conexion, equipo.usuario_uuid)

    await solicitud_service.crear_solicitud(
        conexion, _renovacion(nuevo, vieja.linea_uuid), sesion
    )

    with pytest.raises(AppError):
        await solicitud_service.crear_solicitud(
            conexion, _renovacion(nuevo, vieja.linea_uuid), sesion
        )


@pytest.mark.asyncio
async def test_no_se_renueva_un_equipo_por_si_mismo(conexion):
    """Reemplazar algo por lo mismo no es renovar."""
    _, equipo, vieja, _nuevo = await _escenario_renovacion(conexion)
    sesion = await F.sesion_de(conexion, equipo.usuario_uuid)

    with pytest.raises(AppError):
        await solicitud_service.crear_solicitud(
            conexion, _renovacion(vieja.articulo_uuid, vieja.linea_uuid), sesion
        )


# --------------------------------------------------------------------------
# Lo que se probó y se revirtió
# --------------------------------------------------------------------------
#
# Aquí vivían dos pruebas: que el equipo NUEVO fuera a quien dijera la solicitud
# aunque lo renovara el líder, y que el destino «reasignar» no se descartara en
# silencio cuando el equipo lo tenía él.
#
# Las dos pasaban, y las dos se quitaron con su código:
# **el líder no actúa en «Mi equipo»**. Sin ese botón no hay
# forma de llegar a ninguno de los dos casos desde la interfaz, y una prueba que
# fija un comportamiento que ya no existe estorba más de lo que protege.
#
# Si algún día se reabre esa puerta, están en el historial de git de este
# fichero — junto con la explicación de por qué el destino «reasignar» sin
# custodia de origen no es un traspaso sino una entrega.


# --------------------------------------------------------------------------
# No renovar lo que está a medio resolver
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_se_renueva_un_equipo_con_prorroga_pendiente(conexion):
    """Con una prórroga esperando a bodega, renovar no se acepta.

    Le pasa a un INTEGRANTE, no al líder: el líder pide la prórroga del equipo
    de Ana y esa línea queda en `extension_solicitada`. Si además se aceptara
    renovarla, al entregar el reemplazo habría que decidir qué hacer con una
    prórroga a medio resolver — y por el camino «reasignar» la línea ni siquiera
    cambia de estado, así que a bodega le quedaría en la cola la prórroga de un
    equipo que ya cambió de manos.

    Se cierra al pedirlo, que es más barato que inventar qué pasa después.
    """
    agencia, equipo, vieja, nuevo = await _escenario_renovacion(conexion)
    await conexion.execute(
        f"UPDATE {ESQUEMA}.solicitud_detalle SET estado_uuid = $2 WHERE uuid = $1",
        vieja.linea_uuid,
        await F.uuid_estado_solicitud(conexion, "extension_solicitada"),
    )
    lider = await F.sesion_de(conexion, equipo.usuario_uuid)

    with pytest.raises(AppError):
        await solicitud_service.crear_solicitud(
            conexion, _renovacion(nuevo, vieja.linea_uuid), lider
        )


@pytest.mark.asyncio
async def test_las_dos_guardas_de_renovacion_se_ven_entre_si(conexion):
    """Una renovación por línea y otra por custodia son la misma renovación.

    Hay dos formas de decir «reemplaza a este equipo»: apuntando a la LÍNEA o
    apuntando a la CUSTODIA. El índice `ux_renovacion_viva_por_asignacion` solo
    ve custodia contra custodia, y la guarda nueva solo veía línea contra línea.
    Entre las dos quedaba un hueco: pedir una por cada camino sobre el mismo
    equipo y que ninguna viera a la otra — bodega acababa con dos reemplazos
    vivos de una sola máquina.

    Ahora la guarda resuelve las dos referencias, y los dos caminos la llaman.
    """
    agencia, equipo, vieja, nuevo = await _escenario_renovacion(conexion)
    # Un TERCER artículo para la segunda renovación. Reutilizar `nuevo` haría
    # que la prueba pasara por el motivo equivocado: la primera renovación lo
    # deja reservado, y el fallo sería «no está disponible» en vez de la guarda
    # que se quiere comprobar. Lo descubrió una prueba de mutación.
    tercero = await conexion.fetchval(
        f"""
        SELECT uuid FROM {ESQUEMA}.articulo
        WHERE agencia_uuid = $1 AND uuid <> $2 AND uuid <> $3
        LIMIT 1
        """,
        agencia,
        vieja.articulo_uuid,
        nuevo,
    )
    if tercero is None:
        pytest.skip("hacen falta tres artículos en una agencia")
    await F.poner_articulo_en(conexion, str(tercero), "disponibles")
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Ana")
    custodia = await AsignacionRepository(conexion).crear(
        vieja.linea_uuid, persona, "prueba"
    )
    lider = await F.sesion_de(conexion, equipo.usuario_uuid)

    # Primera: por LÍNEA.
    await solicitud_service.crear_solicitud(
        conexion, _renovacion(nuevo, vieja.linea_uuid), lider
    )

    # Segunda: por CUSTODIA, sobre el mismo equipo. Antes se colaba.
    await F.liberar_catalogo(conexion, agencia)
    with pytest.raises(AppError) as fallo:
        await solicitud_service.crear_solicitud(
            conexion,
            SolicitudCreate(
                motivo="Segunda renovación",
                articulos=[
                    LineaSolicitudCreate(
                        articulo_uuid=str(tercero),
                        tipo_asignacion="permanente",
                        reemplaza_asignacion_uuid=custodia,
                        destino_equipo_reemplazado="devolver",
                    )
                ],
            ),
            lider,
        )
    # El MOTIVO importa: sin esto la prueba se conforma con cualquier fallo y
    # deja de proteger lo que dice proteger.
    assert "renovacion en curso" in F.sin_tildes(str(fallo.value)).lower()


@pytest.mark.asyncio
async def test_la_guarda_tambien_ve_la_renovacion_que_vino_por_custodia(conexion):
    """La dirección contraria: primero por custodia, después por línea.

    Va aparte de su gemela porque cada una prueba una mitad distinta, y una
    sola no basta: cuando la primera renovación apunta por LÍNEA, la guarda ya
    la encontraba con su cláusula original. Es cuando la primera vino por
    CUSTODIA cuando hace falta resolver la otra referencia — y sin ese caso,
    quitar la cláusula nueva no rompía ninguna prueba.
    """
    agencia, equipo, vieja, nuevo = await _escenario_renovacion(conexion)
    tercero = await conexion.fetchval(
        f"""
        SELECT uuid FROM {ESQUEMA}.articulo
        WHERE agencia_uuid = $1 AND uuid <> $2 AND uuid <> $3
        LIMIT 1
        """,
        agencia,
        vieja.articulo_uuid,
        nuevo,
    )
    if tercero is None:
        pytest.skip("hacen falta tres artículos en una agencia")
    await F.poner_articulo_en(conexion, str(tercero), "disponibles")
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Ana")
    custodia = await AsignacionRepository(conexion).crear(
        vieja.linea_uuid, persona, "prueba"
    )
    lider = await F.sesion_de(conexion, equipo.usuario_uuid)

    # Primera: por CUSTODIA.
    await solicitud_service.crear_solicitud(
        conexion,
        SolicitudCreate(
            motivo="Primera renovación",
            articulos=[
                LineaSolicitudCreate(
                    articulo_uuid=nuevo,
                    tipo_asignacion="permanente",
                    reemplaza_asignacion_uuid=custodia,
                    destino_equipo_reemplazado="devolver",
                )
            ],
        ),
        lider,
    )

    # Segunda: por LÍNEA, sobre el mismo equipo.
    await F.liberar_catalogo(conexion, agencia)
    with pytest.raises(AppError) as fallo:
        await solicitud_service.crear_solicitud(
            conexion, _renovacion(str(tercero), vieja.linea_uuid), lider
        )
    assert "renovacion en curso" in F.sin_tildes(str(fallo.value)).lower()
