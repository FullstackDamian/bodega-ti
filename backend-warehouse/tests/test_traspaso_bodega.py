"""El traspaso que autoriza bodega: el camino más complejo del sistema.

Un equipo cambia de manos entre integrantes, y eso lo decide bodega. Al aprobar
pasan cuatro cosas en la misma transacción: nace la custodia del que recibe, se
cierra la petición, se avisa al líder, y el kit entero viaja junto.

POR QUÉ ESTAS PRUEBAS EXISTEN. Hasta hoy `aprobar` y `rechazar` **nunca se
ejecutaban** en la suite. La única prueba que los nombraba hacía
`inspect.getsource()` y comprobaba que la cadena «NotificacionRepository»
apareciera en el texto: una búsqueda de texto, no una ejecución.
Observar no es verificar.

Importa aquí más que en otros sitios porque es el único punto del sistema donde
un error silencioso **descuadra el inventario**: el mismo equipo contado en la
estantería y en manos de alguien. El comentario del propio endpoint dice que de
ahí «no se vuelve».

Se ejecutan las funciones del endpoint directamente, no por HTTP: lo que se
quiere fijar es la transacción y sus guardas, no el enrutado.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.api.v1.endpoints import asignacion as EP
from app.core.config import settings
from app.core.exceptions import AppError
from app.repositories.asignacion_repository import (
    AsignacionRepository,
    ReasignacionRepository,
)
from app.schemas.asignacion import EvaluarReasignacionRequest
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA
SIN_COMENTARIO = EvaluarReasignacionRequest(comentario=None)


async def _traspaso_pendiente(conexion: asyncpg.Connection, agencia: str):
    """Monta el estado exacto que deja pedir un traspaso.

    La custodia del origen SE CIERRA al pedirlo y la del destino aún no nace:
    mientras bodega decide, el equipo está en manos del líder. Reproducirlo
    fielmente importa, porque es de ese hueco de donde salen los fallos.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=2)
    origen, destino = equipo.personas
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, origen, "entregada"
    )
    asig_repo = AsignacionRepository(conexion)
    custodia = await asig_repo.crear(linea.linea_uuid, origen, "prueba")
    peticion = await ReasignacionRepository(conexion).crear(
        solicitud_detalle_uuid=linea.linea_uuid,
        persona_origen_uuid=origen,
        persona_destino_uuid=destino,
        asignacion_origen_uuid=custodia,
        motivo="prueba",
    )
    await asig_repo.marcar_retorno_lider(custodia, "traspaso pedido")
    return equipo, origen, destino, linea, peticion


async def _quien_tiene(conexion: asyncpg.Connection, linea_uuid: str) -> str | None:
    return await conexion.fetchval(
        f"""
        SELECT p.nombre FROM {ESQUEMA}.asignacion a
        JOIN {ESQUEMA}.persona p ON p.uuid = a.persona_uuid
        WHERE a.solicitud_detalle_uuid = $1 AND a.fecha_retorno_lider IS NULL
        """,
        linea_uuid,
    )


@pytest.mark.asyncio
async def test_aprobar_un_traspaso_pone_el_equipo_en_las_manos_del_destino(
    conexion, agencia, sesion_admin
):
    """Lo que el traspaso existe para hacer, ejecutado de verdad."""
    equipo, origen, destino, linea, peticion = await _traspaso_pendiente(
        conexion, agencia
    )
    assert await _quien_tiene(conexion, linea.linea_uuid) is None, (
        "el montaje exige que el equipo esté con el líder mientras bodega decide"
    )

    await EP.aprobar_reasignacion(peticion, SIN_COMENTARIO, conexion, sesion_admin)

    nombre_destino = await conexion.fetchval(
        f"SELECT nombre FROM {ESQUEMA}.persona WHERE uuid = $1", destino
    )
    assert await _quien_tiene(conexion, linea.linea_uuid) == nombre_destino


@pytest.mark.asyncio
async def test_aprobar_avisa_al_lider(conexion, agencia, sesion_admin):
    """El líder pidió el cambio; bodega decide; el líder tiene que enterarse.

    Antes esto se comprobaba buscando el texto «NotificacionRepository» en el
    código fuente. Ahora se mira la fila.
    """
    equipo, _, _, linea, peticion = await _traspaso_pendiente(conexion, agencia)

    await EP.aprobar_reasignacion(peticion, SIN_COMENTARIO, conexion, sesion_admin)

    tipos = await conexion.fetch(
        f"SELECT tipo FROM {ESQUEMA}.notificacion WHERE solicitud_detalle_uuid = $1",
        linea.linea_uuid,
    )
    assert [t["tipo"] for t in tipos], "bodega decidió y el líder no se enteró"


@pytest.mark.asyncio
async def test_no_se_aprueba_un_traspaso_de_un_equipo_ya_devuelto(
    conexion, agencia, sesion_admin
):
    """La guarda que evita contar el mismo equipo dos veces.

    El escenario, que el propio endpoint documenta y del que «no se vuelve»:

      1. el traspaso queda pendiente y la línea sigue «entregada»
      2. el líder pide la devolución y bodega la confirma
      3. el artículo vuelve a Disponibles
      4. bodega aprueba el traspaso: el equipo constaría en la estantería
         Y en manos de un integrante a la vez

    El índice `ux_asignacion_activa` NO lo cubre: impide dos custodias vivas
    sobre la misma línea, no una custodia sobre una línea ya devuelta. Esta
    condición es lo único que lo detiene.
    """
    equipo, _, _, linea, peticion = await _traspaso_pendiente(conexion, agencia)
    # El equipo vuelve a bodega mientras el traspaso espera decisión.
    await conexion.execute(
        f"UPDATE {ESQUEMA}.solicitud_detalle SET estado_uuid = $2 WHERE uuid = $1",
        linea.linea_uuid,
        await F.uuid_estado_solicitud(conexion, "devuelta"),
    )

    with pytest.raises(AppError):
        await EP.aprobar_reasignacion(peticion, SIN_COMENTARIO, conexion, sesion_admin)

    assert await _quien_tiene(conexion, linea.linea_uuid) is None, (
        "nació una custodia sobre un equipo que ya estaba en la estantería: "
        "el mismo artículo contado dos veces"
    )


@pytest.mark.asyncio
async def test_no_se_aprueba_hacia_alguien_dado_de_baja(
    conexion, agencia, sesion_admin
):
    """Entre pedir el traspaso y aprobarlo cabe una baja.

    Sin esta guarda el equipo quedaría a nombre de una ficha que ya no sale en
    ningún listado — y con ella fuera de la cuenta, su cuadrilla se podría
    archivar y su líder apagar.

    QUÉ PROTEGE DE VERDAD, medido por mutación: hay DOS defensas y esta prueba
    pasa por la de abajo. El `if not destino.activo` del endpoint da el mensaje
    bonito, pero quitarlo no rompe nada — `AsignacionRepository.crear` lleva la
    condición en su propio WHERE («ficha activa, en cuadrilla activa, de líder
    activo») y devuelve None, que el endpoint traduce en error igual.

    Se deja escrita porque el caso importa y alguien tiene que vigilarlo, pero
    quien la lea debe saber que lo que la sostiene es el WHERE del repositorio,
    no el `if` del endpoint. Es la doctrina del proyecto funcionando: la
    garantía en la escritura, no en una comprobación previa.
    """
    equipo, _, destino, linea, peticion = await _traspaso_pendiente(conexion, agencia)
    await conexion.execute(
        f"UPDATE {ESQUEMA}.persona SET activo = FALSE WHERE uuid = $1", destino
    )

    with pytest.raises(AppError):
        await EP.aprobar_reasignacion(peticion, SIN_COMENTARIO, conexion, sesion_admin)

    assert await _quien_tiene(conexion, linea.linea_uuid) is None


@pytest.mark.asyncio
async def test_un_traspaso_no_se_resuelve_dos_veces(conexion, agencia, sesion_admin):
    """Dos bodegueros mirando la misma cola.

    El `UPDATE` de `aprobar` es condicional sobre «sigue pendiente», así que el
    segundo no toca nada y el endpoint lo traduce a un error de negocio en vez
    de crear una segunda custodia.
    """
    equipo, _, _, linea, peticion = await _traspaso_pendiente(conexion, agencia)

    await EP.aprobar_reasignacion(peticion, SIN_COMENTARIO, conexion, sesion_admin)
    with pytest.raises(AppError):
        await EP.aprobar_reasignacion(peticion, SIN_COMENTARIO, conexion, sesion_admin)

    vivas = await conexion.fetchval(
        f"""
        SELECT COUNT(*) FROM {ESQUEMA}.asignacion
        WHERE solicitud_detalle_uuid = $1 AND fecha_retorno_lider IS NULL
        """,
        linea.linea_uuid,
    )
    assert vivas == 1, f"la segunda aprobación creó otra custodia ({vivas} vivas)"


@pytest.mark.asyncio
async def test_rechazar_deja_el_equipo_con_el_lider(conexion, agencia, sesion_admin):
    """Rechazar no devuelve el equipo a su dueño anterior, y es correcto.

    La custodia del origen se cerró al pedir el traspaso. Si bodega rechaza, el
    equipo se queda con el líder —donde ya estaba— y él lo devuelve por el
    camino normal. Reabrir la custodia vieja sería inventar un movimiento que no
    ocurrió.
    """
    equipo, _, _, linea, peticion = await _traspaso_pendiente(conexion, agencia)

    await EP.rechazar_reasignacion(peticion, SIN_COMENTARIO, conexion, sesion_admin)

    assert await _quien_tiene(conexion, linea.linea_uuid) is None
    estado = await conexion.fetchval(
        f"""
        SELECT CASE WHEN fecha_rechazo IS NOT NULL THEN 'rechazada' ELSE 'otra' END
        FROM {ESQUEMA}.reasignacion WHERE uuid = $1
        """,
        peticion,
    )
    assert estado == "rechazada"
