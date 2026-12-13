"""Service de artículo — validación cruzada payload ↔ bodega ↔ categoría."""

import json
import uuid
from typing import Any

import asyncpg

from app.core.catalogo import es_estado_de_prestamo
from app.core.exceptions import (
    AppError,
    ArticuloAgenciaInvalidaError,
    ArticuloDuplicadoError,
    ArticuloRelacionInvalidaError,
    RecursoNoEncontradoError,
)
from app.core.tenant import assert_agencia_propia
from app.repositories.agencia_repository import AgenciaRepository
from app.repositories.articulo_imagen_repository import (
    ArticuloImagenRepository,
    url_imagen,
)
from app.repositories.articulo_repository import ArticuloRepository
from app.repositories.bodega_repository import BodegaRepository
from app.repositories.categoria_repository import CategoriaRepository
from app.repositories.estado_inicial_articulo_repository import (
    EstadoInicialArticuloRepository,
)
from app.repositories.estado_repository import EstadoRepository
from app.repositories.subcategoria_repository import SubcategoriaRepository
from app.schemas.articulo import (
    ArticuloCreate,
    ArticuloResponse,
    ArticuloUpdate,
    uuids_de_incluidos,
)
from app.schemas.usuario import UsuarioEnSesion
from app.services.articulo_imagen import decodificar


async def _validar_agencia_articulo(
    conn: asyncpg.Connection,
    agencia_uuid: str,
    bodega_uuid: str,
    subcategoria_uuid: str,
) -> None:
    bodega = await BodegaRepository(conn).obtener_por_uuid(bodega_uuid)
    if bodega is None:
        raise RecursoNoEncontradoError(f"No existe bodega con uuid {bodega_uuid}")

    subcategoria = await SubcategoriaRepository(conn).obtener_por_uuid(subcategoria_uuid)
    if subcategoria is None:
        raise RecursoNoEncontradoError(
            f"No existe subcategoría con uuid {subcategoria_uuid}"
        )

    categoria_agencia_uuid = await CategoriaRepository(conn).obtener_agencia_uuid(
        subcategoria.categoria_uuid
    )
    if categoria_agencia_uuid is None:
        raise RecursoNoEncontradoError(
            f"No existe categoría para subcategoría {subcategoria_uuid}"
        )

    if (
        bodega.agencia_uuid != categoria_agencia_uuid
        or agencia_uuid != categoria_agencia_uuid
    ):
        raise ArticuloAgenciaInvalidaError()


class EstadoBajoPrestamoError(AppError):
    """El estado de inventario lo manda el préstamo, no la pantalla de edición."""

    status_code = 409
    code = "ESTADO_BAJO_PRESTAMO"


async def _validar_uuid_estado(conn: asyncpg.Connection, uuid_estado: str) -> None:
    estado = await EstadoRepository(conn).obtener_por_uuid(uuid_estado)
    if estado is None:
        raise RecursoNoEncontradoError(f"No existe estado con uuid {uuid_estado}")


async def _validar_cambio_de_estado(
    conn: asyncpg.Connection, estado_actual_uuid: str, uuid_estado_nuevo: str
) -> None:
    """Impide editar a mano el estado de un artículo comprometido en un préstamo.

    Se bloquean las dos direcciones:

    - **Salir** de Reservado o En uso. Es lo que rompía la comunicación entre
      roles: bodega editaba a Disponibles un equipo que un líder tenía en la
      calle, y el inventario pasaba a decir «disponible» mientras la línea de
      préstamo seguía viva. El artículo se ofrecía a otro y quedaban dos
      personas con derecho al mismo equipo.
    - **Entrar** a Reservado o En uso. Esos estados los escribe
      `reserva_repository` en cada hito del préstamo; ponerlos a mano crearía un
      artículo «en uso» sin ninguna línea detrás, invisible para todos.

    Mantención, chatarra y no disponible se siguen editando con libertad: son
    decisiones de bodega, no consecuencias de un préstamo.
    """
    if estado_actual_uuid == uuid_estado_nuevo:
        return

    repo = EstadoRepository(conn)
    actual = await repo.obtener_por_uuid(estado_actual_uuid)
    if actual is not None and es_estado_de_prestamo(actual.codigo):
        raise EstadoBajoPrestamoError(
            f"El artículo está «{actual.estado}» por un préstamo en curso. "
            "Resuelve la devolución en Movimientos; su estado no se edita aquí."
        )

    nuevo = await repo.obtener_por_uuid(uuid_estado_nuevo)
    if nuevo is not None and es_estado_de_prestamo(nuevo.codigo):
        raise EstadoBajoPrestamoError(
            f"«{nuevo.estado}» lo asigna el flujo de préstamo, no la edición del artículo."
        )


async def _validar_uuid_estado_inicial(
    conn: asyncpg.Connection, uuid_estado_inicial: str
) -> None:
    estado = await EstadoInicialArticuloRepository(conn).obtener_por_uuid(
        uuid_estado_inicial
    )
    if estado is None:
        raise RecursoNoEncontradoError(
            f"No existe estado inicial con uuid {uuid_estado_inicial}"
        )


def _kwargs_ficha(payload: ArticuloCreate | ArticuloUpdate) -> dict:
    return {
        "marca": payload.marca,
        "modelo": payload.modelo,
        "anio": payload.anio,
        "color": payload.color,
        "especificacion": payload.especificacion,
        "condiciones": payload.condiciones,
        "incluidos": payload.incluidos,
    }


def _incluidos_de_fila(fila: dict[str, Any]) -> dict[str, Any]:
    raw = fila.get("incluidos")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else {}
    return {}


async def _validar_miembros_kit(
    repo: ArticuloRepository,
    *,
    agencia_uuid: str,
    hijos: list[str],
    padre_uuid: str | None,
    relacion_permitida: str | None,
) -> None:
    filas = await repo.listar_campos_kit(hijos)
    por_uuid = {f["uuid"]: f for f in filas}
    for hijo_uuid in hijos:
        if padre_uuid and hijo_uuid == padre_uuid:
            raise ArticuloRelacionInvalidaError(
                "Un artículo no puede incluirse a sí mismo."
            )
        fila = por_uuid.get(hijo_uuid)
        if fila is None:
            raise RecursoNoEncontradoError(
                f"No existe el artículo incluido {hijo_uuid}"
            )
        if fila["agencia_uuid"] != agencia_uuid:
            raise ArticuloRelacionInvalidaError(
                f"El artículo «{fila['nombre']}» no pertenece a la misma agencia."
            )
        rel_hijo = fila.get("uuid_relacion")
        if rel_hijo and rel_hijo != relacion_permitida:
            raise ArticuloRelacionInvalidaError(
                f"El artículo «{fila['nombre']}» ya pertenece a otro equipo."
            )
        if uuids_de_incluidos(_incluidos_de_fila(fila)):
            raise ArticuloRelacionInvalidaError(
                f"El artículo «{fila['nombre']}» ya es un equipo con accesorios."
            )


async def _vincular_kit(
    repo: ArticuloRepository,
    *,
    padre_uuid: str,
    uuid_relacion: str,
    hijos: list[str],
) -> None:
    await repo.set_uuid_relacion(padre_uuid, uuid_relacion)
    await repo.set_uuid_relacion_lote(hijos, uuid_relacion)
    await repo.desvincular_hijos_excepto(uuid_relacion, padre_uuid, hijos)


async def _aplicar_imagen_opcional(
    conn: asyncpg.Connection,
    articulo: ArticuloResponse,
    imagen: str | None,
) -> ArticuloResponse:
    """None no la toca, '' la quita y un data URL la pone o la reemplaza."""
    if imagen is None:
        return articulo
    repo = ArticuloImagenRepository(conn)
    texto = imagen.strip()
    if not texto:
        await repo.quitar(articulo.uuid)
        return articulo.model_copy(update={"imagen_url": None})
    version = await repo.guardar(articulo.uuid, decodificar(texto))
    return articulo.model_copy(
        update={"imagen_url": url_imagen(articulo.uuid, version)}
    )


async def _insertar_articulo(
    repo: ArticuloRepository,
    payload: ArticuloCreate,
    codigo: str,
    hijos: list[str],
) -> ArticuloResponse:
    uuid_relacion = str(uuid.uuid4()) if hijos else None
    articulo = await repo.crear(
        codigo=codigo,
        nombre=payload.nombre,
        numero_serie=payload.numero_serie,
        subcategoria_uuid=payload.subcategoria_uuid,
        bodega_uuid=payload.bodega_uuid,
        agencia_uuid=payload.agencia_uuid,
        uuid_estado=payload.uuid_estado,
        uuid_estado_inicial_articulo=payload.uuid_estado_inicial_articulo,
        uuid_relacion=uuid_relacion,
        **_kwargs_ficha(payload),
    )
    if hijos and uuid_relacion:
        await _vincular_kit(
            repo,
            padre_uuid=articulo.uuid,
            uuid_relacion=uuid_relacion,
            hijos=hijos,
        )
        articulo = await repo.obtener_por_uuid(articulo.uuid)
        assert articulo is not None
    return await _aplicar_imagen_opcional(repo.conn, articulo, payload.imagen)


async def crear_articulo(
    conn: asyncpg.Connection, payload: ArticuloCreate, usuario: UsuarioEnSesion
) -> ArticuloResponse:
    assert_agencia_propia(usuario, payload.agencia_uuid)
    nuevo_estado = await EstadoRepository(conn).obtener_por_uuid(payload.uuid_estado)
    if nuevo_estado is not None and es_estado_de_prestamo(nuevo_estado.codigo):
        raise EstadoBajoPrestamoError(
            f"Un artículo nuevo no puede nacer «{nuevo_estado.estado}»: "
            "ese estado lo asigna el flujo de préstamo."
        )
    await _validar_agencia_articulo(
        conn, payload.agencia_uuid, payload.bodega_uuid, payload.subcategoria_uuid
    )
    await _validar_uuid_estado(conn, payload.uuid_estado)
    await _validar_uuid_estado_inicial(conn, payload.uuid_estado_inicial_articulo)

    repo = ArticuloRepository(conn)
    hijos = uuids_de_incluidos(payload.incluidos)
    if hijos:
        await _validar_miembros_kit(
            repo,
            agencia_uuid=payload.agencia_uuid,
            hijos=hijos,
            padre_uuid=None,
            relacion_permitida=None,
        )

    codigo = payload.codigo
    if not codigo:
        agencia = await AgenciaRepository(conn).obtener_por_uuid(payload.agencia_uuid)
        prefijo = (agencia.codigo if agencia and agencia.codigo else None) or "EQ"
        ultimo_error: ArticuloDuplicadoError | None = None
        for _ in range(5):
            codigo = await repo.generar_codigo(payload.agencia_uuid, prefijo)
            try:
                async with conn.transaction():
                    return await _insertar_articulo(repo, payload, codigo, hijos)
            except ArticuloDuplicadoError as exc:
                ultimo_error = exc
                continue
        if ultimo_error is not None:
            raise ultimo_error
        raise ArticuloDuplicadoError("No se pudo asignar un código único al artículo.")

    async with conn.transaction():
        return await _insertar_articulo(repo, payload, codigo, hijos)


async def actualizar_articulo(
    conn: asyncpg.Connection,
    articulo_uuid: str,
    payload: ArticuloUpdate,
    usuario: UsuarioEnSesion,
) -> ArticuloResponse | None:
    # El destino se valida antes de tocar BD; el origen justo después de leerlo.
    assert_agencia_propia(usuario, payload.agencia_uuid)
    await _validar_agencia_articulo(
        conn, payload.agencia_uuid, payload.bodega_uuid, payload.subcategoria_uuid
    )
    await _validar_uuid_estado(conn, payload.uuid_estado)
    await _validar_uuid_estado_inicial(conn, payload.uuid_estado_inicial_articulo)

    repo = ArticuloRepository(conn)
    actual = await repo.obtener_por_uuid(articulo_uuid)
    if actual is None:
        return None
    # Sin esto, un bodeguero podría "adoptar" un artículo ajeno mandando su
    # propia agencia en el payload: el destino sería válido y el origen nunca
    # se miraría.
    assert_agencia_propia(usuario, actual.agencia_uuid)
    await _validar_cambio_de_estado(conn, actual.uuid_estado, payload.uuid_estado)

    hijos = uuids_de_incluidos(payload.incluidos)
    era_padre = bool(uuids_de_incluidos(actual.incluidos))

    if hijos:
        relacion = actual.uuid_relacion or str(uuid.uuid4())
        await _validar_miembros_kit(
            repo,
            agencia_uuid=payload.agencia_uuid,
            hijos=hijos,
            padre_uuid=articulo_uuid,
            relacion_permitida=relacion,
        )
        async with conn.transaction():
            articulo = await repo.actualizar(
                articulo_uuid=articulo_uuid,
                nombre=payload.nombre,
                subcategoria_uuid=payload.subcategoria_uuid,
                bodega_uuid=payload.bodega_uuid,
                agencia_uuid=payload.agencia_uuid,
                uuid_estado=payload.uuid_estado,
                uuid_estado_inicial_articulo=payload.uuid_estado_inicial_articulo,
                **_kwargs_ficha(payload),
            )
            if articulo is None:
                return None
            await _vincular_kit(
                repo,
                padre_uuid=articulo_uuid,
                uuid_relacion=relacion,
                hijos=hijos,
            )
            articulo = await repo.obtener_por_uuid(articulo_uuid)
            assert articulo is not None
            return await _aplicar_imagen_opcional(conn, articulo, payload.imagen)

    async with conn.transaction():
        articulo = await repo.actualizar(
            articulo_uuid=articulo_uuid,
            nombre=payload.nombre,
            subcategoria_uuid=payload.subcategoria_uuid,
            bodega_uuid=payload.bodega_uuid,
            agencia_uuid=payload.agencia_uuid,
            uuid_estado=payload.uuid_estado,
            uuid_estado_inicial_articulo=payload.uuid_estado_inicial_articulo,
            **_kwargs_ficha(payload),
        )
        if articulo is None:
            return None
        if era_padre and actual.uuid_relacion:
            await repo.limpiar_relacion(actual.uuid_relacion)
            articulo = await repo.obtener_por_uuid(articulo_uuid)
            assert articulo is not None
        return await _aplicar_imagen_opcional(conn, articulo, payload.imagen)
