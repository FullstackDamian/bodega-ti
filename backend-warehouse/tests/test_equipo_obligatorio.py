"""Cuentas y equipos: un líder dirige al menos uno y un miembro está en uno.

Cubre las dos mitades: que la cuenta y su equipo se guarden juntos o no se
guarden, y que después ningún cambio de rol, agencia o equipo deje a nadie —ni
a sus artículos— en un sitio imposible.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.api.v1.endpoints import asignacion as EP
from app.core.catalogo import ROLES_TODOS, rol_permitido
from app.core.config import settings
from app.core.exceptions import (
    AppError,
    CorreoIntegranteDuplicadoError,
    CuadrillaNoAdmiteGenteError,
    EquipoRequeridoError,
    LiderConCuadrillasError,
    PersonaConEquiposError,
    UsuarioNoHabilitableError,
)
from app.repositories.asignacion_repository import CuadrillaRepository, PersonaRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.asignacion import DesvincularPersonaRequest, LiderCreate, PersonaCreate
from app.schemas.solicitud import SolicitudCreate
from app.schemas.usuario import UsuarioCreate, UsuarioUpdate
from app.services import solicitud_service, usuario_service
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA


async def _alta(conexion, agencia, rol, correo=None, **equipo):
    return await usuario_service.crear_usuario(
        conexion,
        UsuarioCreate(
            nombre="Cuenta Nueva",
            correo=correo or f"{F.sufijo()}@example.com",
            password="ClaveDePrueba2026",
            rol_uuid=await F.uuid_rol(conexion, rol),
            agencia_uuid=agencia,
            **equipo,
        ),
    )


async def _editar(conexion, cuenta, rol=None, **cambios):
    datos = {
        "nombre": cuenta.nombre,
        "correo": cuenta.correo,
        "rol_uuid": await F.uuid_rol(conexion, rol) if rol else cuenta.rol_uuid,
        "agencia_uuid": cuenta.agencia_uuid,
        "activo": cuenta.activo,
    }
    return await usuario_service.actualizar_usuario(
        conexion, cuenta.uuid, UsuarioUpdate(**{**datos, **cambios})
    )


async def _ficha(conexion, cuenta):
    return await PersonaRepository(conexion).obtener_por_usuario(cuenta.uuid)


# --------------------------------------------------------------------------
# Los roles
# --------------------------------------------------------------------------


async def test_el_catalogo_tiene_exactamente_los_cuatro_roles(conexion, savepoint):
    filas = await conexion.fetch(f"SELECT codigo FROM {ESQUEMA}.rol")
    assert {f["codigo"] for f in filas} == set(ROLES_TODOS)
    async with savepoint():
        with pytest.raises(asyncpg.CheckViolationError):
            await conexion.execute(
                f"INSERT INTO {ESQUEMA}.rol (nombre, codigo) VALUES ('Otro', 'otro')"
            )


def test_un_rol_desconocido_no_entra_a_nada():
    assert all(rol_permitido(r, ROLES_TODOS) for r in ROLES_TODOS)
    assert not rol_permitido("colaborador", ROLES_TODOS)
    assert not rol_permitido(None, ROLES_TODOS)


# --------------------------------------------------------------------------
# El alta
# --------------------------------------------------------------------------


@pytest.mark.parametrize("rol", ["team_leader", "team_member"])
async def test_sin_equipo_no_se_crea_la_cuenta(conexion, agencia, rol):
    correo = f"{F.sufijo()}@example.com"
    with pytest.raises(EquipoRequeridoError):
        await _alta(conexion, agencia, rol, correo)
    assert await UsuarioRepository(conexion).obtener_por_correo(correo) is None


async def test_un_lider_nace_dirigiendo_su_equipo(conexion, agencia):
    cuenta = await _alta(conexion, agencia, "team_leader", cuadrilla_nombre="  Norte  ")
    assert cuenta.lider_uuid
    equipos = await CuadrillaRepository(conexion).listar(lider_uuid=cuenta.lider_uuid)
    assert [c.nombre for c in equipos] == ["Norte"]


async def test_un_miembro_nace_dentro_de_un_equipo(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia)
    cuenta = await _alta(
        conexion, agencia, "team_member", cuadrilla_uuid=equipo.cuadrilla_uuid
    )
    assert cuenta.cuadrilla_uuid == equipo.cuadrilla_uuid
    ficha = await _ficha(conexion, cuenta)
    assert (ficha.nombre, ficha.correo) == (cuenta.nombre, cuenta.correo)


async def test_un_equipo_que_no_sirve_tampoco_deja_la_cuenta(
    conexion, agencia, otra_agencia
):
    """La cuenta se inserta antes que el equipo: aquí se ve que se deshace."""
    archivado = await F.montar_equipo(conexion, agencia, cuadrilla_activa=False)
    casos = [(archivado.cuadrilla_uuid, CuadrillaNoAdmiteGenteError)]
    if otra_agencia:
        ajeno = await F.montar_equipo(conexion, otra_agencia)
        casos.append((ajeno.cuadrilla_uuid, EquipoRequeridoError))
    for cuadrilla, error in casos:
        correo = f"{F.sufijo()}@example.com"
        with pytest.raises(error):
            await _alta(conexion, agencia, "team_member", correo, cuadrilla_uuid=cuadrilla)
        assert await UsuarioRepository(conexion).obtener_por_correo(correo) is None


async def test_un_bodeguero_no_lleva_equipo(conexion, agencia):
    with pytest.raises(EquipoRequeridoError):
        await _alta(conexion, agencia, "bodeguero", cuadrilla_nombre="Norte")


async def test_la_cuenta_se_une_a_la_ficha_que_ya_tenia(conexion, agencia):
    """Ya era integrante sin cuenta: es la misma persona, con sus artículos."""
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    otro = await F.montar_equipo(conexion, agencia)
    correo = f"{F.sufijo()}@example.com"
    await conexion.execute(
        f"UPDATE {ESQUEMA}.persona SET correo = $2 WHERE uuid = $1",
        equipo.personas[0],
        correo.upper(),
    )
    with pytest.raises(EquipoRequeridoError):
        await _alta(
            conexion, agencia, "team_member", correo, cuadrilla_uuid=otro.cuadrilla_uuid
        )
    cuenta = await _alta(
        conexion, agencia, "team_member", correo, cuadrilla_uuid=equipo.cuadrilla_uuid
    )
    assert (await _ficha(conexion, cuenta)).uuid == equipo.personas[0]


# --------------------------------------------------------------------------
# Los cambios de rol
# --------------------------------------------------------------------------


async def test_un_lider_activo_no_pasa_a_miembro(conexion, agencia):
    lider = await _alta(conexion, agencia, "team_leader", cuadrilla_nombre="Norte")
    destino = await F.montar_equipo(conexion, agencia)
    with pytest.raises(LiderConCuadrillasError):
        await _editar(
            conexion, lider, "team_member", cuadrilla_uuid=destino.cuadrilla_uuid
        )


async def test_un_miembro_no_se_habilita_como_lider_sin_cambiarle_el_rol(
    conexion, agencia, sesion_admin
):
    miembro = await F.crear_usuario(conexion, agencia, rol="team_member")
    with pytest.raises(UsuarioNoHabilitableError):
        await EP.crear_lider(
            LiderCreate(usuario_uuid=miembro, cuadrilla_nombre="Norte"),
            conexion,
            sesion_admin,
        )


async def test_ascender_a_lider_pide_equipo_y_deja_el_anterior(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia)
    cuenta = await _alta(
        conexion, agencia, "team_member", cuadrilla_uuid=equipo.cuadrilla_uuid
    )
    with pytest.raises(AppError):
        await _editar(conexion, cuenta, "team_leader")
    assert (await _ficha(conexion, cuenta)).activo, "el intento fallido se deshizo"

    ahora = await _editar(conexion, cuenta, "team_leader", cuadrilla_nombre="Sur")
    assert ahora.lider_uuid and ahora.cuadrilla_uuid is None
    ficha = await _ficha(conexion, cuenta)
    assert not ficha.activo
    # Y su ficha vieja no se puede encender por el otro lado.
    assert not await PersonaRepository(conexion).reactivar(ficha.uuid)


async def test_un_miembro_con_articulos_no_cambia_de_rol(conexion, agencia):
    equipo = await F.montar_equipo(conexion, agencia)
    cuenta = await _alta(
        conexion, agencia, "team_member", cuadrilla_uuid=equipo.cuadrilla_uuid
    )
    ficha = await _ficha(conexion, cuenta)
    await F.crear_linea(conexion, agencia, equipo.usuario_uuid, ficha.uuid)
    with pytest.raises(PersonaConEquiposError):
        await _editar(conexion, cuenta, "bodeguero")


async def test_una_cuenta_antigua_sin_equipo_lo_recibe_al_editarla(conexion, agencia):
    """Las que existían antes de esta regla: hay salida desde la misma pantalla."""
    equipo = await F.montar_equipo(conexion, agencia)
    repo = UsuarioRepository(conexion)
    miembro = await repo.obtener_respuesta_por_uuid(
        await F.crear_usuario(conexion, agencia, rol="team_member")
    )
    lider = await repo.obtener_respuesta_por_uuid(await F.crear_usuario(conexion, agencia))
    # El correo de la fábrica usa un dominio que el esquema de edición rechaza.
    c1, c2 = f"{F.sufijo()}@example.com", f"{F.sufijo()}@example.com"
    with pytest.raises(EquipoRequeridoError):
        await _editar(conexion, miembro, correo=c1)
    ok = await _editar(conexion, miembro, correo=c1, cuadrilla_uuid=equipo.cuadrilla_uuid)
    assert ok.cuadrilla_uuid == equipo.cuadrilla_uuid
    ok = await _editar(conexion, lider, correo=c2, cuadrilla_nombre="Oeste")
    assert ok.lider_uuid


async def test_la_ficha_sigue_el_nombre_y_el_correo_de_la_cuenta(
    conexion, agencia, sesion_admin
):
    equipo = await F.montar_equipo(conexion, agencia)
    cuenta = await _alta(
        conexion, agencia, "team_member", cuadrilla_uuid=equipo.cuadrilla_uuid
    )
    await _editar(conexion, cuenta, nombre="Otro Nombre")
    ficha = await _ficha(conexion, cuenta)
    assert ficha.nombre == "Otro Nombre"
    with pytest.raises(EP.PersonaConCuentaError):
        await EP.actualizar_persona(
            ficha.uuid,
            PersonaCreate(
                cuadrilla_uuid=equipo.cuadrilla_uuid, nombre="Distinto", correo=ficha.correo
            ),
            conexion,
            sesion_admin,
        )


# --------------------------------------------------------------------------
# Los artículos no salen de su agencia
# --------------------------------------------------------------------------


async def test_con_articulos_no_se_cambia_a_un_equipo_de_otra_agencia(
    conexion, agencia, otra_agencia, sesion_admin
):
    if not otra_agencia:
        pytest.skip("la base solo tiene una agencia")
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    vecino = await F.montar_equipo(conexion, agencia)
    lejano = await F.montar_equipo(conexion, otra_agencia)
    persona = origen.personas[0]
    await F.crear_linea(conexion, agencia, origen.usuario_uuid, persona)

    async def mover(a):
        return await EP.actualizar_persona(
            persona,
            PersonaCreate(cuadrilla_uuid=a.cuadrilla_uuid, nombre="Pepa"),
            conexion,
            sesion_admin,
        )

    with pytest.raises(PersonaConEquiposError) as caso:
        await mover(lejano)
    assert "cambiar de agencia" in str(caso.value.detail)
    # Dentro de la misma agencia sí: los artículos siguen en su bodega.
    assert (await mover(vecino)).cuadrilla_uuid == vecino.cuadrilla_uuid

    rechazada = await F.uuid_estado_solicitud(conexion, "rechazada")
    await conexion.execute(
        f"UPDATE {ESQUEMA}.solicitud_detalle SET estado_uuid = $2 "
        f"WHERE persona_uuid = $1",
        persona,
        rechazada,
    )
    assert (await mover(lejano)).cuadrilla_uuid == lejano.cuadrilla_uuid


async def test_al_desvincular_los_articulos_no_van_a_otra_agencia(
    conexion, agencia, otra_agencia, sesion_admin
):
    if not otra_agencia:
        pytest.skip("la base solo tiene una agencia")
    origen = await F.montar_equipo(conexion, agencia, integrantes=1)
    lejano = await F.montar_equipo(conexion, otra_agencia, integrantes=1)
    with pytest.raises(EP.DestinoEquiposInvalidoError) as caso:
        await EP.desvincular_persona(
            origen.personas[0],
            DesvincularPersonaRequest(
                destino_equipos="reasignar", persona_receptora_uuid=lejano.personas[0]
            ),
            conexion,
            sesion_admin,
        )
    assert "otra agencia" in str(caso.value.detail)


# --------------------------------------------------------------------------
# Lo demás
# --------------------------------------------------------------------------


async def test_un_correo_esta_en_un_solo_equipo_a_la_vez(conexion, agencia, savepoint):
    uno = await F.montar_equipo(conexion, agencia)
    dos = await F.montar_equipo(conexion, agencia)
    repo = PersonaRepository(conexion)
    correo = f"{F.sufijo()}@example.com"
    primera = await repo.crear(uno.cuadrilla_uuid, "Pepa", None, correo, None)
    async with savepoint():
        with pytest.raises(CorreoIntegranteDuplicadoError):
            await repo.crear(dos.cuadrilla_uuid, "Pepa", None, correo.upper(), None)
    # Si ya no está en el primero, puede entrar en el segundo.
    await repo.desactivar(primera.uuid)
    assert await repo.crear(dos.cuadrilla_uuid, "Pepa", None, correo, None)


async def test_un_lider_sin_equipos_no_puede_pedir(conexion, agencia):
    """Le traspasaron el último. Sigue siendo líder, pero no tiene para quién."""
    equipo = await F.montar_equipo(conexion, agencia)
    relevo = await F.montar_equipo(conexion, agencia)
    articulo = await F.algun_articulo(conexion, agencia)
    await CuadrillaRepository(conexion).traspasar(equipo.cuadrilla_uuid, relevo.lider_uuid)
    with pytest.raises(solicitud_service.LiderSinEquipoError):
        await solicitud_service.crear_solicitud(
            conexion,
            SolicitudCreate(
                fecha_necesaria="2030-01-10",
                motivo="prueba",
                articulos=[{"articulo_uuid": articulo, "tipo_asignacion": "por_tiempo"}],
            ),
            await F.sesion_de(conexion, equipo.usuario_uuid),
        )
