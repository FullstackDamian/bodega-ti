"""Punto de entrada de la API — BodegaTI."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.endpoints import (
    agencia,
    articulo,
    asignacion,
    auth,
    bodega,
    categoria,
    categoria_arbol,
    estado,
    estado_inicial_articulo,
    notificacion,
    rol,
    solicitud,
    subcategoria,
    ubicacion,
    usuario,
    ws_notificacion,
)
from app.core import avisos_vivos
from app.core.config import settings
from app.core.exceptions import registrar_exception_handlers
from app.db.db_manager import cerrar_pool, crear_pool, get_pool
from app.services import planificador_plazos
from app.services.devolucion_storage import images_root

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await crear_pool()
    images_root()  # asegura public/images del frontend
    # El canal por el que los procesos se avisan entre sí de que hay algo nuevo.
    # Si no puede abrirse, la app arranca igual y los avisos llegan por sondeo:
    # caerse al arrancar por no poder acelerar algo sería cambiar una
    # degradación por una caída.
    await avisos_vivos.empezar_a_escuchar()

    # Los avisos de plazo. Son los dos únicos que no nacen de que alguien pulse
    # algo, sino de que pasa el tiempo, así que necesitan a alguien mirando el
    # reloj. Va como tarea de fondo y no como proceso aparte porque el trabajo
    # es minúsculo —una consulta por hora— y un contenedor más habría que
    # desplegarlo, vigilarlo y explicarlo.
    #
    # `pg_try_advisory_lock` dentro del barrido protege de que varios workers
    # avisen dos veces del mismo equipo, así que esto sigue siendo correcto si
    # algún día `workers` deja de ser 1.
    # `get_pool().acquire` y NO la dependencia `get_connection`: esa lleva un
    # `asyncio.timeout(5)` pensado para peticiones HTTP —donde esperar mas es
    # peor que fallar— y ademas es un generador de FastAPI, no un contexto.
    tarea_plazos = asyncio.create_task(
        planificador_plazos.bucle(lambda: get_pool().acquire())
    )

    yield

    # Orden importante: primero la tarea de fondo, luego los sockets, luego el
    # listener, y el pool al final. Cada uno usa lo anterior: cancelar el bucle
    # después de cerrar el pool le dejaría intentando conectarse a la nada.
    tarea_plazos.cancel()
    with suppress(asyncio.CancelledError):
        await tarea_plazos
    # Un socket abierto bloquea el apagado ordenado —y con él la recarga en
    # caliente y los despliegues—, así que se sueltan antes que nada.
    await avisos_vivos.cerrar_todos()
    await avisos_vivos.dejar_de_escuchar()
    await cerrar_pool()


app = FastAPI(
    title="BodegaTI API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Auth-Retry"],
)

registrar_exception_handlers(app)

API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(rol.router, prefix=API_PREFIX)
app.include_router(agencia.router, prefix=API_PREFIX)
app.include_router(bodega.router, prefix=API_PREFIX)
app.include_router(categoria.router, prefix=API_PREFIX)
app.include_router(categoria_arbol.router, prefix=API_PREFIX)
app.include_router(subcategoria.router, prefix=API_PREFIX)
app.include_router(estado.router, prefix=API_PREFIX)
app.include_router(estado_inicial_articulo.router, prefix=API_PREFIX)
app.include_router(articulo.router, prefix=API_PREFIX)
app.include_router(usuario.router, prefix=API_PREFIX)
app.include_router(solicitud.router, prefix=API_PREFIX)
app.include_router(ubicacion.router, prefix=API_PREFIX)
# Dominio de asignación: tres routers en un archivo (líderes, cuadrillas, personas)
# más el catálogo de tipos que alimenta el selector del formulario.
app.include_router(asignacion.router_tipos, prefix=API_PREFIX)
app.include_router(asignacion.router_lideres, prefix=API_PREFIX)
app.include_router(asignacion.router_cuadrillas, prefix=API_PREFIX)
app.include_router(asignacion.router_personas, prefix=API_PREFIX)
app.include_router(asignacion.router_reasignaciones, prefix=API_PREFIX)
# La campana. Cada usuario ve solo la suya, así que no lleva filtro de rol.
app.include_router(notificacion.router, prefix=API_PREFIX)
# El socket va SIN el prefijo de la API: no es una ruta REST versionada, y
# tenerlo aparte deja que el proxy inverso lo trate distinto —los upgrades
# necesitan su propia entrada—.
app.include_router(ws_notificacion.router)

# Fotos runtime (artículos / devoluciones). ng serve no siempre sirve
# archivos escritos después de arrancar; el front proxea /images → aquí.
_images_dir = images_root()
app.mount(
    "/images",
    StaticFiles(directory=str(_images_dir)),
    name="images",
)


@app.get("/health", tags=["health"])
async def health_check():
    """Estado del proceso, con lo que hace falta para diagnosticarlo de verdad.

    `sockets_vivos` cuenta las conexiones de notificaciones en vivo abiertas
    contra ESTE proceso. Es un número, sin nombres ni datos de nadie.

    Existe porque comprobar si el empujón en vivo llega era imposible desde
    fuera: el navegador refresca por su cuenta cada pocos segundos, así que ver
    peticiones nuevas no prueba nada, y `cuantos_conectados()` llevaba desde su
    nacimiento con el comentario «para el health check» sin que nadie lo hubiera
    conectado al health check.

    `escuchando` dice si la conexión dedicada al LISTEN sigue en pie. Si se cae,
    los avisos siguen llegando por sondeo —degradado, no roto— y este campo es
    la única forma de enterarse.
    """
    return {
        "status": "ok",
        "sockets_vivos": avisos_vivos.cuantos_conectados(),
        "escuchando": avisos_vivos.escuchando(),
    }
