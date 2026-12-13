"""La campana del líder: que el aviso nazca, que llegue solo a su dueño y que
marcarlo como visto sea honesto.

Lo que de verdad importa aquí es lo primero. Hasta ahora, cuando bodega
aprobaba un equipo **no se generaba nada**: el líder no se enteraba nunca. La
prueba que lo fija es `test_aprobar_le_deja_un_aviso_al_lider_que_pidio`.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.api.v1.endpoints import notificacion as EP
from app.core.config import settings
from app.core.exceptions import AppError
from app.repositories.notificacion_repository import (
    TIPO_APROBACION,
    NotificacionRepository,
)
from app.schemas.usuario import UsuarioEnSesion
from app.services import solicitud_service
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA


async def _sesion_de(conexion: asyncpg.Connection, usuario_uuid: str) -> UsuarioEnSesion:
    fila = await conexion.fetchrow(
        f"""
        SELECT u.uuid, u.nombre, u.correo, ro.codigo,
               ro.nombre AS rol_nombre, u.agencia_uuid
        FROM {ESQUEMA}.usuario u
        JOIN {ESQUEMA}.rol ro ON ro.uuid = u.rol_uuid
        WHERE u.uuid = $1
        """,
        usuario_uuid,
    )
    return UsuarioEnSesion(
        uuid=str(fila["uuid"]),
        nombre=fila["nombre"],
        correo=fila["correo"],
        rol=fila["codigo"],
        rol_nombre=fila["rol_nombre"],
        agencia_uuid=str(fila["agencia_uuid"]) if fila["agencia_uuid"] else None,
    )


# --------------------------------------------------------------------------
# Que el aviso nazca, y que sea del dueño correcto
# --------------------------------------------------------------------------


async def test_el_aviso_va_a_quien_pidio_el_equipo_aunque_no_se_le_pase(
    conexion: asyncpg.Connection, agencia: str
):
    """El destinatario se deriva del `INSERT ... SELECT`, no se pasa.

    Así es imposible avisar a quien no pidió el equipo, ni siquiera
    equivocándose al llamar: el `usuario_uuid` sale de la solicitud a la que
    pertenece la línea.
    """
    quien_pide = await F.montar_equipo(conexion, agencia)
    otro = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, quien_pide.usuario_uuid, None, "pendiente"
    )

    repo = NotificacionRepository(conexion)
    assert await repo.crear(linea.linea_uuid, TIPO_APROBACION) is not None

    assert await repo.contar_sin_leer(quien_pide.usuario_uuid) == 1
    assert await repo.contar_sin_leer(otro.usuario_uuid) == 0


async def test_un_aviso_sobre_una_linea_que_no_existe_no_se_escribe(
    conexion: asyncpg.Connection
):
    """Devuelve None en vez de reventar: no hay a quién avisar."""
    creada = await NotificacionRepository(conexion).crear(
        "00000000-0000-0000-0000-000000000000", TIPO_APROBACION
    )
    assert creada is None


async def test_el_aviso_trae_lo_que_la_pantalla_necesita_para_redactarlo(
    conexion: asyncpg.Connection, agencia: str
):
    """No se guarda el texto: se guarda el tipo y con qué componerlo.

    Si el texto viviera en la tabla, las filas escritas antes del cambio de
    vocabulario seguirían diciendo «cuadrilla» para siempre.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "aprobada"
    )
    repo = NotificacionRepository(conexion)
    await repo.crear(linea.linea_uuid, TIPO_APROBACION)

    avisos = await repo.listar_de_usuario(equipo.usuario_uuid)
    assert len(avisos) == 1
    aviso = avisos[0]
    assert aviso.tipo == TIPO_APROBACION
    assert aviso.articulo_codigo, "sin el código no se puede nombrar el equipo"
    assert aviso.referencia, "sin la referencia no se puede enlazar la solicitud"
    assert aviso.estado_actual == "aprobada"
    assert aviso.fecha_leida is None


# --------------------------------------------------------------------------
# Marcar como visto
# --------------------------------------------------------------------------


async def test_nadie_marca_como_leido_un_aviso_ajeno(
    conexion: asyncpg.Connection, agencia: str
):
    """La condición va en el `WHERE`, no en un `if` del router."""
    duenio = await F.montar_equipo(conexion, agencia)
    intruso = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(conexion, agencia, duenio.usuario_uuid, None, "aprobada")

    repo = NotificacionRepository(conexion)
    aviso = await repo.crear(linea.linea_uuid, TIPO_APROBACION)

    assert await repo.marcar_leida(aviso, intruso.usuario_uuid) is False
    assert await repo.contar_sin_leer(duenio.usuario_uuid) == 1

    assert await repo.marcar_leida(aviso, duenio.usuario_uuid) is True
    assert await repo.contar_sin_leer(duenio.usuario_uuid) == 0


async def test_marcar_dos_veces_no_pisa_la_hora_en_que_se_vio(
    conexion: asyncpg.Connection, agencia: str
):
    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(conexion, agencia, equipo.usuario_uuid, None, "aprobada")
    repo = NotificacionRepository(conexion)
    aviso = await repo.crear(linea.linea_uuid, TIPO_APROBACION)

    assert await repo.marcar_leida(aviso, equipo.usuario_uuid) is True
    primera = await conexion.fetchval(
        f"SELECT fecha_leida FROM {ESQUEMA}.notificacion WHERE uuid = $1", aviso
    )
    assert await repo.marcar_leida(aviso, equipo.usuario_uuid) is False
    segunda = await conexion.fetchval(
        f"SELECT fecha_leida FROM {ESQUEMA}.notificacion WHERE uuid = $1", aviso
    )
    assert segunda == primera


async def test_marcar_todas_solo_toca_las_propias(
    conexion: asyncpg.Connection, agencia: str
):
    duenio = await F.montar_equipo(conexion, agencia)
    otro = await F.montar_equipo(conexion, agencia)
    repo = NotificacionRepository(conexion)

    for _ in range(3):
        linea = await F.crear_linea(
            conexion, agencia, duenio.usuario_uuid, None, "aprobada"
        )
        await repo.crear(linea.linea_uuid, TIPO_APROBACION)
    ajena = await F.crear_linea(conexion, agencia, otro.usuario_uuid, None, "aprobada")
    await repo.crear(ajena.linea_uuid, TIPO_APROBACION)

    assert await repo.marcar_todas_leidas(duenio.usuario_uuid) == 3
    assert await repo.contar_sin_leer(duenio.usuario_uuid) == 0
    assert await repo.contar_sin_leer(otro.usuario_uuid) == 1


# --------------------------------------------------------------------------
# El endpoint: siempre las propias
# --------------------------------------------------------------------------


async def test_el_endpoint_devuelve_las_del_usuario_en_sesion(
    conexion: asyncpg.Connection, agencia: str
):
    """No acepta `usuario_uuid`: lo toma de la sesión.

    Por eso no hay nada que comprobar en el router — no se puede pedir mal.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    otro = await F.montar_equipo(conexion, agencia)
    repo = NotificacionRepository(conexion)
    linea = await F.crear_linea(conexion, agencia, equipo.usuario_uuid, None, "aprobada")
    await repo.crear(linea.linea_uuid, TIPO_APROBACION)

    sesion = await _sesion_de(conexion, equipo.usuario_uuid)
    resumen = await EP.listar_mis_notificaciones(True, 50, conexion, sesion)
    assert resumen.sin_leer == 1
    assert len(resumen.items) == 1

    sesion_otro = await _sesion_de(conexion, otro.usuario_uuid)
    vacio = await EP.listar_mis_notificaciones(True, 50, conexion, sesion_otro)
    assert vacio.sin_leer == 0
    assert vacio.items == []


async def test_el_filtro_de_no_leidas_deja_fuera_las_vistas(
    conexion: asyncpg.Connection, agencia: str
):
    equipo = await F.montar_equipo(conexion, agencia)
    repo = NotificacionRepository(conexion)
    primera = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "aprobada"
    )
    segunda = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, None, "aprobada"
    )
    vista = await repo.crear(primera.linea_uuid, TIPO_APROBACION)
    await repo.crear(segunda.linea_uuid, TIPO_APROBACION)
    await repo.marcar_leida(vista, equipo.usuario_uuid)

    todas = await repo.listar_de_usuario(equipo.usuario_uuid, incluir_leidas=True)
    solo_nuevas = await repo.listar_de_usuario(equipo.usuario_uuid, incluir_leidas=False)
    assert len(todas) == 2
    assert len(solo_nuevas) == 1


# --------------------------------------------------------------------------
# Lo que hoy no pasaba: que aprobar avise
# --------------------------------------------------------------------------


async def test_el_correo_no_sale_en_la_campana(
    conexion: asyncpg.Connection, agencia: str
):
    """La tabla es compartida; la pantalla no.

    El canal `correo` es el acuse de un envío SMTP que todavía no existe. Se
    filtra desde ya para que el día que se implemente no aparezcan duplicados
    en la campana.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(conexion, agencia, equipo.usuario_uuid, None, "aprobada")
    await conexion.execute(
        f"""
        INSERT INTO {ESQUEMA}.notificacion
            (solicitud_detalle_uuid, usuario_uuid, tipo, canal, enviado_ok)
        VALUES ($1, $2, $3, 'correo', TRUE)
        """,
        linea.linea_uuid,
        equipo.usuario_uuid,
        TIPO_APROBACION,
    )
    repo = NotificacionRepository(conexion)
    assert await repo.contar_sin_leer(equipo.usuario_uuid) == 0
    assert await repo.listar_de_usuario(equipo.usuario_uuid) == []


@pytest.mark.parametrize("tipo", ["aprobacion", "rechazo"])
async def test_el_catalogo_acepta_los_tipos_que_usa_el_flujo(
    conexion: asyncpg.Connection, agencia: str, tipo: str
):
    """El CHECK de la tabla y las constantes del repositorio tienen que coincidir.

    Si alguien añade un tipo en Python y no en la base, el INSERT revienta en
    producción y no aquí.
    """
    equipo = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(conexion, agencia, equipo.usuario_uuid, None, "aprobada")
    assert await NotificacionRepository(conexion).crear(linea.linea_uuid, tipo)


async def test_aprobar_le_deja_un_aviso_al_lider_que_pidio(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """La prueba que fija lo que hoy NO pasaba.

    Antes de esto, bodega aprobaba y el líder no se enteraba nunca: no se
    escribía nada, ni en base ni en memoria. Su campana leía de `localStorage`,
    que está vacío a propósito.

    El aviso nace DENTRO de la transacción que aprueba, así que o se decide y
    se avisa, o no pasa ninguna de las dos cosas.
    """
    lider = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(conexion, agencia, lider.usuario_uuid, None, "pendiente")
    repo = NotificacionRepository(conexion)
    assert await repo.contar_sin_leer(lider.usuario_uuid) == 0

    await solicitud_service.aprobar_linea(
        conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin
    )

    avisos = await repo.listar_de_usuario(lider.usuario_uuid)
    assert len(avisos) == 1, "aprobar no dejó rastro para el líder"
    assert avisos[0].tipo == TIPO_APROBACION
    assert avisos[0].solicitud_detalle_uuid == linea.linea_uuid
    assert avisos[0].estado_actual == "aprobada"


async def test_si_la_aprobacion_falla_no_queda_un_aviso_de_algo_que_no_paso(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """Aprobar una línea que ya no está pendiente revienta antes de escribir.

    Un aviso de algo que no ocurrió sería peor que no avisar, y por eso el
    `INSERT` vive dentro de la misma transacción y no después.
    """
    lider = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(conexion, agencia, lider.usuario_uuid, None, "entregada")

    with pytest.raises(AppError):
        await solicitud_service.aprobar_linea(
            conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin
        )

    assert await NotificacionRepository(conexion).contar_sin_leer(
        lider.usuario_uuid
    ) == 0


# --------------------------------------------------------------------------
# Decisiones que antes no avisaban a nadie
# --------------------------------------------------------------------------


async def test_cada_tipo_que_usa_el_codigo_lo_acepta_la_base(
    conexion: asyncpg.Connection, agencia: str
):
    """El CHECK de la tabla y las constantes de Python tienen que ir a la par.

    Si alguien añade un tipo en el repositorio y no en el `ALTER`, el INSERT
    revienta en producción dentro de una transacción de negocio —y se lleva por
    delante la aprobación entera—. Mejor que reviente aquí.
    """
    from app.repositories import notificacion_repository as NR

    tipos = [
        v for k, v in vars(NR).items() if k.startswith("TIPO_") and isinstance(v, str)
    ]
    assert len(tipos) >= 7, "faltan constantes de tipo"

    equipo = await F.montar_equipo(conexion, agencia)
    repo = NotificacionRepository(conexion)
    for tipo in tipos:
        linea = await F.crear_linea(
            conexion, agencia, equipo.usuario_uuid, None, "aprobada"
        )
        assert await repo.crear(linea.linea_uuid, tipo), f"la base rechaza «{tipo}»"


async def test_rechazar_la_prorroga_avisa_porque_no_deja_rastro(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """El silencio más dañino de los tres.

    Al rechazar, `solicitud_repository` limpia `fecha_extension_solicitada` y
    `motivo_extension`: la ficha queda idéntica a una que nunca pidió prórroga.
    Sin el aviso, el líder no tiene NADA que mirar para saber que sigue con la
    fecha original — y puede devolver tarde creyéndose ampliado.
    """
    lider = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, lider.usuario_uuid, None, "extension_solicitada"
    )
    repo = NotificacionRepository(conexion)
    assert await repo.contar_sin_leer(lider.usuario_uuid) == 0

    await solicitud_service.rechazar_prorroga(
        conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin
    )

    avisos = await repo.listar_de_usuario(lider.usuario_uuid)
    assert [a.tipo for a in avisos] == ["prorroga_rechazada"]


async def test_rechazar_la_devolucion_avisa_a_quien_se_queda_el_equipo(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """El líder dio el equipo por devuelto y vuelve a estar a su nombre.

    No es información que falte: es una creencia falsa que le perjudica,
    porque el plazo sigue corriendo contra él.
    """
    lider = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, lider.usuario_uuid, None, "devolucion_solicitada"
    )
    repo = NotificacionRepository(conexion)

    await solicitud_service.rechazar_devolucion(
        conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin
    )

    avisos = await repo.listar_de_usuario(lider.usuario_uuid)
    assert [a.tipo for a in avisos] == ["devolucion_rechazada"]


async def test_confirmar_la_devolucion_deja_acuse_de_recibo(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """El líder pidió esta devolución hace días y esperaba saber que se cerró.

    Su hermana, el rechazo, ya avisaba. Que solo llegara la mala noticia dejaba
    al líder sin distinguir «todo bien» de «todavía no lo han mirado».
    """
    lider = await F.montar_equipo(conexion, agencia)
    linea = await F.crear_linea(
        conexion, agencia, lider.usuario_uuid, None, "devolucion_solicitada"
    )
    # Confirmar la devolución mueve el artículo de «en uso» a «disponibles»,
    # así que tiene que partir de ahí.
    await F.poner_articulo_en(conexion, linea.articulo_uuid, "en_uso")
    repo = NotificacionRepository(conexion)

    await solicitud_service.confirmar_devolucion(
        conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin
    )

    assert [a.tipo for a in await repo.listar_de_usuario(lider.usuario_uuid)] == [
        "devolucion_confirmada"
    ]


async def test_las_dos_caras_de_la_devolucion_avisan(
    conexion: asyncpg.Connection, agencia: str, sesion_admin
):
    """Confirmar y rechazar. Avisar solo de una de las dos es peor que ninguna:
    convierte el silencio en ambiguo."""
    repo = NotificacionRepository(conexion)
    vistos = []
    for accion in (
        solicitud_service.confirmar_devolucion,
        solicitud_service.rechazar_devolucion,
    ):
        lider = await F.montar_equipo(conexion, agencia)
        linea = await F.crear_linea(
            conexion, agencia, lider.usuario_uuid, None, "devolucion_solicitada"
        )
        await F.poner_articulo_en(conexion, linea.articulo_uuid, "en_uso")
        await accion(conexion, linea.solicitud_uuid, linea.linea_uuid, sesion_admin)
        vistos += [a.tipo for a in await repo.listar_de_usuario(lider.usuario_uuid)]
    assert vistos == ["devolucion_confirmada", "devolucion_rechazada"]
