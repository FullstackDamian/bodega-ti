"""La custodia: nacer, cerrarse y volver a abrirse.

Una custodia es la fila de `asignacion` que dice que un equipo concreto está
en las manos de un integrante concreto. Casi todo el sistema gira alrededor de
que esa fila diga la verdad, y las escrituras que la tocan son las más
guardadas del repositorio.

`reabrir_ultimo_retorno` es la que más condiciones lleva —cuatro— y hasta ahora
no tenía ni una línea de cobertura, ni siquiera el camino feliz. Existe porque
`solicitar_devolucion` cierra la custodia al **pedir** la devolución: si bodega
luego dice «no llegó», el equipo sigue con el integrante y el sistema estaría
diciendo que no lo tiene nadie.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.core.config import settings
from app.repositories.asignacion_repository import (
    AsignacionRepository,
    PersonaRepository,
)
from app.repositories.solicitud_repository import SolicitudRepository
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA


# --------------------------------------------------------------------------
# Que no nazcan dos sobre la misma línea
# --------------------------------------------------------------------------


async def test_una_linea_no_puede_tener_dos_custodias_vivas(
    conexion: asyncpg.Connection, agencia: str, savepoint
):
    """`ux_asignacion_activa` es la garantía de que un equipo no está en dos manos.

    Es un índice parcial, no una comprobación en Python: la levanta Postgres al
    intentar el segundo `INSERT`. Sin savepoint, esa violación abortaría la
    transacción de la prueba entera.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    una = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    otra = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, una, "aprobada"
    )
    repo = AsignacionRepository(conexion)

    assert await repo.crear(linea.linea_uuid, una, "la primera") is not None

    async with savepoint():
        with pytest.raises(asyncpg.UniqueViolationError):
            await repo.crear(linea.linea_uuid, otra, "la segunda")


# --------------------------------------------------------------------------
# Cerrarla
# --------------------------------------------------------------------------


async def test_cerrar_dos_veces_la_misma_custodia_no_pisa_la_fecha_original(
    conexion: asyncpg.Connection, agencia: str
):
    """La guarda es `AND fecha_retorno_lider IS NULL`.

    Sin ella, el segundo cierre sobrescribiría en silencio la fecha real de la
    devolución con la de hoy, y el historial mentiría.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "aprobada"
    )
    repo = AsignacionRepository(conexion)
    custodia = await repo.crear(linea.linea_uuid, persona, "prueba")

    assert await repo.marcar_retorno_lider(custodia, "primera") is True

    fecha_original = await conexion.fetchval(
        f"SELECT fecha_retorno_lider FROM {ESQUEMA}.asignacion WHERE uuid = $1",
        custodia,
    )
    assert await repo.marcar_retorno_lider(custodia, "segunda") is False
    fecha_despues = await conexion.fetchval(
        f"SELECT fecha_retorno_lider FROM {ESQUEMA}.asignacion WHERE uuid = $1",
        custodia,
    )
    assert fecha_despues == fecha_original


# --------------------------------------------------------------------------
# Volver a abrirla
# --------------------------------------------------------------------------


async def test_reabrir_devuelve_la_custodia_a_quien_nunca_solto_el_equipo(
    conexion: asyncpg.Connection, agencia: str
):
    """El camino feliz: bodega dice «no llegó» y el equipo sigue con su portador."""
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "aprobada"
    )
    repo = AsignacionRepository(conexion)
    custodia = await repo.crear(linea.linea_uuid, persona, "prueba")
    await repo.marcar_retorno_lider(custodia, "devolución pedida")

    assert await repo.reabrir_ultimo_retorno(linea.linea_uuid) is True

    viva = await repo.obtener_activa_de_linea(linea.linea_uuid)
    assert viva is not None
    assert str(viva.uuid) == custodia


async def test_no_se_reabre_la_custodia_de_alguien_dado_de_baja(
    conexion: asyncpg.Connection, agencia: str
):
    """Al desvincularle entregó sus equipos al líder.

    Devolvérselos resucitaría una custodia de quien ya no está en el equipo, y
    esa persona no sale en ningún listado: el equipo quedaría ilocalizable.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "aprobada"
    )
    repo = AsignacionRepository(conexion)
    custodia = await repo.crear(linea.linea_uuid, persona, "prueba")
    await repo.marcar_retorno_lider(custodia, "entregada al líder")
    await conexion.execute(
        f"UPDATE {ESQUEMA}.persona SET activo = FALSE WHERE uuid = $1", persona
    )

    assert await repo.reabrir_ultimo_retorno(linea.linea_uuid) is False


async def test_no_se_reabre_si_ya_hay_una_custodia_viva_sobre_la_linea(
    conexion: asyncpg.Connection, agencia: str
):
    """Reabrir con una viva dejaría dos, que es lo que `ux_asignacion_activa` impide.

    La guarda está en el propio `UPDATE` para que el intento no acabe en una
    violación de índice, que aborta la transacción de quien la provoca.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "aprobada"
    )
    repo = AsignacionRepository(conexion)
    vieja = await repo.crear(linea.linea_uuid, persona, "la vieja")
    await repo.marcar_retorno_lider(vieja, "cerrada")
    assert await repo.crear(linea.linea_uuid, persona, "la nueva") is not None

    assert await repo.reabrir_ultimo_retorno(linea.linea_uuid) is False
    assert await repo.contar_activas_por_linea(linea.linea_uuid) == 1


async def test_no_se_reabre_una_custodia_que_se_cerro_por_renovacion(
    conexion: asyncpg.Connection, agencia: str
):
    """Ahí el integrante entregó el equipo de verdad, porque recibió otro a cambio.

    El recibo en `renovacion` es lo único que distingue ese cierre del de una
    devolución que bodega luego rechaza.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "aprobada"
    )
    repo = AsignacionRepository(conexion)
    custodia = await repo.crear(linea.linea_uuid, persona, "prueba")
    await repo.marcar_retorno_lider(custodia, "entregada al renovar")

    # El recibo, con lo mínimo que la tabla exige. Todas sus columnas
    # obligatorias son claves: se rellenan con lo que ya monta el escenario.
    await conexion.execute(
        f"""
        INSERT INTO {ESQUEMA}.renovacion
            (asignacion_anterior_uuid, solicitud_detalle_uuid, persona_uuid,
             articulo_anterior_uuid, articulo_nuevo_uuid, destino_equipo_reemplazado)
        VALUES ($1, $2, $3, $4, $5, 'devolver')
        """,
        custodia,
        linea.linea_uuid,
        persona,
        linea.articulo_uuid,
        await F.otro_articulo(conexion, linea.articulo_uuid, agencia),
    )

    assert await repo.reabrir_ultimo_retorno(linea.linea_uuid) is False


# --------------------------------------------------------------------------
# La baja mira el equipo EN LA MANO, no solo la línea
# --------------------------------------------------------------------------


async def test_no_se_da_de_baja_a_quien_tiene_un_equipo_en_la_mano(
    conexion: asyncpg.Connection, agencia: str
):
    """La **primera** guarda de `desactivar`, la de las custodias vivas.

    Las demás pruebas solo ejercen la segunda —las líneas sin cerrar—, así que
    sin esta se podría borrar el `NOT EXISTS` y la suite seguiría en verde.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "entregada"
    )
    await AsignacionRepository(conexion).crear(linea.linea_uuid, persona, "en su mano")

    assert await PersonaRepository(conexion).desactivar(persona) is False


async def test_la_baja_de_la_desvinculacion_tampoco_acepta_un_equipo_en_la_mano(
    conexion: asyncpg.Connection, agencia: str
):
    """Lo que `desactivar_tras_desvincular` relaja y lo que NO.

    Acepta las líneas en `devolucion_solicitada` —las deja la propia
    desvinculación— pero sigue exigiendo que no quede ninguna custodia viva. Sin
    esta prueba los dos métodos eran indistinguibles para la suite.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "entregada"
    )
    await AsignacionRepository(conexion).crear(linea.linea_uuid, persona, "en su mano")

    assert await PersonaRepository(conexion).desactivar_tras_desvincular(persona) is False


# --------------------------------------------------------------------------
# Quién lo tiene HOY, que no es para quién se pidió
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_la_cola_dice_quien_tiene_el_equipo_hoy(conexion, agencia):
    """Tras un traspaso, las pantallas deben nombrar al poseedor actual.

    `solicitud_detalle.persona_uuid` se fija al levantar la solicitud y no se
    mueve nunca: es un registro de para quién se pidió. La custodia sí se mueve
    —traspasos, renovaciones con reasignación—, y cuando lo hace las dos dejan
    de coincidir.

    Antes, la consulta compartida solo exponía la primera, así que
    «Mis movimientos» y la cola de bodega seguían nombrando al primer
    destinatario para siempre. El equipo estaba con Luis y la pantalla decía
    Ana.

    Se deriva de la custodia viva en la propia consulta —no hay columna nueva
    que mantener al día—, que es la misma doctrina que usa la lista de equipos
    del líder.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    pidio = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Ana")
    tiene = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Luis")
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, pidio, "entregada"
    )
    # La custodia nace en otras manos que las de la solicitud: es justo lo que
    # deja un traspaso ya resuelto por bodega.
    await AsignacionRepository(conexion).crear(linea.linea_uuid, tiene, "traspaso")

    filas = await SolicitudRepository(conexion).listar_lineas_usuario(
        equipo.usuario_uuid
    )
    fila = next(f for f in filas if str(f.linea_uuid) == linea.linea_uuid)

    assert fila.persona_nombre == "Ana", "la solicitud recuerda para quién se pidió"
    assert fila.poseedor_nombre == "Luis", (
        "la pantalla seguiría nombrando a quien ya no lo tiene"
    )
