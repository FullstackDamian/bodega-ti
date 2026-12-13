"""Habilitar a un líder: su ficha y su equipo, juntos o nada.

Vive en un servicio porque hay dos puertas: «Líderes y equipos», para una cuenta
que ya existe, y el alta o el cambio de rol en la gestión de usuarios.
"""

import asyncpg

from app.core.catalogo import CODIGO_TEAM_LEADER, CODIGOS_QUE_NO_POSEEN
from app.core.exceptions import (
    RecursoNoEncontradoError,
    TraspasoInvalidoError,
    UsuarioNoHabilitableError,
)
from app.repositories.asignacion_repository import CuadrillaRepository, LiderRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.schemas.asignacion import LiderCreate, LiderResponse


async def habilitar_lider(
    conn: asyncpg.Connection, payload: LiderCreate
) -> tuple[LiderResponse, bool]:
    """Devuelve el líder y si se reactivó una ficha suya que estaba apagada."""
    repo = LiderRepository(conn)

    # El usuario tiene que poder ser líder. Sin esto un uuid inexistente
    # revienta con ForeignKeyViolation y sale un 500 sin explicación.
    candidato = await UsuarioRepository(conn).obtener_respuesta_por_uuid(
        payload.usuario_uuid
    )
    if candidato is None:
        raise RecursoNoEncontradoError(
            f"No existe usuario con uuid {payload.usuario_uuid}"
        )
    if not candidato.activo:
        raise UsuarioNoHabilitableError(
            f"{candidato.nombre} está desactivado. Reactívalo antes de hacerlo líder."
        )
    if candidato.agencia_uuid is None:
        raise UsuarioNoHabilitableError(
            f"{candidato.nombre} no tiene agencia. La de un líder se hereda de su "
            "usuario, y sin ella sus equipos quedan fuera de todo alcance."
        )
    if candidato.rol_codigo in CODIGOS_QUE_NO_POSEEN:
        raise UsuarioNoHabilitableError(
            f"Un {candidato.rol_nombre.lower()} no puede ser líder: administración "
            "y bodega gestionan equipos, no los reciben ni los reparten."
        )
    if candidato.rol_codigo != CODIGO_TEAM_LEADER:
        raise UsuarioNoHabilitableError(
            f"{candidato.nombre} tiene el rol {candidato.rol_nombre}. Cámbiale el rol "
            "a Team Leader en la gestión de usuarios: ahí mismo eliges su equipo."
        )

    ya_era = await repo.obtener_por_usuario(payload.usuario_uuid)
    nombre_cuadrilla = (payload.cuadrilla_nombre or "").strip()
    crepo = CuadrillaRepository(conn)

    # Trasladarle una que ya existe es el camino normal cuando alguien entra a
    # hacerse cargo de un equipo en marcha. Se valida antes de crear nada para
    # no dejar una ficha de líder huérfana si el traslado no es posible.
    existente = None
    if payload.cuadrilla_uuid:
        existente = await crepo.obtener_por_uuid(payload.cuadrilla_uuid)
        if existente is None:
            raise RecursoNoEncontradoError(
                f"No existe equipo con uuid {payload.cuadrilla_uuid}"
            )
        if not existente.activa:
            raise TraspasoInvalidoError(
                f"«{existente.nombre}» está archivado. Desarchívalo antes de "
                "asignárselo a alguien."
            )
        if existente.agencia_uuid != candidato.agencia_uuid:
            raise TraspasoInvalidoError(
                f"«{existente.nombre}» es de otra agencia. Un equipo no "
                "cambia de agencia al cambiar de líder."
            )
        # NO se comprueba que al de origen le quede alguna. Se evaluó y se
        # descartó: bloquearlo hacía imposible el relevo —el saliente tiene una
        # sola cuadrilla, así que al entrante habría que inventarle otra, que es
        # justo el fantasma que esto viene a evitar—. Y un líder sin cuadrillas
        # no rompe nada: no tiene a nadie a cargo. La pantalla avisa; decide el
        # admin. Se bloquea lo que rompe, se avisa lo que solo es raro.
    # La cuadrilla se exige al CREAR la ficha, NUNCA al reactivarla.
    #
    # Crear un líder sin nada que dirigir es crear una ficha inútil, así que ahí
    # se pide. Reactivar es otra cosa: la ficha ya existe y tiene historia.
    #
    # Exigirlo también al volver hacía la regla simétrica donde no debía serlo.
    # Al apagar a un líder obligamos a traspasar sus equipos hacia fuera —eso sí
    # protege a alguien: su gente necesita ancla—. Al reactivarlo estábamos
    # obligando al traspaso de vuelta, que no protege a nadie: le quita el
    # equipo a quien lleva meses dirigiéndolo, y puede dejar a ESE en cero. La
    # regla se mordía la cola.
    #
    # Relajarlo es seguro porque un líder sin equipos no tiene gente, y sin
    # gente no hay nadie huérfano: el invariante ni se entera. El estado «líder
    # activo sin equipos» es legítimo.
    #
    # Lo que lo hace seguro de verdad es la regla de al lado: un equipo con
    # gente no se puede archivar ni quedar bajo un líder apagado. Así que lo
    # único que puede quedar suelto es un equipo VACÍO, y que alguien vuelva sin
    # ninguno significa que su gente ya está a salvo con otro líder.
    if ya_era is None and not nombre_cuadrilla and existente is None:
        raise UsuarioNoHabilitableError(
            "Dale un equipo: asígnale uno que ya exista o créale uno nuevo. "
            "Un líder sin equipo no puede hacer nada, y crearlo es una acción "
            "de administrador."
        )

    async with conn.transaction():
        creado = await repo.crear(payload.usuario_uuid)
        if nombre_cuadrilla:
            await crepo.crear(creado.uuid, nombre_cuadrilla)
        elif existente is not None:
            # Traslado, no copia: la cuadrilla y su gente son las mismas, solo
            # cambia quién las dirige. Crear una igual duplicaría integrantes.
            #
            # `traspasar` lleva la guarda en el WHERE, así que un None significa
            # que el destino no sirve. Aquí no debería pasar —acabamos de
            # encenderlo y su fila está bloqueada por el INSERT de arriba hasta
            # el commit—, pero si pasa, la habilitación entera se revierte antes
            # que dejar al líder encendido y sin el equipo que iba a dirigir.
            if await crepo.traspasar(existente.uuid, creado.uuid) is None:
                raise TraspasoInvalidoError(
                    f"No se pudo asignarle «{existente.nombre}». Comprueba que "
                    "sigue existiendo y que es de su misma agencia."
                )
        # Se relee para que `cantidad_cuadrillas` refleje la recién creada.
        creado = await repo.obtener_por_uuid(creado.uuid)
        assert creado is not None
    return creado, bool(ya_era and not ya_era.activo)
