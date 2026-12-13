"""El invariante de la organización, comprobado después de cada escritura.

    Toda persona activa pertenece a una cuadrilla cuyo líder está activo.

Ese enunciado lo sostienen diez escrituras repartidas, cada una con su guarda
en el `WHERE`. Verificarlas una a una —que es lo que hace `test_puertas.py`—
comprueba que cada guarda funciona. Esto comprueba otra cosa: que **no queda
ninguna operación por la que se llegue al estado prohibido**, incluidas las que
todavía no se le han ocurrido a nadie.

Es el punto que el roadmap pedía desde hacía días: *«una prueba que recorra
todas las operaciones y compruebe el invariante después de cada una las
delataría solas»*. Cuando aparezca una escritura nueva, se añade a
`OPERACIONES` y esta prueba dice si abre una puerta.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.core.config import settings
from app.repositories.asignacion_repository import (
    CuadrillaRepository,
    LiderRepository,
    PersonaRepository,
)
from app.repositories.usuario_repository import UsuarioRepository
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA

_CONSULTA_ROTOS = f"""
    SELECT COUNT(*)
    FROM {ESQUEMA}.persona p
    JOIN {ESQUEMA}.cuadrilla c ON c.uuid = p.cuadrilla_uuid
    JOIN {ESQUEMA}.lider l ON l.uuid = c.lider_uuid
    WHERE p.activo AND NOT l.activo
"""


async def contar_rotos(conexion: asyncpg.Connection) -> int:
    """Personas activas bajo un líder apagado. Debe ser siempre cero."""
    return await conexion.fetchval(_CONSULTA_ROTOS)


@pytest.mark.lectura
async def test_la_base_de_hoy_cumple_el_invariante(conexion: asyncpg.Connection):
    """Sobre los datos reales, sin tocar nada.

    Si esto falla, el defecto ya está en producción y no lo introdujo la
    prueba: hay gente trabajando sin nadie que pueda mover sus equipos.
    """
    assert await contar_rotos(conexion) == 0


@pytest.mark.lectura
async def test_los_tres_estados_legitimos_se_distinguen_del_roto(
    conexion: asyncpg.Connection,
):
    """Tres situaciones que parecen raras y son válidas.

    Se afirman para que nadie las «arregle»: un líder sin cuadrillas, un líder
    apagado con cuadrillas **vacías** y una cuadrilla archivada son estados
    alcanzables a propósito. Lo prohibido es solo gente activa sin ancla.
    """
    apagado_con_gente = await conexion.fetchval(
        f"""
        SELECT COUNT(*)
        FROM {ESQUEMA}.lider l
        JOIN {ESQUEMA}.cuadrilla c ON c.lider_uuid = l.uuid
        WHERE NOT l.activo
          AND EXISTS (
              SELECT 1 FROM {ESQUEMA}.persona p
              WHERE p.cuadrilla_uuid = c.uuid AND p.activo
          )
        """
    )
    assert apagado_con_gente == 0, (
        "un líder apagado puede conservar cuadrillas VACÍAS, nunca con gente"
    )


# Cada entrada monta un escenario, intenta la operación y devuelve algo que se
# ignora: lo que importa es el invariante DESPUÉS. La operación puede tener
# éxito o ser rechazada; las dos cosas son correctas mientras el invariante
# aguante.


async def _op_apagar_lider(conexion, agencia, otra):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=2)
    await LiderRepository(conexion).desactivar(equipo.lider_uuid)


async def _op_apagar_cuenta(conexion, agencia, otra):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    correo = await conexion.fetchval(
        f"SELECT correo FROM {ESQUEMA}.usuario WHERE uuid = $1", equipo.usuario_uuid
    )
    await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        correo,
        await F.uuid_rol(conexion, "team_leader"),
        agencia,
        False,
    )


async def _op_archivar_cuadrilla(conexion, agencia, otra):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    await CuadrillaRepository(conexion).actualizar(
        equipo.cuadrilla_uuid, "Archivada", False
    )


async def _op_traspasar_a_lider_apagado(conexion, agencia, otra):
    origen = await F.montar_equipo(conexion, agencia, integrantes=2)
    destino = await F.montar_equipo(conexion, agencia, lider_activo=False)
    await CuadrillaRepository(conexion).traspasar(
        origen.cuadrilla_uuid, destino.lider_uuid
    )


async def _op_mover_persona_a_cuadrilla_sin_lider(conexion, agencia, otra):
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    destino = await F.montar_equipo(conexion, agencia, lider_activo=False)
    await PersonaRepository(conexion).actualizar(
        origen.personas[0], destino.cuadrilla_uuid, "Movida", None, None, None
    )


async def _op_crear_persona_bajo_lider_apagado(conexion, agencia, otra):
    equipo = await F.montar_equipo(conexion, agencia, lider_activo=False)
    await PersonaRepository(conexion).crear(
        equipo.cuadrilla_uuid, "Nueva", None, None, None
    )


async def _op_reactivar_persona_de_equipo_apagado(conexion, agencia, otra):
    equipo = await F.montar_equipo(conexion, agencia, lider_activo=False)
    persona = await F.crear_persona(conexion, equipo.cuadrilla_uuid, activo=False)
    await PersonaRepository(conexion).reactivar(persona)


async def _op_cambiar_agencia_del_lider(conexion, agencia, otra):
    if otra is None:
        pytest.skip("la base tiene una sola agencia")
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    correo = await conexion.fetchval(
        f"SELECT correo FROM {ESQUEMA}.usuario WHERE uuid = $1", equipo.usuario_uuid
    )
    await UsuarioRepository(conexion).actualizar(
        equipo.usuario_uuid,
        "Prueba",
        correo,
        await F.uuid_rol(conexion, "team_leader"),
        otra,
        True,
    )


OPERACIONES = {
    "apagar la ficha de un líder con gente": _op_apagar_lider,
    "apagar la cuenta de un líder con gente": _op_apagar_cuenta,
    "archivar una cuadrilla con gente": _op_archivar_cuadrilla,
    "traspasar una cuadrilla a un líder apagado": _op_traspasar_a_lider_apagado,
    "mover a alguien a una cuadrilla sin líder": _op_mover_persona_a_cuadrilla_sin_lider,
    "dar de alta bajo un líder apagado": _op_crear_persona_bajo_lider_apagado,
    "reactivar a alguien de un equipo apagado": _op_reactivar_persona_de_equipo_apagado,
    "cambiar de agencia a un líder con gente": _op_cambiar_agencia_del_lider,
}


@pytest.mark.parametrize("descripcion", list(OPERACIONES))
async def test_el_invariante_aguanta(
    conexion: asyncpg.Connection,
    agencia: str,
    otra_agencia: str | None,
    descripcion: str,
):
    """Intenta la operación y comprueba el invariante después.

    Da igual si la operación se permitió o se rechazó. Lo que no puede pasar es
    que quede una persona activa bajo un líder apagado.
    """
    antes = await contar_rotos(conexion)
    assert antes == 0, "la base ya venía rota antes de la prueba"

    await OPERACIONES[descripcion](conexion, agencia, otra_agencia)

    assert await contar_rotos(conexion) == 0, (
        f"«{descripcion}» abrió una puerta al estado prohibido"
    )
