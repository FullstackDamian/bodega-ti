"""Códigos estables de catálogo (rol / estado).

El texto en pantalla (`rol.nombre`, `estado.estado`) puede cambiar.
Las reglas de negocio usan `codigo` (slug), nunca el label.
"""

from __future__ import annotations

import re
import unicodedata

CODIGO_ADMIN = "admin"
CODIGO_BODEGUERO = "bodeguero"
CODIGO_TEAM_LEADER = "team_leader"
CODIGO_TEAM_MEMBER = "team_member"

CODIGOS_BODEGA = frozenset({CODIGO_ADMIN, CODIGO_BODEGUERO})

# Los cuatro roles que existen. `rol.codigo` lleva un CHECK con esta lista.
ROLES_TODOS = (
    CODIGO_ADMIN,
    CODIGO_BODEGUERO,
    CODIGO_TEAM_LEADER,
    CODIGO_TEAM_MEMBER,
)

# Quién no puede tener una ficha de líder. Bodega evalúa y entrega, y un admin
# administra el sistema: ninguno de los dos recibe equipos ni dirige gente.
#
# Vive aquí y no en el router porque hay **dos** caminos hacia el mismo estado
# —habilitar a un líder, y cambiarle el rol a alguien que ya lo es—, y con la
# lista duplicada uno de los dos se quedaba atrás.
CODIGOS_QUE_NO_POSEEN = CODIGOS_BODEGA

CODIGO_DISPONIBLES = "disponibles"
CODIGO_RESERVADO = "reservado"
CODIGO_EN_USO = "en_uso"
CODIGO_EN_MANTENCION = "en_mantencion"
CODIGO_CHATARRA = "chatarra"
CODIGO_NO_DISPONIBLE = "no_disponible"

# Estados que gobierna el flujo de préstamo, no la pantalla de inventario.
# Los escribe reserva_repository en cada hito (reservar, entregar, devolver) y
# nadie más debería tocarlos a mano: un artículo puesto en Disponibles mientras
# una línea sigue viva deja al inventario diciendo una cosa y al préstamo otra.
CODIGOS_ESTADO_DE_PRESTAMO = frozenset({CODIGO_RESERVADO, CODIGO_EN_USO})


def es_estado_de_prestamo(codigo: str | None) -> bool:
    return (codigo or "") in CODIGOS_ESTADO_DE_PRESTAMO

_ALIAS_ROL = {
    "admin": CODIGO_ADMIN,
    "administrador": CODIGO_ADMIN,
    "bodeguero": CODIGO_BODEGUERO,
    "team leader": CODIGO_TEAM_LEADER,
    "team_leader": CODIGO_TEAM_LEADER,
    "team member": CODIGO_TEAM_MEMBER,
    "team_member": CODIGO_TEAM_MEMBER,
}

_ALIAS_ESTADO = {
    "disponibles": CODIGO_DISPONIBLES,
    "reservado": CODIGO_RESERVADO,
    "revservado": CODIGO_RESERVADO,
    "en uso": CODIGO_EN_USO,
    "en_uso": CODIGO_EN_USO,
    "en mantencion": CODIGO_EN_MANTENCION,
    "en mantención": CODIGO_EN_MANTENCION,
    "en_mantencion": CODIGO_EN_MANTENCION,
    "chatarra": CODIGO_CHATARRA,
    "no disponible": CODIGO_NO_DISPONIBLE,
    "no_disponible": CODIGO_NO_DISPONIBLE,
}


def slug_codigo(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (texto or "").strip().lower())
    ascii_ = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_).strip("_")
    return slug or "item"


def codigo_rol(nombre: str) -> str:
    clave = (nombre or "").strip().lower()
    return _ALIAS_ROL.get(clave) or slug_codigo(nombre)


def codigo_estado(nombre: str) -> str:
    clave = (nombre or "").strip().lower()
    return _ALIAS_ESTADO.get(clave) or slug_codigo(nombre)


def es_admin(codigo: str | None) -> bool:
    return (codigo or "") == CODIGO_ADMIN


def es_bodega(codigo: str | None) -> bool:
    return (codigo or "") in CODIGOS_BODEGA


def rol_permitido(codigo: str | None, permitidos: tuple[str, ...]) -> bool:
    """Solo pasa quien está en la lista: un rol desconocido no entra a nada."""
    return (codigo or "") in permitidos
