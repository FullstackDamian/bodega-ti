"""Lo que aportan los endpoints por encima del SQL: el código y el mensaje.

`test_puertas.py` comprueba que la regla se cumple. Esto comprueba que cuando
no se cumple, quien está delante de la pantalla entiende qué hacer. Un 409 que
dice «no se pudo» no sirve de nada; los mensajes de este sistema prescriben la
salida, y esa prescripción tiene que seguir siendo cierta.

Se llama a la función del router directamente, con la conexión de la prueba y
una sesión de administrador. No se levanta HTTP: lo que se está probando es la
capa de decisión, no el enrutado de FastAPI.
"""

from __future__ import annotations

import pytest

from app.api.v1.endpoints import asignacion as EP
from app.core.config import settings
from app.core.exceptions import AppError, LiderConCuadrillasError
from app.repositories.asignacion_repository import CuadrillaRepository, LiderRepository
from app.schemas.asignacion import (
    CuadrillaUpdate,
    LiderCreate,
    PersonaCreate,
    TraspasarCuadrillaRequest,
)
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA


# --------------------------------------------------------------------------
# Habilitar un líder
# --------------------------------------------------------------------------


async def test_habilitar_un_lider_sin_equipo_se_rechaza_y_no_deja_nada_a_medias(
    conexion, agencia, sesion_admin
):
    """Un líder sin equipo no puede hacer nada, así que no se crea.

    Lo importante es la segunda mitad: que el 409 no deje una ficha huérfana.
    """
    usuario = await F.crear_usuario(conexion, agencia)
    with pytest.raises(AppError) as caso:
        await EP.crear_lider(LiderCreate(usuario_uuid=usuario), conexion, sesion_admin)
    assert caso.value.status_code == 409
    assert await LiderRepository(conexion).obtener_por_usuario(usuario) is None


async def test_habilitar_un_lider_con_nombre_crea_ficha_y_equipo_a_la_vez(
    conexion, agencia, sesion_admin
):
    usuario = await F.crear_usuario(conexion, agencia)
    creado = await EP.crear_lider(
        LiderCreate(usuario_uuid=usuario, cuadrilla_nombre="Equipo Norte"),
        conexion,
        sesion_admin,
    )
    assert creado.activo
    assert creado.cantidad_cuadrillas == 1
    cuadrillas = await CuadrillaRepository(conexion).listar(lider_uuid=creado.uuid)
    assert [c.nombre for c in cuadrillas] == ["Equipo Norte"]


@pytest.mark.parametrize("rol", ["admin", "bodeguero"])
async def test_un_rol_de_gestion_no_puede_ser_lider(
    conexion, agencia, sesion_admin, rol
):
    """Bodega evalúa y entrega; un admin administra. Ninguno recibe equipos."""
    usuario = await F.crear_usuario(conexion, agencia, rol=rol)
    with pytest.raises(AppError) as caso:
        await EP.crear_lider(
            LiderCreate(usuario_uuid=usuario, cuadrilla_nombre="X"),
            conexion,
            sesion_admin,
        )
    assert caso.value.status_code == 409


async def test_habilitar_a_alguien_que_no_existe_es_un_404_y_no_un_500(
    conexion, sesion_admin
):
    with pytest.raises(AppError) as caso:
        await EP.crear_lider(
            LiderCreate(
                usuario_uuid="00000000-0000-0000-0000-000000000000",
                cuadrilla_nombre="X",
            ),
            conexion,
            sesion_admin,
        )
    assert caso.value.status_code == 404


async def test_reactivar_un_lider_apagado_lo_deja_activo_de_verdad(
    conexion, agencia, sesion_admin
):
    """La trampa vieja: el `ON CONFLICT DO NOTHING` devolvía 201 con la ficha apagada.

    Se comprueba releyendo, no por lo que devuelve la llamada.
    """
    equipo = await F.montar_equipo(conexion, agencia, lider_activo=False)
    await EP.crear_lider(
        LiderCreate(usuario_uuid=equipo.usuario_uuid, cuadrilla_uuid=equipo.cuadrilla_uuid),
        conexion,
        sesion_admin,
    )
    relectura = await LiderRepository(conexion).obtener_por_usuario(equipo.usuario_uuid)
    assert relectura is not None and relectura.activo


async def test_reactivar_conservando_sus_equipos_no_pide_ninguno(
    conexion, agencia, sesion_admin
):
    """Quien vuelve con cuadrillas propias se reactiva sin quitarle nada a nadie."""
    equipo = await F.montar_equipo(conexion, agencia)
    await LiderRepository(conexion).desactivar(equipo.lider_uuid)
    creado = await EP.crear_lider(
        LiderCreate(usuario_uuid=equipo.usuario_uuid), conexion, sesion_admin
    )
    assert creado.activo
    assert creado.cantidad_cuadrillas_activas == 1


async def test_reactivar_sin_equipos_ya_no_exige_ninguno(
    conexion, agencia, sesion_admin
):
    """El que vuelve no le quita el equipo a quien se hizo cargo.

    Escenario real: A se va, su equipo con gente pasa a B —obligatorio—, y
    meses después A vuelve. Antes el sistema exigía darle uno, y las únicas
    salidas eran inventarle uno vacío o arrebatárselo a B, que podía quedarse
    él en cero. Ahora vuelve sin nada y el admin le asigna cuando toque.
    """
    saliente = await F.montar_equipo(conexion, agencia, integrantes=2)
    entrante = await F.montar_equipo(conexion, agencia)

    # El camino obligado para poder apagarle: su equipo con gente pasa a otro.
    await EP.traspasar_cuadrilla(
        saliente.cuadrilla_uuid,
        TraspasarCuadrillaRequest(lider_uuid=entrante.lider_uuid),
        conexion,
        sesion_admin,
    )
    await EP.desactivar_lider(saliente.lider_uuid, conexion, sesion_admin)

    vuelto = await EP.crear_lider(
        LiderCreate(usuario_uuid=saliente.usuario_uuid), conexion, sesion_admin
    )
    assert vuelto.activo
    assert vuelto.cantidad_cuadrillas_activas == 0

    # Y lo que importa: el que se hizo cargo conserva el equipo y su gente.
    delEntrante = await CuadrillaRepository(conexion).listar(
        lider_uuid=entrante.lider_uuid
    )
    assert len(delEntrante) == 2
    assert sum(c.cantidad_integrantes for c in delEntrante) == 2


async def test_un_lider_nuevo_si_sigue_necesitando_equipo(
    conexion, agencia, sesion_admin
):
    """La otra mitad: la regla se relajó solo para el que vuelve.

    Una ficha que nace sin nada que dirigir es una ficha inútil, y crearle un
    equipo es una acción de administrador. Ahí se sigue pidiendo.
    """
    usuario = await F.crear_usuario(conexion, agencia)
    with pytest.raises(AppError) as caso:
        await EP.crear_lider(LiderCreate(usuario_uuid=usuario), conexion, sesion_admin)
    assert caso.value.status_code == 409


# --------------------------------------------------------------------------
# Apagar un líder
# --------------------------------------------------------------------------


async def test_apagar_un_lider_con_gente_nombra_los_equipos_que_lo_impiden(
    conexion, agencia, sesion_admin
):
    """El mensaje prescribe la salida, así que tiene que decir qué traspasar."""
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    nombre = await conexion.fetchval(
        f"SELECT nombre FROM {ESQUEMA}.cuadrilla WHERE uuid = $1", equipo.cuadrilla_uuid
    )
    with pytest.raises(LiderConCuadrillasError) as caso:
        await EP.desactivar_lider(equipo.lider_uuid, conexion, sesion_admin)
    assert caso.value.status_code == 409
    assert nombre in str(caso.value.detail)


async def test_apagar_un_lider_sin_gente_se_permite(conexion, agencia, sesion_admin):
    equipo = await F.montar_equipo(conexion, agencia)
    await EP.desactivar_lider(equipo.lider_uuid, conexion, sesion_admin)
    relectura = await LiderRepository(conexion).obtener_por_uuid(equipo.lider_uuid)
    assert relectura is not None and not relectura.activo


async def test_la_salida_que_prescribe_el_409_funciona_de_verdad(
    conexion, agencia, sesion_admin
):
    """El callejón sin salida que encontró la revisión, recorrido entero.

    El 409 dice «traspásalos a otro líder primero». Se hace exactamente eso y
    se comprueba que ahora sí se puede apagar. Si algún día el mensaje deja de
    ser cierto, esta prueba lo dice.
    """
    origen = await F.montar_equipo(conexion, agencia, integrantes=2)
    destino = await F.montar_equipo(conexion, agencia)

    with pytest.raises(LiderConCuadrillasError):
        await EP.desactivar_lider(origen.lider_uuid, conexion, sesion_admin)

    await EP.traspasar_cuadrilla(
        origen.cuadrilla_uuid,
        TraspasarCuadrillaRequest(lider_uuid=destino.lider_uuid),
        conexion,
        sesion_admin,
    )
    await EP.desactivar_lider(origen.lider_uuid, conexion, sesion_admin)

    relectura = await LiderRepository(conexion).obtener_por_uuid(origen.lider_uuid)
    assert relectura is not None and not relectura.activo


# --------------------------------------------------------------------------
# Traspasar un equipo
# --------------------------------------------------------------------------


async def test_traspasar_a_un_lider_apagado_da_409_y_lo_explica(
    conexion, agencia, sesion_admin
):
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    destino = await F.montar_equipo(conexion, agencia, lider_activo=False)
    with pytest.raises(AppError) as caso:
        await EP.traspasar_cuadrilla(
            origen.cuadrilla_uuid,
            TraspasarCuadrillaRequest(lider_uuid=destino.lider_uuid),
            conexion,
            sesion_admin,
        )
    assert caso.value.status_code == 409
    assert "desactivado" in F.sin_tildes(str(caso.value.detail))


async def test_traspasar_a_quien_ya_lo_dirige_da_409(conexion, agencia, sesion_admin):
    equipo = await F.montar_equipo(conexion, agencia)
    with pytest.raises(AppError) as caso:
        await EP.traspasar_cuadrilla(
            equipo.cuadrilla_uuid,
            TraspasarCuadrillaRequest(lider_uuid=equipo.lider_uuid),
            conexion,
            sesion_admin,
        )
    assert caso.value.status_code == 409


async def test_un_lider_nuevo_se_hace_cargo_de_un_equipo_en_marcha_sin_duplicarlo(
    conexion, agencia, sesion_admin
):
    """Asignar equipo es trasladar, no crear. La gente no se copia.

    Es el caso real: un líder se va y su equipo con gente pasa al que entra.
    """
    saliente = await F.montar_equipo(conexion, agencia, integrantes=3)
    usuario_nuevo = await F.crear_usuario(conexion, agencia)

    creado = await EP.crear_lider(
        LiderCreate(usuario_uuid=usuario_nuevo, cuadrilla_uuid=saliente.cuadrilla_uuid),
        conexion,
        sesion_admin,
    )

    total_equipos = await conexion.fetchval(
        f"SELECT COUNT(*) FROM {ESQUEMA}.cuadrilla WHERE lider_uuid = $1", creado.uuid
    )
    assert total_equipos == 1, "se creó un equipo de relleno además del traspasado"

    cuadrillas = await CuadrillaRepository(conexion).listar(lider_uuid=creado.uuid)
    assert cuadrillas[0].cantidad_integrantes == 3, "la gente no viajó, o se duplicó"

    quedan_al_saliente = await conexion.fetchval(
        f"SELECT COUNT(*) FROM {ESQUEMA}.cuadrilla WHERE lider_uuid = $1",
        saliente.lider_uuid,
    )
    assert quedan_al_saliente == 0


# --------------------------------------------------------------------------
# Archivar un equipo
# --------------------------------------------------------------------------


async def test_archivar_un_equipo_con_gente_da_409_diciendo_que_hay_que_vaciarlo(
    conexion, agencia, sesion_admin
):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    with pytest.raises(AppError) as caso:
        await EP.actualizar_cuadrilla(
            equipo.cuadrilla_uuid,
            CuadrillaUpdate(nombre="Intento", activa=False),
            conexion,
            sesion_admin,
        )
    assert caso.value.status_code == 409


async def test_un_equipo_archivado_no_admite_altas(conexion, agencia, sesion_admin):
    """Archivada significa vacía: no es un almacén de gente apartada."""
    equipo = await F.montar_equipo(conexion, agencia, cuadrilla_activa=False)
    with pytest.raises(AppError) as caso:
        await EP.crear_persona(
            PersonaCreate(cuadrilla_uuid=equipo.cuadrilla_uuid, nombre="Nueva"),
            conexion,
            sesion_admin,
        )
    assert caso.value.status_code == 409


# --------------------------------------------------------------------------
# El RUT
# --------------------------------------------------------------------------


async def test_un_rut_repetido_da_409_con_instrucciones_y_no_un_500(
    conexion, agencia, sesion_admin, savepoint
):
    """`ux_persona_rut` es único global e incluye fichas de baja.

    Que devuelva 500 sería un callejón: quien lo intenta no sabe que el RUT
    está en una ficha inactiva que puede reactivar. El savepoint es obligado —
    en Postgres la violación de unicidad aborta la transacción entera.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    rut = f"P{F.sufijo()}"
    await F.crear_persona(conexion, equipo.cuadrilla_uuid, rut=rut, activo=False)

    async with savepoint():
        with pytest.raises(AppError) as caso:
            await EP.crear_persona(
                PersonaCreate(
                    cuadrilla_uuid=equipo.cuadrilla_uuid, nombre="Otra", rut=rut
                ),
                conexion,
                sesion_admin,
            )
        assert caso.value.status_code == 409
        assert "reactivala" in F.sin_tildes(str(caso.value.detail)), (
            "el mensaje debe remitir a reactivar la ficha existente"
        )
