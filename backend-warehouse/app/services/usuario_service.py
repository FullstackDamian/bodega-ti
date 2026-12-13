"""Service de usuario: alta y edición de cuentas, con su equipo.

Todo usuario requiere agencia. Y los dos roles que trabajan en un equipo no
existen sin él: un Team Leader nace dirigiendo uno y un Team Member nace dentro
de uno. La cuenta y el equipo se guardan en la misma transacción: si el equipo
no sirve, no queda una cuenta que entra pero no puede hacer nada.

Un miembro se une al equipo con su ficha de integrante (`persona`), la misma que
usan quienes no tienen cuenta. Así todo lo demás —entregas, traspasos, bajas—
funciona igual para los dos.
"""

import asyncpg

from app.core.catalogo import CODIGO_TEAM_LEADER, CODIGO_TEAM_MEMBER, CODIGOS_BODEGA
from app.core.exceptions import (
    AppError,
    CorreoDuplicadoError,
    CuadrillaNoAdmiteGenteError,
    EquipoRequeridoError,
    LiderConCuadrillasError,
    PersonaConEquiposError,
    RecursoNoEncontradoError,
)
from app.core.security import hash_password
from app.core.tenant import agencia_lectura_efectiva, assert_agencia_propia
from app.repositories.asignacion_repository import (
    CuadrillaRepository,
    PersonaRepository,
)
from app.repositories.rol_repository import RolRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.asignacion import LiderCreate
from app.schemas.rol import RolResponse
from app.schemas.usuario import (
    UsuarioCreate,
    UsuarioEnSesion,
    UsuarioResponse,
    UsuarioUpdate,
)
from app.services import lider_service


class ReglaDeRolInvalidaError(AppError):
    status_code = 422
    code = "REGLA_ROL_INVALIDA"


async def _validar_reglas_usuario(
    conn: asyncpg.Connection,
    rol_uuid: str,
    agencia_uuid: str | None,
) -> RolResponse:
    rol = await RolRepository(conn).obtener_por_uuid(rol_uuid)
    if rol is None:
        raise ReglaDeRolInvalidaError("El rol indicado no existe.")
    if agencia_uuid is None:
        raise ReglaDeRolInvalidaError("Todo usuario requiere una agencia asignada.")
    return rol


async def listar_visibles(
    conn: asyncpg.Connection,
    usuario: UsuarioEnSesion,
    agencia_uuid: str | None = None,
) -> list[UsuarioResponse]:
    repo = UsuarioRepository(conn)
    return await repo.listar(agencia_uuid=agencia_lectura_efectiva(usuario, agencia_uuid))


async def obtener_visible(
    conn: asyncpg.Connection,
    usuario: UsuarioEnSesion,
    usuario_uuid: str,
) -> UsuarioResponse:
    encontrado = await UsuarioRepository(conn).obtener_respuesta_por_uuid(usuario_uuid)
    if encontrado is None:
        raise RecursoNoEncontradoError(f"No existe usuario con uuid {usuario_uuid}")
    assert_agencia_propia(usuario, encontrado.agencia_uuid)
    return encontrado


def _exigir_equipo_coherente(
    rol: RolResponse, payload: UsuarioCreate | UsuarioUpdate
) -> str | None:
    """Que el equipo indicado tenga sentido para ese rol.

    Devuelve el nombre del equipo nuevo, ya limpio, o None si no se pide uno.
    """
    nombre = (payload.cuadrilla_nombre or "").strip() or None
    if rol.codigo in CODIGOS_BODEGA and (nombre or payload.cuadrilla_uuid):
        raise EquipoRequeridoError(f"Un {rol.nombre} no pertenece a ningún equipo.")
    if rol.codigo == CODIGO_TEAM_MEMBER and nombre:
        raise EquipoRequeridoError(
            "Un Team Member entra en un equipo que ya existe: elige cuál."
        )
    if nombre and payload.cuadrilla_uuid:
        raise EquipoRequeridoError(
            "Elige una de las dos: crear un equipo nuevo o asignar uno existente."
        )
    return nombre


async def _poner_en_equipo(
    conn: asyncpg.Connection, cuenta: UsuarioResponse, cuadrilla_uuid: str
) -> None:
    """Deja a un miembro en ese equipo: crea su ficha, la une o la mueve."""
    cuadrilla = await CuadrillaRepository(conn).obtener_por_uuid(cuadrilla_uuid)
    if cuadrilla is None:
        raise RecursoNoEncontradoError(f"No existe equipo con uuid {cuadrilla_uuid}")
    if cuadrilla.agencia_uuid != cuenta.agencia_uuid:
        raise EquipoRequeridoError(
            f"«{cuadrilla.nombre}» es de otra agencia. Elige un equipo de la suya."
        )

    repo = PersonaRepository(conn)
    ficha = await repo.obtener_por_usuario(cuenta.uuid)
    if ficha is None:
        # Puede que ya fuera integrante sin cuenta. Es la misma persona: se une
        # su ficha, con los artículos que tenga, en vez de duplicarla.
        existente = await repo.obtener_sin_cuenta_por_correo(cuenta.correo)
        if existente is not None:
            if existente.cuadrilla_uuid != cuadrilla_uuid:
                raise EquipoRequeridoError(
                    "Ya hay un integrante con ese correo en "
                    f"«{existente.cuadrilla_nombre}». Elige ese equipo para unirle "
                    "la cuenta; después podrás cambiarlo."
                )
            await repo.vincular_cuenta(existente.uuid, cuenta.uuid)
            await repo.copiar_datos_de_cuenta(cuenta.uuid, cuenta.nombre, cuenta.correo)
            return
        creada = await repo.crear(
            cuadrilla_uuid, cuenta.nombre, None, cuenta.correo, None, cuenta.uuid
        )
        if creada is None:
            _, motivo = await repo.cuadrilla_admite_gente(cuadrilla_uuid)
            raise CuadrillaNoAdmiteGenteError(motivo)
        return

    movida = await repo.actualizar(
        ficha.uuid, cuadrilla_uuid, cuenta.nombre, ficha.rut, cuenta.correo, ficha.cargo
    )
    if movida is None or (not ficha.activo and not await repo.reactivar(ficha.uuid)):
        admite, motivo = await repo.cuadrilla_admite_gente(cuadrilla_uuid)
        if not admite:
            raise CuadrillaNoAdmiteGenteError(motivo)
        raise PersonaConEquiposError(
            repo.mensaje_traslado(
                cuenta.nombre, await repo.articulos_abiertos(ficha.uuid)
            )
        )


async def _sacar_del_equipo(conn: asyncpg.Connection, cuenta: UsuarioResponse) -> None:
    """Deja de ser miembro. Solo con las manos vacías."""
    repo = PersonaRepository(conn)
    ficha = await repo.obtener_por_usuario(cuenta.uuid)
    if ficha is None or not ficha.activo:
        return
    abiertos = await repo.articulos_abiertos(ficha.uuid)
    if abiertos or not await repo.desactivar(ficha.uuid):
        raise PersonaConEquiposError(
            f"{cuenta.nombre} tiene artículos sin cerrar: {', '.join(abiertos)}. "
            "Resuélvelos antes de cambiarle el rol."
        )


async def crear_usuario(conn: asyncpg.Connection, payload: UsuarioCreate) -> UsuarioResponse:
    rol = await _validar_reglas_usuario(conn, payload.rol_uuid, payload.agencia_uuid)
    nombre_equipo = _exigir_equipo_coherente(rol, payload)
    if rol.codigo == CODIGO_TEAM_LEADER and not (nombre_equipo or payload.cuadrilla_uuid):
        raise EquipoRequeridoError(
            "Un Team Leader necesita un equipo: crea uno o asígnale uno existente."
        )
    if rol.codigo == CODIGO_TEAM_MEMBER and not payload.cuadrilla_uuid:
        raise EquipoRequeridoError("Un Team Member necesita un equipo: elige cuál.")

    password_hash = await hash_password(payload.password)

    async with conn.transaction():
        repo = UsuarioRepository(conn)
        creado = await repo.crear(
            nombre=payload.nombre,
            correo=payload.correo,
            password_hash=password_hash,
            rol_uuid=payload.rol_uuid,
            agencia_uuid=payload.agencia_uuid,
        )
        if rol.codigo == CODIGO_TEAM_LEADER:
            await lider_service.habilitar_lider(
                conn,
                LiderCreate(
                    usuario_uuid=creado.uuid,
                    cuadrilla_nombre=nombre_equipo,
                    cuadrilla_uuid=payload.cuadrilla_uuid,
                ),
            )
        elif payload.cuadrilla_uuid:
            await _poner_en_equipo(conn, creado, payload.cuadrilla_uuid)
        final = await repo.obtener_respuesta_por_uuid(creado.uuid)
    assert final is not None
    return final


async def actualizar_usuario(
    conn: asyncpg.Connection,
    usuario_uuid: str,
    payload: UsuarioUpdate,
) -> UsuarioResponse:
    rol = await _validar_reglas_usuario(conn, payload.rol_uuid, payload.agencia_uuid)
    nombre_equipo = _exigir_equipo_coherente(rol, payload)
    repo = UsuarioRepository(conn)

    async with conn.transaction():
        antes = await repo.obtener_respuesta_por_uuid(usuario_uuid)
        if antes is None:
            raise RecursoNoEncontradoError(f"No existe usuario con uuid {usuario_uuid}")
        cambia_de_rol = antes.rol_codigo != rol.codigo

        if antes.rol_codigo == CODIGO_TEAM_MEMBER and cambia_de_rol:
            await _sacar_del_equipo(conn, antes)

        despues = await repo.actualizar(
            usuario_uuid=usuario_uuid,
            nombre=payload.nombre,
            correo=payload.correo,
            rol_uuid=payload.rol_uuid,
            agencia_uuid=payload.agencia_uuid,
            activo=payload.activo,
        )
        if despues is None:
            # El UPDATE lleva tres condiciones: no dejar gente sin líder al
            # apagar la cuenta, al cambiar de agencia ni al cambiar el rol.
            motivo = await repo.motivo_no_actualizable(
                usuario_uuid=usuario_uuid,
                rol_uuid=payload.rol_uuid,
                agencia_uuid=payload.agencia_uuid,
                activo=payload.activo,
            )
            raise LiderConCuadrillasError(
                f"{payload.nombre}: {motivo or 'no se pudo guardar.'}"
            )

        if rol.codigo == CODIGO_TEAM_LEADER:
            pide_equipo = bool(nombre_equipo or payload.cuadrilla_uuid)
            if pide_equipo and despues.lider_uuid:
                raise EquipoRequeridoError(
                    f"{payload.nombre} ya es líder. Sus equipos se cambian en "
                    "«Líderes y equipos»."
                )
            # Sin cambio de rol ni equipo no se toca nada: puede ser un líder
            # desactivado al que solo se le corrige el nombre.
            if pide_equipo or cambia_de_rol:
                await lider_service.habilitar_lider(
                    conn,
                    LiderCreate(
                        usuario_uuid=usuario_uuid,
                        cuadrilla_nombre=nombre_equipo,
                        cuadrilla_uuid=payload.cuadrilla_uuid,
                    ),
                )
        elif rol.codigo == CODIGO_TEAM_MEMBER:
            cambia_agencia = antes.agencia_uuid != despues.agencia_uuid
            if payload.cuadrilla_uuid:
                await _poner_en_equipo(conn, despues, payload.cuadrilla_uuid)
            elif despues.cuadrilla_uuid and not cambia_agencia:
                await PersonaRepository(conn).copiar_datos_de_cuenta(
                    usuario_uuid, despues.nombre, despues.correo
                )
            elif payload.activo or despues.cuadrilla_uuid:
                raise EquipoRequeridoError(
                    f"{payload.nombre} necesita un equipo de su agencia: elige cuál."
                )

        final = await repo.obtener_respuesta_por_uuid(usuario_uuid)
    assert final is not None
    return final


async def actualizar_perfil_propio(
    conn: asyncpg.Connection,
    usuario_uuid: str,
    nombre: str,
    correo: str,
) -> UsuarioResponse:
    try:
        async with conn.transaction():
            actualizado = await UsuarioRepository(conn).actualizar_perfil(
                usuario_uuid,
                nombre.strip(),
                str(correo).strip(),
            )
            await PersonaRepository(conn).copiar_datos_de_cuenta(
                usuario_uuid, nombre.strip(), str(correo).strip()
            )
    except asyncpg.UniqueViolationError:
        raise CorreoDuplicadoError()
    if actualizado is None:
        raise RecursoNoEncontradoError(f"No existe usuario con uuid {usuario_uuid}")
    return actualizado
