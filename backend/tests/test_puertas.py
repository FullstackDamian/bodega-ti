"""Las diez escrituras que llevan una guarda de negocio dentro del `WHERE`.

Una prueba por puerta. Cada una comprueba las dos mitades, porque una guarda
que rechaza todo también «pasaría» la mitad negativa:

- con la condición rota, la escritura **no ocurre**
- con la condición sana, la escritura **sí ocurre**

Se llama al repositorio y no al endpoint a propósito. La regla vive en el SQL:
si se probara a través del endpoint, un `if` en Python que se adelantara al
`WHERE` daría el mismo resultado verde, y es exactamente el defecto que
llegó a haber en el traspaso. Los endpoints se
prueban aparte, por lo que ellos aportan: el mensaje y el código HTTP.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.core.config import settings
from app.core.exceptions import RutDuplicadoError
from app.repositories.asignacion_repository import (
    AsignacionRepository,
    CuadrillaRepository,
    LiderRepository,
    PersonaRepository,
)
from app.repositories.usuario_repository import UsuarioRepository
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA


async def _correo_de(conexion: asyncpg.Connection, usuario_uuid: str) -> str:
    return await conexion.fetchval(
        f"SELECT correo FROM {ESQUEMA}.usuario WHERE uuid = $1", usuario_uuid
    )


# --------------------------------------------------------------------------
# Puerta 1 · apagar la ficha de un líder
# --------------------------------------------------------------------------


async def test_no_se_apaga_un_lider_con_gente(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    assert await LiderRepository(conexion).desactivar(equipo.lider_uuid) is False


async def test_si_se_apaga_un_lider_sin_gente(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)
    assert await LiderRepository(conexion).desactivar(equipo.lider_uuid) is True


async def test_una_cuadrilla_archivada_con_gente_tambien_frena_el_apagado(
    conexion, agencia
):
    """La guarda mira las cuadrillas del líder, no solo las activas.

    Archivar no saca a nadie —archivada significa vacía—, así que si una
    archivada tuviera gente dentro, apagar al líder la dejaría sin ancla igual.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    await conexion.execute(
        f"UPDATE {ESQUEMA}.cuadrilla SET activa = FALSE WHERE uuid = $1",
        equipo.cuadrilla_uuid,
    )
    assert await LiderRepository(conexion).desactivar(equipo.lider_uuid) is False


# --------------------------------------------------------------------------
# Puerta 2 · dar de alta a alguien
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "lider_activo, cuadrilla_activa, admite",
    [
        (True, True, True),
        (True, False, False),
        (False, True, False),
        (False, False, False),
    ],
)
async def test_solo_admite_gente_una_cuadrilla_activa_de_lider_activo(
    conexion, agencia, lider_activo, cuadrilla_activa, admite
):
    """Las cuatro combinaciones. La regla entera, en una tabla."""
    equipo = await F.montar_equipo(
        conexion, agencia, lider_activo=lider_activo, cuadrilla_activa=cuadrilla_activa
    )
    creada = await PersonaRepository(conexion).crear(
        equipo.cuadrilla_uuid, "Nueva", None, None, None
    )
    assert (creada is not None) is admite


# --------------------------------------------------------------------------
# Puerta 3 · traspasar una cuadrilla
# --------------------------------------------------------------------------


async def test_no_se_traspasa_a_un_lider_apagado(conexion, agencia):
    """La guarda está en el `UPDATE`, no en un `if` del endpoint.

    Se llama al repositorio justamente por eso: esto llegó a pasar en
    verde a través del endpoint y el `UPDATE` no tenía ninguna condición.
    """
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    destino = await F.montar_equipo(conexion, agencia, lider_activo=False)
    resultado = await CuadrillaRepository(conexion).traspasar(
        origen.cuadrilla_uuid, destino.lider_uuid
    )
    assert resultado is None


async def test_no_se_traspasa_a_un_lider_de_otra_agencia(
    conexion, agencia, otra_agencia
):
    if otra_agencia is None:
        pytest.skip("la base tiene una sola agencia")
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    destino = await F.montar_equipo(conexion, otra_agencia)
    resultado = await CuadrillaRepository(conexion).traspasar(
        origen.cuadrilla_uuid, destino.lider_uuid
    )
    assert resultado is None


async def test_si_se_traspasa_a_un_lider_activo_de_la_misma_agencia(conexion, agencia):
    origen = await F.montar_equipo(conexion, agencia, integrantes=2)
    destino = await F.montar_equipo(conexion, agencia)
    resultado = await CuadrillaRepository(conexion).traspasar(
        origen.cuadrilla_uuid, destino.lider_uuid
    )
    assert resultado is not None
    assert str(resultado.lider_uuid) == destino.lider_uuid
    assert resultado.cantidad_integrantes == 2, "la gente viaja con la cuadrilla"


# --------------------------------------------------------------------------
# Puerta 4 · archivar una cuadrilla
# --------------------------------------------------------------------------


async def test_no_se_archiva_una_cuadrilla_con_gente(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    resultado = await CuadrillaRepository(conexion).actualizar(
        equipo.cuadrilla_uuid, "Intento", False
    )
    assert resultado is None


async def test_renombrar_una_cuadrilla_con_gente_si_se_permite(conexion, agencia):
    """La guarda actúa solo al archivar (`$3 OR ...`), no a la permanencia."""
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    resultado = await CuadrillaRepository(conexion).actualizar(
        equipo.cuadrilla_uuid, "Nombre Corregido", True
    )
    assert resultado is not None
    assert resultado.nombre == "Nombre Corregido"


# --------------------------------------------------------------------------
# Puerta 5 · mover a alguien de cuadrilla
# --------------------------------------------------------------------------


async def test_no_se_mueve_a_alguien_a_una_cuadrilla_sin_lider(conexion, agencia):
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    destino = await F.montar_equipo(conexion, agencia, lider_activo=False)
    resultado = await PersonaRepository(conexion).actualizar(
        origen.personas[0], destino.cuadrilla_uuid, "Movida", None, None, None
    )
    assert resultado is None


async def test_corregir_el_nombre_sin_moverla_no_pasa_por_la_guarda(conexion, agencia):
    """Quedarse donde está no se comprueba: ya vive ahí.

    Sin este matiz, la guarda impedía corregirle el nombre a quien estuviera en
    una cuadrilla archivada, que es un estado alcanzable a propósito.
    """
    equipo = await F.montar_equipo(conexion, agencia, cuadrilla_activa=False)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    resultado = await PersonaRepository(conexion).actualizar(
        persona, equipo.cuadrilla_uuid, "Nombre Corregido", None, None, None
    )
    assert resultado is not None
    assert resultado.nombre == "Nombre Corregido"


# --------------------------------------------------------------------------
# Puerta 6 · reactivar a alguien
# --------------------------------------------------------------------------


async def test_no_vuelve_alguien_a_un_equipo_que_no_puede_recibirle(conexion, agencia):
    """Reactivar es un alta más: su cuadrilla tiene que poder recibirle.

    Sin esto, reactivar era la puerta de atrás del alta.
    """
    equipo = await F.montar_equipo(conexion, agencia, lider_activo=False)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid, activo=False)
    assert await PersonaRepository(conexion).reactivar(persona) is False


async def test_si_vuelve_alguien_a_un_equipo_sano(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid, activo=False)
    assert await PersonaRepository(conexion).reactivar(persona) is True


# --------------------------------------------------------------------------
# Puerta 7 · dar de baja a alguien
# --------------------------------------------------------------------------


@pytest.mark.parametrize("estado", ["pendiente", "aprobada", "devolucion_solicitada"])
async def test_no_se_da_de_baja_a_quien_tiene_una_linea_sin_cerrar(
    conexion, agencia, estado
):
    """La línea ya lleva su nombre desde que se levanta la cabecera.

    `pendiente` y `aprobada`: el equipo viaja hacia ella y todavía no existe la
    custodia. `devolucion_solicitada`: lo tiene en la mano y bodega aún no ha
    acusado recibo —la custodia se cerró al pedir la devolución—. En los tres
    casos el recuento de custodias activas dice cero, y engañaba.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    await F.crear_linea(conexion, agencia, equipo.usuario_uuid, persona, estado)
    assert await PersonaRepository(conexion).desactivar(persona) is False


async def test_si_se_da_de_baja_a_quien_no_tiene_nada_pendiente(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    assert await PersonaRepository(conexion).desactivar(persona) is True


async def test_la_baja_de_la_desvinculacion_acepta_lo_que_la_simple_rechaza(
    conexion, agencia
):
    """Dos métodos, no un parámetro que apague la guarda.

    `desvincular` cierra las custodias y deja las líneas en
    `devolucion_solicitada` a propósito. La guarda estricta se bloquearía a sí
    misma al final de su propia transacción.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "devolucion_solicitada"
    )
    repo = PersonaRepository(conexion)
    assert await repo.desactivar(persona) is False
    assert await repo.desactivar_tras_desvincular(persona) is True


# --------------------------------------------------------------------------
# Puerta 8 · que nazca una custodia
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "roto, nace",
    [
        (None, True),
        ("persona", False),
        ("cuadrilla", False),
        ("lider", False),
    ],
)
async def test_la_custodia_solo_nace_en_manos_validas(conexion, agencia, roto, nace):
    """La última barrera, y la que cubre los tres caminos a la vez.

    Entrega de bodega, kit y traspaso entre integrantes acaban todos en este
    `INSERT`. Con la comprobación solo en `_validar_integrantes` —que corre una
    vez, al crear la solicitud— bastaba con que la situación cambiara después.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "aprobada"
    )

    if roto == "persona":
        await conexion.execute(
            f"UPDATE {ESQUEMA}.persona SET activo = FALSE WHERE uuid = $1", persona
        )
    elif roto == "cuadrilla":
        await conexion.execute(
            f"UPDATE {ESQUEMA}.cuadrilla SET activa = FALSE WHERE uuid = $1",
            equipo.cuadrilla_uuid,
        )
    elif roto == "lider":
        await conexion.execute(
            f"UPDATE {ESQUEMA}.lider SET activo = FALSE WHERE uuid = $1",
            equipo.lider_uuid,
        )

    creada = await AsignacionRepository(conexion).crear(
        linea.linea_uuid, persona, "prueba"
    )
    assert (creada is not None) is nace


@pytest.mark.parametrize("roto", ["persona", "cuadrilla", "lider"])
async def test_el_rechazo_de_la_custodia_dice_por_que(conexion, agencia, roto):
    """El None no basta: el bodeguero tiene que saber qué resolver."""
    equipo = await F.montar_equipo(conexion, agencia)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid, nombre="Ana Prueba")
    tabla = {"persona": "persona", "cuadrilla": "cuadrilla", "lider": "lider"}[roto]
    columna = "activa" if roto == "cuadrilla" else "activo"
    objetivo = {
        "persona": persona,
        "cuadrilla": equipo.cuadrilla_uuid,
        "lider": equipo.lider_uuid,
    }[roto]
    await conexion.execute(
        f"UPDATE {ESQUEMA}.{tabla} SET {columna} = FALSE WHERE uuid = $1", objetivo
    )
    motivo = await PersonaRepository(conexion).motivo_no_puede_recibir(persona)
    assert motivo, "sin motivo, el 409 no dice nada útil"


# --------------------------------------------------------------------------
# Puertas 9 y 10 · el formulario de usuario
# --------------------------------------------------------------------------


async def test_no_se_apaga_la_cuenta_de_un_lider_con_gente(conexion, agencia):
    """La otra puerta al mismo sitio: no entra, su ficha sigue encendida."""
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    resultado = await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, "team_leader"),
        agencia,
        False,
    )
    assert resultado is None


async def test_no_se_cambia_de_agencia_a_un_lider_con_gente(
    conexion, agencia, otra_agencia
):
    """Se llevaría consigo la cuadrilla, su gente y los equipos prestados.

    `traspasar_cuadrilla` lo prohíbe con un mensaje explícito; por aquí pasaba
    en silencio.
    """
    if otra_agencia is None:
        pytest.skip("la base tiene una sola agencia")
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    resultado = await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, "team_leader"),
        otra_agencia,
        True,
    )
    assert resultado is None


@pytest.mark.parametrize("rol", ["admin", "bodeguero"])
async def test_un_lider_activo_no_se_convierte_en_rol_de_gestion(
    conexion, agencia, rol
):
    """`crear_lider` prohíbe lo contrario; esta era la vuelta por detrás."""
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    resultado = await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, rol),
        agencia,
        True,
    )
    assert resultado is None


async def test_renombrar_a_un_lider_con_gente_si_se_permite(conexion, agencia):
    """Las guardas actúan sobre el cambio, no sobre la permanencia.

    Corregir un nombre o un correo es lo que se hace a diario y no toca nada.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    resultado = await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Nombre Corregido",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, "team_leader"),
        agencia,
        True,
    )
    assert resultado is not None
    assert resultado.nombre == "Nombre Corregido"


@pytest.mark.parametrize(
    "cambio", ["apagar la cuenta", "cambiar de agencia", "pasar a admin"]
)
async def test_el_rechazo_del_formulario_de_usuario_dice_cual_de_las_tres(
    conexion, agencia, otra_agencia, cambio
):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    rol_lider = await F.uuid_rol(conexion, "team_leader")
    destino_agencia, rol, activo = agencia, rol_lider, True

    if cambio == "apagar la cuenta":
        activo = False
    elif cambio == "cambiar de agencia":
        if otra_agencia is None:
            pytest.skip("la base tiene una sola agencia")
        destino_agencia = otra_agencia
    else:
        rol = await F.uuid_rol(conexion, "admin")

    motivo = await UsuarioRepository(conexion).motivo_no_actualizable(
        equipo.usuario_uuid, rol, destino_agencia, activo
    )
    assert motivo, f"«{cambio}» se rechaza sin explicar por qué"


# --------------------------------------------------------------------------
# Las ramas PERMITIDAS · que la guarda no se pase de celosa
# --------------------------------------------------------------------------
#
# Sin estas, endurecer una guarda a «ningún líder se puede apagar ni mover»
# no rompería ninguna prueba, y bloquearía en silencio operaciones legítimas
# de la pantalla de usuarios. Una guarda solo está bien probada cuando se
# comprueban sus dos lados.


async def test_si_se_apaga_la_cuenta_de_un_lider_sin_gente(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)
    resultado = await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, "team_leader"),
        agencia,
        False,
    )
    assert resultado is not None
    assert resultado.activo is False


async def test_si_se_cambia_de_agencia_a_un_lider_sin_gente(
    conexion, agencia, otra_agencia
):
    """Nadie se queda sin ancla: no hay a quien dejar atrás."""
    if otra_agencia is None:
        pytest.skip("la base tiene una sola agencia")
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)
    resultado = await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, "team_leader"),
        otra_agencia,
        True,
    )
    assert resultado is not None
    assert str(resultado.agencia_uuid) == otra_agencia


async def test_desarchivar_un_equipo_nunca_se_bloquea(conexion, agencia):
    """La condición se escribió para que desarchivar siempre pase.

    Incluso con gente dentro, que es un estado alcanzable: si alguien archivó
    un equipo y luego se metió gente por otra vía, bloquear el desarchivado
    dejaría a esa gente encerrada.
    """
    equipo = await F.montar_equipo(conexion, agencia, cuadrilla_activa=False)
    await F.crear_persona(conexion, equipo.cuadrilla_uuid)
    resultado = await CuadrillaRepository(conexion).actualizar(
        equipo.cuadrilla_uuid, "Devuelta a la vida", True
    )
    assert resultado is not None
    assert resultado.activa is True


async def test_dos_lideres_sin_agencia_se_consideran_de_la_misma(conexion, agencia):
    """`IS NOT DISTINCT FROM` y no `=`.

    Con `=`, dos NULL dan NULL y el traspaso quedaría bloqueado para siempre
    sin decir por qué. Es la misma semántica que tenía la comparación en Python.
    """
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    destino = await F.montar_equipo(conexion, agencia)
    for equipo in (origen, destino):
        await conexion.execute(
            f"UPDATE {ESQUEMA}.usuario SET agencia_uuid = NULL WHERE uuid = $1",
            equipo.usuario_uuid,
        )
    resultado = await CuadrillaRepository(conexion).traspasar(
        origen.cuadrilla_uuid, destino.lider_uuid
    )
    assert resultado is not None


async def test_habilitar_dos_veces_a_un_lider_ya_activo_no_duplica_su_ficha(
    conexion, agencia
):
    """La otra mitad del `ON CONFLICT (usuario_uuid) DO UPDATE SET activo = TRUE`.

    Se probaba que resucita a uno apagado —el defecto que lo motivó—, no que
    sobre uno encendido sea inofensivo.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    repo = LiderRepository(conexion)
    otra_vez = await repo.crear(equipo.usuario_uuid)
    assert str(otra_vez.uuid) == equipo.lider_uuid
    assert otra_vez.activo
    total = await conexion.fetchval(
        f"SELECT COUNT(*) FROM {ESQUEMA}.lider WHERE usuario_uuid = $1",
        equipo.usuario_uuid,
    )
    assert total == 1


async def test_editar_a_alguien_poniendole_un_rut_ya_usado_da_409_y_no_500(
    conexion, agencia, savepoint
):
    """La traducción del choque de RUT también en el camino de la EDICIÓN.

    Solo se ejercía desde el alta. Por aquí, una `UniqueViolationError` cruda
    llegaría al cliente como un 500 sin decir qué pasó.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    rut = f"E{F.sufijo()}"
    await F.crear_persona(conexion, equipo.cuadrilla_uuid, rut=rut)
    otra = await F.crear_persona(conexion, equipo.cuadrilla_uuid)

    async with savepoint():
        with pytest.raises(RutDuplicadoError) as caso:
            await PersonaRepository(conexion).actualizar(
                otra, equipo.cuadrilla_uuid, "Editada", rut, None, None
            )
        assert caso.value.status_code == 409


@pytest.mark.asyncio
async def test_no_se_cambia_de_agencia_a_un_lider_con_equipos_en_su_mano(
    conexion, agencia, otra_agencia
):
    """La cuadrilla vacía no basta: hay que mirar también lo que tiene ÉL.

    `dirige_gente` cuenta personas, y el líder no es una. Cuando bodega le
    entrega algo sin destinatario —o mientras un traspaso está a medio
    resolver— el artículo está en su mano y NO existe fila en `asignacion`.

    Sin esta condición, un líder con el equipo vacío pero con artículos encima
    cambiaba de agencia y cruzaba la frontera con material de la bodega que se
    lo prestó: nadie de la agencia de origen volvía a verlo.
    """
    if otra_agencia is None:
        pytest.skip("la base tiene una sola agencia")
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)
    # Entregada y sin persona: eso es «lo tiene el líder».
    await F.crear_linea(conexion, agencia, equipo.usuario_uuid, None, "entregada")

    repo = UsuarioRepository(conexion)
    resultado = await repo.actualizar(
        equipo.usuario_uuid,
        "Prueba",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, "team_leader"),
        otra_agencia,
        True,
    )
    assert resultado is None, (
        "se llevó a otra agencia artículos prestados por la bodega de la suya"
    )

    motivo = await repo.motivo_no_actualizable(
        equipo.usuario_uuid,
        await F.uuid_rol(conexion, "team_leader"),
        otra_agencia,
        True,
    )
    # El mensaje tiene que decir QUÉ hacer, no solo que no se puede.
    assert motivo is not None
    sin_tildes = F.sin_tildes(motivo).lower()
    assert "en su poder" in sin_tildes, motivo
    assert "devuelva" in sin_tildes, motivo


@pytest.mark.asyncio
async def test_un_lider_sin_gente_y_sin_equipos_si_cambia_de_agencia(
    conexion, agencia, otra_agencia
):
    """La guarda nueva no puede cerrar la puerta a quien no arrastra nada.

    Va junto a su gemela a propósito: una guarda que bloquea de más se detecta
    igual de tarde que una que bloquea de menos, y aquí el caso legítimo es
    justo el que se usa al recolocar a alguien.
    """
    if otra_agencia is None:
        pytest.skip("la base tiene una sola agencia")
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)

    resultado = await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        await _correo_de(conexion, equipo.usuario_uuid),
        await F.uuid_rol(conexion, "team_leader"),
        otra_agencia,
        True,
    )
    assert resultado is not None, "no arrastra nada: moverle debe permitirse"


@pytest.mark.asyncio
async def test_no_se_apaga_un_lider_con_equipos_en_su_mano(conexion, agencia):
    """La cuadrilla vacía no basta: hay que mirar lo que tiene ÉL.

    `persona` cuenta integrantes, y el líder no es uno. Cuando bodega le
    entrega algo sin destinatario —o mientras un traspaso espera decisión— el
    artículo está en su mano y NO existe fila en `asignacion`.

    Sin esta condición se apagaba a un líder con equipos encima, y esos equipos
    quedaban sin nadie que pudiera moverlos: ni él, que ya no entra, ni otro
    líder, porque no son suyos. Es el mismo agujero que había en el cambio
    de agencia, por otra puerta — y es la razón de que esta prueba exista.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)
    # Entregada y sin persona: eso es «lo tiene el líder».
    await F.crear_linea(conexion, agencia, equipo.usuario_uuid, None, "entregada")

    repo = LiderRepository(conexion)
    assert await repo.desactivar(equipo.lider_uuid) is False, (
        "se apagó un líder que sostiene equipos: quedan sin dueño que los mueva"
    )
    # El mensaje tiene que poder nombrarlos, no solo negarse.
    assert await repo.articulos_en_su_poder(equipo.lider_uuid), (
        "bloquea pero no sabe decir qué artículos lo impiden"
    )


@pytest.mark.asyncio
async def test_si_se_apaga_un_lider_sin_gente_y_sin_equipos(conexion, agencia):
    """La otra cara, y va aparte porque protege lo contrario.

    Una guarda que bloquea de más se descubre igual de tarde que una que
    bloquea de menos. Este es el caso legítimo: recolocar a alguien que no
    arrastra nada.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)

    assert await LiderRepository(conexion).desactivar(equipo.lider_uuid) is True, (
        "no arrastra nada: apagarlo debe permitirse"
    )


@pytest.mark.asyncio
async def test_no_se_apaga_la_cuenta_de_un_lider_con_equipos_en_su_mano(
    conexion, agencia
):
    """La tercera puerta al mismo estado prohibido.

    El mismo agujero apareció en tres sitios distintos: el cambio de agencia,
    la ficha de líder, y aquí — la cuenta de usuario. Los tres nacieron
    de la misma idea equivocada: que mirar los INTEGRANTES bastaba para saber
    si alguien arrastra equipos.

    Que un mismo error se cuele por tres puertas es la señal de que la
    pregunta estaba mal formulada, no de que se olvidara un caso.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)
    await F.crear_linea(conexion, agencia, equipo.usuario_uuid, None, "entregada")

    repo = UsuarioRepository(conexion)
    rol = await F.uuid_rol(conexion, "team_leader")
    correo = await _correo_de(conexion, equipo.usuario_uuid)

    assert (
        await repo.actualizar(equipo.usuario_uuid, "Prueba", correo, rol, agencia, False)
        is None
    ), "se apagó la cuenta de un líder que sostiene equipos"

    motivo = await repo.motivo_no_actualizable(equipo.usuario_uuid, rol, agencia, False)
    assert motivo is not None
    sin_tildes = F.sin_tildes(motivo).lower()
    assert "en su poder" in sin_tildes, motivo
    assert "devuelva" in sin_tildes, motivo


@pytest.mark.asyncio
async def test_si_se_apaga_la_cuenta_de_un_lider_sin_gente_y_sin_equipos(
    conexion, agencia
):
    """La cara legítima: dar de baja a quien no arrastra nada."""
    equipo = await F.montar_equipo(conexion, agencia, integrantes=0)

    assert (
        await UsuarioRepository(conexion).actualizar(
            equipo.usuario_uuid,
            "Prueba",
            await _correo_de(conexion, equipo.usuario_uuid),
            await F.uuid_rol(conexion, "team_leader"),
            agencia,
            False,
        )
        is not None
    ), "no arrastra nada: apagar su cuenta debe permitirse"
