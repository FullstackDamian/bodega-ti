"""Alcance por agencia (multi-tenant) — una sola definición de la regla.

Vive en `core/` y no en `api/deps.py` porque la aplican las dos capas:
los routers al normalizar un `agencia_uuid` que llega por query, y los
services al validar el `agencia_uuid` que viene dentro de un payload o
del registro que ya está en BD. Antes la regla estaba escrita dos veces
(deps.py y usuario_service.py) y solo se aplicaba en algunos endpoints.

Criterio único: admin cruza agencias; cualquier otro rol solo ve la suya.
"""

from app.core.catalogo import es_admin, es_bodega
from app.core.exceptions import PermisoDenegadoError
from app.schemas.usuario import UsuarioEnSesion

MSG_AGENCIA_SIN_ACCESO = "No posee acceso a la información de esta agencia."
MSG_LIDER_SIN_ACCESO = "No posee acceso a la información de este equipo."
MSG_NO_ES_LIDER = "Esta acción es de un líder de equipo."


def agencia_lectura_efectiva(
    usuario: UsuarioEnSesion, agencia_uuid: str | None
) -> str | None:
    """Agencia por la que se debe filtrar una lectura.

    Admin: se respeta lo que pida (None = todas las agencias).
    Resto: se fuerza la propia, y pedir otra es 403 — nunca un resultado vacío
    silencioso, para que el cliente distinga "no hay datos" de "no te toca".
    """
    if es_admin(usuario.rol):
        return agencia_uuid
    propia = usuario.agencia_uuid
    if not propia:
        raise PermisoDenegadoError(MSG_AGENCIA_SIN_ACCESO)
    if agencia_uuid and agencia_uuid != propia:
        raise PermisoDenegadoError(MSG_AGENCIA_SIN_ACCESO)
    return propia


def assert_agencia_propia(usuario: UsuarioEnSesion, agencia_uuid: str | None) -> None:
    """Exige que un recurso concreto pertenezca a la agencia del usuario.

    Para escrituras y para lecturas de un recurso ya identificado, donde no
    hay nada que "filtrar": o es tuyo o no lo es.
    """
    if es_admin(usuario.rol):
        return
    if not agencia_uuid or agencia_uuid != usuario.agencia_uuid:
        raise PermisoDenegadoError(MSG_AGENCIA_SIN_ACCESO)


# ---------------------------------------------------------------------------
# Alcance por líder — un nivel más fino que la agencia
# ---------------------------------------------------------------------------
# La agencia no basta para cuadrillas y personas: dos líderes de la MISMA
# agencia no deben verse los equipos entre sí. Estas funciones se apoyan en las
# de agencia, nunca las reemplazan — el orden es siempre agencia y después
# líder, porque una agencia ajena ya descalifica sin necesidad de mirar nada más.
#
# Quién ve qué:
#   admin      todo, cruzando agencias.
#   bodeguero  lee las cuadrillas de su agencia (necesita saber quién tiene cada
#              equipo al recibir devoluciones), pero no organiza equipos ajenos.
#   líder      lee y gestiona solo lo suyo.


def es_lider(usuario: UsuarioEnSesion) -> bool:
    """Tiene ficha de líder activa. `lider_uuid` lo resuelve get_current_user."""
    return bool(usuario.lider_uuid)


def lider_lectura_efectiva(
    usuario: UsuarioEnSesion, lider_uuid: str | None
) -> str | None:
    """Líder por el que se debe filtrar una lectura.

    admin y bodeguero: se respeta lo que pidan (None = todos los líderes dentro
    de su alcance de agencia, que ya se filtró aparte).
    Líder: se fuerza el suyo, y pedir otro es 403.
    Cualquier otro rol sin ficha de líder no tiene nada que ver aquí.
    """
    if es_admin(usuario.rol) or es_bodega(usuario.rol):
        return lider_uuid
    propio = usuario.lider_uuid
    if not propio:
        raise PermisoDenegadoError(MSG_NO_ES_LIDER)
    if lider_uuid and lider_uuid != propio:
        raise PermisoDenegadoError(MSG_LIDER_SIN_ACCESO)
    return propio


def assert_alcance_lider(
    usuario: UsuarioEnSesion, agencia_uuid: str | None, lider_uuid: str | None
) -> None:
    """Lectura de un recurso concreto de un líder (una cuadrilla, una persona).

    Primero la agencia y después el líder: si el recurso es de otra agencia ya
    está descartado, y así el mensaje de error habla de agencia y no filtra que
    ese líder exista.
    """
    assert_agencia_propia(usuario, agencia_uuid)
    if es_admin(usuario.rol) or es_bodega(usuario.rol):
        return
    if not usuario.lider_uuid:
        raise PermisoDenegadoError(MSG_NO_ES_LIDER)
    if not lider_uuid or lider_uuid != usuario.lider_uuid:
        raise PermisoDenegadoError(MSG_LIDER_SIN_ACCESO)


def assert_gestion_lider(
    usuario: UsuarioEnSesion, agencia_uuid: str | None, lider_uuid: str | None
) -> None:
    """Escritura sobre la organización de un líder: crear o editar cuadrillas,
    dar de alta o de baja integrantes.

    Más estricto que la lectura: el bodeguero NO pasa. Puede consultar quién
    tiene cada equipo, pero la composición de un equipo la decide su líder, no
    bodega. Si el negocio quisiera que bodega también organice equipos, este es
    el único sitio que hay que cambiar.
    """
    assert_agencia_propia(usuario, agencia_uuid)
    if es_admin(usuario.rol):
        return
    if not usuario.lider_uuid:
        raise PermisoDenegadoError(MSG_NO_ES_LIDER)
    if not lider_uuid or lider_uuid != usuario.lider_uuid:
        raise PermisoDenegadoError(MSG_LIDER_SIN_ACCESO)
