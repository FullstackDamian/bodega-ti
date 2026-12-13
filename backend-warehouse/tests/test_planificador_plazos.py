"""Los dos avisos que nacen del reloj, no de que alguien pulse algo.

Los otros ocho salen dentro de la transacción que decide: bodega aprueba y el
líder se entera. Estos dos no tienen quién los dispare más que el paso del
tiempo, así que necesitan un barrido — y un barrido puede repetirse, que es el
riesgo que estas pruebas vigilan.

LA FECHA DE VENCIMIENTO SE CALCULA, NO SE LEE. `v_prestamo_plazos` la deriva de
`fecha_entrega + dias_prestamo + dias_prorroga` en cuanto hay entrega, e ignora
la columna `fecha_devolucion_prevista` guardada. Montar el escenario tocando esa
columna no cambia nada de lo que ve el planificador — costó un intento
descubrirlo, y por eso las fábricas de aquí abajo mueven la fecha de ENTREGA.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.core.config import settings
from app.repositories.notificacion_repository import (
    TIPO_RECORDATORIO,
    TIPO_VENCIMIENTO,
)
from app.services import planificador_plazos as PP
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA


async def _prestamo_que_vence_en(
    conexion: asyncpg.Connection, agencia: str, equipo, persona: str, dias: int
) -> str:
    """Una línea entregada cuyo plazo termina dentro de `dias` días.

    Se consigue moviendo la ENTREGA hacia atrás sobre un préstamo de 7 días:
    entregada hace `7 - dias` días vence dentro de `dias`. Con `dias` negativo,
    ya venció.
    """
    linea = await F.crear_linea(conexion, agencia, equipo.usuario_uuid, persona, "entregada")
    await conexion.execute(
        f"""
        UPDATE {ESQUEMA}.solicitud_detalle
        SET fecha_entrega = NOW() - ($2::int || ' days')::interval,
            dias_prestamo = 7,
            tipo_asignacion = 'por_tiempo'
        WHERE uuid = $1
        """,
        linea.linea_uuid,
        7 - dias,
    )
    return linea.linea_uuid


async def _tipos_avisados(conexion: asyncpg.Connection, linea_uuid: str) -> set[str]:
    filas = await conexion.fetch(
        f"SELECT tipo FROM {ESQUEMA}.notificacion WHERE solicitud_detalle_uuid = $1",
        linea_uuid,
    )
    return {f["tipo"] for f in filas}


@pytest.mark.asyncio
async def test_avisa_de_lo_que_esta_por_vencer_y_de_lo_vencido(conexion, agencia):
    """El barrido distingue los tres casos: lejos, cerca y pasado."""
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    persona = equipo.personas[0]
    dias = settings.DIAS_AVISO_ANTES_DE_VENCER

    lejos = await _prestamo_que_vence_en(conexion, agencia, equipo, persona, dias + 4)
    cerca = await _prestamo_que_vence_en(conexion, agencia, equipo, persona, dias)
    pasado = await _prestamo_que_vence_en(conexion, agencia, equipo, persona, -1)

    await PP.barrer(conexion)

    assert await _tipos_avisados(conexion, lejos) == set(), (
        "avisó de algo que aún queda lejos: la campana se vuelve ruido"
    )
    assert TIPO_RECORDATORIO in await _tipos_avisados(conexion, cerca)
    assert TIPO_VENCIMIENTO in await _tipos_avisados(conexion, pasado)


@pytest.mark.asyncio
async def test_dos_barridos_no_avisan_dos_veces(conexion, agencia):
    """Lo que hace que un barrido periódico sea utilizable.

    Sin esto, cada pasada volvería a avisar de lo mismo y en un día el líder
    tendría veinticuatro avisos del mismo equipo. La garantía va en el `WHERE`
    del propio SELECT —un `NOT EXISTS` contra `notificacion`— y no en un `if`
    previo, para que dos barridos solapados tampoco puedan colarse.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    persona = equipo.personas[0]
    linea = await _prestamo_que_vence_en(conexion, agencia, equipo, persona, -1)

    await PP.barrer(conexion)
    primeros = await _tipos_avisados(conexion, linea)
    await PP.barrer(conexion)
    segundos = await _tipos_avisados(conexion, linea)

    assert primeros == segundos == {TIPO_VENCIMIENTO}
    total = await conexion.fetchval(
        f"SELECT COUNT(*) FROM {ESQUEMA}.notificacion WHERE solicitud_detalle_uuid = $1",
        linea,
    )
    assert total == 1, f"el segundo barrido repitió el aviso ({total} filas)"


@pytest.mark.asyncio
async def test_una_asignacion_permanente_nunca_vence(conexion, agencia):
    """No tiene «hasta cuándo», así que avisar de su vencimiento sería inventar.

    HONESTIDAD SOBRE LO QUE ESTA PRUEBA DEMUESTRA: pasa por dos motivos a la
    vez, y solo uno es del planificador. La vista ya devuelve NULL en la fecha
    prevista cuando la línea es permanente, y el barrido exige que no sea nula.
    Quitar del planificador su propia condición `tipo_asignacion <> permanente`
    NO hace fallar esta prueba — lo comprobé por mutación.

    Se deja escrita igual porque el caso de negocio importa y alguien tiene que
    vigilarlo; pero quien la lea debe saber que hoy la protege la vista, no el
    barrido.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, equipo.personas[0], "entregada"
    )
    await conexion.execute(
        f"""
        UPDATE {ESQUEMA}.solicitud_detalle
        SET fecha_entrega = NOW() - INTERVAL '90 days',
            tipo_asignacion = 'permanente'
        WHERE uuid = $1
        """,
        linea.linea_uuid,
    )

    await PP.barrer(conexion)

    assert await _tipos_avisados(conexion, linea.linea_uuid) == set(), (
        "avisó del vencimiento de algo que no vence"
    )


@pytest.mark.asyncio
async def test_lo_ya_devuelto_no_genera_avisos(conexion, agencia):
    """Un equipo que volvió a bodega no tiene plazo que recordar.

    Se comprueba por el estado y no solo por la fecha de devolución real:
    `devuelta` sale de la lista de estados que el barrido mira, y ese filtro es
    el que evita perseguir a alguien por algo que ya entregó.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    linea = await _prestamo_que_vence_en(
        conexion, agencia, equipo, equipo.personas[0], -5
    )
    await conexion.execute(
        f"UPDATE {ESQUEMA}.solicitud_detalle SET estado_uuid = $2 WHERE uuid = $1",
        linea,
        await F.uuid_estado_solicitud(conexion, "devuelta"),
    )

    await PP.barrer(conexion)

    assert await _tipos_avisados(conexion, linea) == set(), (
        "persiguió a alguien por un equipo que ya devolvió"
    )
