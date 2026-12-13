"""Registros de usar y tirar, para montar el escenario de cada prueba.

Todo lo que se crea aquí muere en el `ROLLBACK` de la fixture `conexion`. Los
nombres y correos llevan un uuid dentro para que dos pruebas concurrentes no
choquen contra `ux_usuario_correo` ni contra `ux_persona_rut`.

Las fábricas escriben con `INSERT` directo, sin pasar por los repositorios, y
es a propósito: montar el escenario no debe ejercitar las mismas guardas que
la prueba quiere comprobar. Si el montaje usara `PersonaRepository.crear`, un
fallo de esa guarda rompería pruebas que no van de eso, y costaría entender
cuál es el defecto de verdad.
"""

from __future__ import annotations

import unicodedata
import uuid as _uuid
from dataclasses import dataclass

import asyncpg

from app.core.config import settings
from app.schemas.usuario import UsuarioEnSesion

ESQUEMA = settings.DB_SCHEMA


def sufijo() -> str:
    """Cola aleatoria para que dos pruebas a la vez no choquen en un unico."""
    return _uuid.uuid4().hex[:8]


def sin_tildes(texto: str) -> str:
    """Para afirmar sobre mensajes sin depender de la ortografia.

    «reactívala» no contiene «reactiv»: la tilde parte la subcadena. Afirmar
    sobre el texto crudo hace que la prueba falle al corregir una tilde, que es
    justo lo contrario de lo que debe vigilar.
    """
    plano = unicodedata.normalize("NFD", texto)
    return "".join(c for c in plano if unicodedata.category(c) != "Mn").lower()


async def uuid_rol(conexion: asyncpg.Connection, codigo: str) -> str:
    """El uuid de un rol por su código estable, nunca por su nombre visible."""
    valor = await conexion.fetchval(
        f"SELECT uuid FROM {ESQUEMA}.rol WHERE codigo = $1", codigo
    )
    assert valor is not None, f"el catálogo de roles no tiene «{codigo}»"
    return str(valor)


async def uuid_estado_solicitud(conexion: asyncpg.Connection, nombre: str) -> str:
    valor = await conexion.fetchval(
        f"SELECT uuid FROM {ESQUEMA}.estado_solicitud WHERE nombre = $1", nombre
    )
    assert valor is not None, f"el catálogo de estados no tiene «{nombre}»"
    return str(valor)


async def crear_usuario(
    conexion: asyncpg.Connection,
    agencia_uuid: str,
    rol: str = "team_leader",
    activo: bool = True,
    nombre: str | None = None,
) -> str:
    """Una cuenta temporal. Devuelve su uuid."""
    marca = sufijo()
    usuario_uuid = str(_uuid.uuid4())
    await conexion.execute(
        f"""
        INSERT INTO {ESQUEMA}.usuario
            (uuid, nombre, correo, password_hash, rol_uuid, agencia_uuid, activo)
        VALUES ($1, $2, $3, 'x', $4, $5, $6)
        """,
        usuario_uuid,
        nombre or f"Prueba {marca}",
        f"{marca}@prueba.local",
        await uuid_rol(conexion, rol),
        agencia_uuid,
        activo,
    )
    return usuario_uuid


async def crear_lider(
    conexion: asyncpg.Connection, usuario_uuid: str, activo: bool = True
) -> str:
    """La ficha de líder de una cuenta. Devuelve su uuid."""
    return str(
        await conexion.fetchval(
            f"""
            INSERT INTO {ESQUEMA}.lider (usuario_uuid, activo)
            VALUES ($1, $2) RETURNING uuid
            """,
            usuario_uuid,
            activo,
        )
    )


async def crear_cuadrilla(
    conexion: asyncpg.Connection,
    lider_uuid: str,
    nombre: str | None = None,
    activa: bool = True,
) -> str:
    return str(
        await conexion.fetchval(
            f"""
            INSERT INTO {ESQUEMA}.cuadrilla (lider_uuid, nombre, activa)
            VALUES ($1, $2, $3) RETURNING uuid
            """,
            lider_uuid,
            nombre or f"Equipo {sufijo()}",
            activa,
        )
    )


async def crear_persona(
    conexion: asyncpg.Connection,
    cuadrilla_uuid: str,
    nombre: str | None = None,
    rut: str | None = None,
    activo: bool = True,
) -> str:
    return str(
        await conexion.fetchval(
            f"""
            INSERT INTO {ESQUEMA}.persona (cuadrilla_uuid, nombre, rut, activo)
            VALUES ($1, $2, $3, $4) RETURNING uuid
            """,
            cuadrilla_uuid,
            nombre or f"Integrante {sufijo()}",
            rut,
            activo,
        )
    )


async def sesion_de(
    conexion: asyncpg.Connection, usuario_uuid: str
) -> UsuarioEnSesion:
    """El `UsuarioEnSesion` que dejaría `get_current_user` para ese usuario.

    Hace falta para probar los servicios por la puerta de delante: casi todos
    piden la sesión y deciden por rol y agencia, así que armarla a mano sería
    probar otra cosa.
    """
    fila = await conexion.fetchrow(
        f"""
        SELECT u.uuid, u.nombre, u.correo, ro.codigo,
               ro.nombre AS rol_nombre, u.agencia_uuid,
               -- Mismo LEFT JOIN que `UsuarioRepository._select_completo`: sin
               -- `lider_uuid` la sesión no pasa por líder y los servicios la
               -- rechazan por permiso, que no es lo que se quiere probar.
               l.uuid AS lider_uuid
        FROM {ESQUEMA}.usuario u
        JOIN {ESQUEMA}.rol ro ON ro.uuid = u.rol_uuid
        LEFT JOIN {ESQUEMA}.lider l ON l.usuario_uuid = u.uuid AND l.activo
        WHERE u.uuid = $1
        """,
        usuario_uuid,
    )
    assert fila is not None, f"no existe el usuario {usuario_uuid}"
    return UsuarioEnSesion(
        uuid=str(fila["uuid"]),
        nombre=fila["nombre"],
        correo=fila["correo"],
        rol=fila["codigo"],
        rol_nombre=fila["rol_nombre"],
        agencia_uuid=str(fila["agencia_uuid"]) if fila["agencia_uuid"] else None,
        lider_uuid=str(fila["lider_uuid"]) if fila["lider_uuid"] else None,
    )


async def algun_articulo(
    conexion: asyncpg.Connection, agencia_uuid: str | None = None
) -> str:
    """Un artículo cualquiera que ya exista, preferiblemente de esa agencia.

    No se crea uno nuevo: `articulo` cuelga de catálogos —categoría, marca,
    estado— cuyo montaje completo no aporta nada a estas pruebas, que van de
    quién puede tener el equipo y no de qué equipo es.
    """
    valor = None
    if agencia_uuid:
        valor = await conexion.fetchval(
            f"SELECT uuid FROM {ESQUEMA}.articulo WHERE agencia_uuid = $1 LIMIT 1",
            agencia_uuid,
        )
    if valor is None:
        valor = await conexion.fetchval(f"SELECT uuid FROM {ESQUEMA}.articulo LIMIT 1")
    assert valor is not None, "la base no tiene ni un artículo"
    return str(valor)


async def otro_articulo(
    conexion: asyncpg.Connection, distinto_de: str, agencia_uuid: str | None = None
) -> str:
    """Un artículo cualquiera que no sea ese.

    `renovacion` lleva un CHECK —`ck_renovacion_articulos_distintos`— que impide
    que el equipo viejo y el nuevo sean el mismo, así que un recibo de prueba
    necesita dos de verdad.
    """
    valor = await conexion.fetchval(
        f"""
        SELECT uuid FROM {ESQUEMA}.articulo
        WHERE uuid <> $1
          AND ($2::uuid IS NULL OR agencia_uuid = $2)
        LIMIT 1
        """,
        distinto_de,
        agencia_uuid,
    )
    if valor is None:
        valor = await conexion.fetchval(
            f"SELECT uuid FROM {ESQUEMA}.articulo WHERE uuid <> $1 LIMIT 1",
            distinto_de,
        )
    assert valor is not None, "la base solo tiene un artículo"
    return str(valor)


async def liberar_catalogo(conexion: asyncpg.Connection, agencia_uuid: str) -> None:
    """Deja todos los artículos de la agencia disponibles.

    Sirve para AISLAR lo que se quiere probar. Una solicitud falla por muchos
    motivos —el artículo reservado, un accesorio del kit no disponible— y una
    prueba que solo comprueba «lanzó AppError» se conforma con cualquiera de
    ellos. Liberando el catálogo antes de la llamada, esos motivos desaparecen
    y solo puede fallar la guarda que se está midiendo.

    Lo descubrió una prueba de mutación: quitar la guarda no rompía nada porque
    la petición ya moría antes, por un accesorio reservado.
    """
    estado = await conexion.fetchval(
        f"SELECT uuid_estado FROM {ESQUEMA}.estado WHERE codigo = 'disponibles'"
    )
    await conexion.execute(
        f"UPDATE {ESQUEMA}.articulo SET uuid_estado = $1 WHERE agencia_uuid = $2",
        estado,
        agencia_uuid,
    )


async def agencia_con_dos_articulos(
    conexion: asyncpg.Connection,
) -> tuple[str, str, str] | None:
    """Una agencia que tenga al menos dos artículos, y dos de los suyos.

    Renovar exige artículo viejo y nuevo DISTINTOS y de la MISMA agencia, y
    `algun_articulo`/`otro_articulo` caen a cualquiera si la agencia pedida no
    da para tanto — con lo que la prueba moría por «no pertenece a tu agencia»
    en vez de por lo que quería comprobar.

    Devuelve None si ninguna agencia llega a dos, para que quien la use se
    salte la prueba en lugar de fallar: es una carencia de los datos, no del
    código.
    """
    fila = await conexion.fetchrow(
        f"""
        SELECT agencia_uuid,
               (ARRAY_AGG(uuid ORDER BY uuid))[1] AS uno,
               (ARRAY_AGG(uuid ORDER BY uuid))[2] AS dos
        FROM {ESQUEMA}.articulo
        WHERE agencia_uuid IS NOT NULL
        GROUP BY agencia_uuid
        HAVING COUNT(*) >= 2
        LIMIT 1
        """
    )
    if fila is None:
        return None
    return str(fila["agencia_uuid"]), str(fila["uno"]), str(fila["dos"])


@dataclass(frozen=True)
class LineaCreada:
    """Lo que hace falta para seguir una línea: ella misma y su cabecera."""

    linea_uuid: str
    solicitud_uuid: str
    articulo_uuid: str


async def crear_linea(
    conexion: asyncpg.Connection,
    agencia_uuid: str,
    solicitante_uuid: str,
    persona_uuid: str | None,
    estado: str = "pendiente",
    articulo_uuid: str | None = None,
) -> LineaCreada:
    """Una solicitud de una sola línea, en el estado que se pida.

    `persona_uuid` es quien va a recibir el equipo. Puede ir a None: es el caso
    del líder que pide para sí mismo.
    """
    articulo_uuid = articulo_uuid or await algun_articulo(conexion, agencia_uuid)
    solicitud_uuid = str(_uuid.uuid4())
    await conexion.execute(
        f"""
        INSERT INTO {ESQUEMA}.solicitud
            (uuid, referencia, usuario_uuid, agencia_uuid, fecha_solicitud)
        VALUES ($1, $2, $3, $4, NOW())
        """,
        solicitud_uuid,
        f"REF-{sufijo()}",
        solicitante_uuid,
        agencia_uuid,
    )
    linea_uuid = str(_uuid.uuid4())
    await conexion.execute(
        f"""
        INSERT INTO {ESQUEMA}.solicitud_detalle
            (uuid, solicitud_uuid, articulo_uuid, estado_uuid, persona_uuid, cantidad)
        VALUES ($1, $2, $3, $4, $5, 1)
        """,
        linea_uuid,
        solicitud_uuid,
        articulo_uuid,
        await uuid_estado_solicitud(conexion, estado),
        persona_uuid,
    )
    return LineaCreada(linea_uuid, solicitud_uuid, articulo_uuid)


async def poner_articulo_en(
    conexion: asyncpg.Connection, articulo_uuid: str, codigo_estado: str
) -> None:
    """Coloca el artículo en un estado del catálogo, por su código estable.

    Hace falta porque varias transiciones lo exigen: `devolver_a_disponibles`
    solo mueve lo que estaba «en uso», y un artículo cualquiera de la base
    puede estar en cualquier sitio. Se escribe por SQL directo a propósito —
    montar el escenario no debe pasar por las mismas guardas que la prueba
    quiere comprobar.
    """
    estado = await conexion.fetchval(
        f"SELECT uuid_estado FROM {ESQUEMA}.estado WHERE codigo = $1", codigo_estado
    )
    assert estado is not None, f"el catálogo de estados no tiene «{codigo_estado}»"
    await conexion.execute(
        f"UPDATE {ESQUEMA}.articulo SET uuid_estado = $2 WHERE uuid = $1",
        articulo_uuid,
        estado,
    )


@dataclass(frozen=True)
class Equipo:
    """Un líder con su cuadrilla y, si se pide, gente dentro.

    Es el montaje que repiten casi todas las pruebas, así que vive aquí una vez.
    """

    usuario_uuid: str
    lider_uuid: str
    cuadrilla_uuid: str
    personas: tuple[str, ...]


async def montar_equipo(
    conexion: asyncpg.Connection,
    agencia_uuid: str,
    integrantes: int = 0,
    lider_activo: bool = True,
    cuadrilla_activa: bool = True,
) -> Equipo:
    usuario_uuid = await crear_usuario(conexion, agencia_uuid)
    lider_uuid = await crear_lider(conexion, usuario_uuid, activo=lider_activo)
    cuadrilla_uuid = await crear_cuadrilla(
        conexion, lider_uuid, activa=cuadrilla_activa
    )
    personas = tuple(
        [await crear_persona(conexion, cuadrilla_uuid) for _ in range(integrantes)]
    )
    return Equipo(usuario_uuid, lider_uuid, cuadrilla_uuid, personas)
