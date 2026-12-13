"""El empujón en tiempo real, y la propiedad por la que se eligió Postgres.

La razón de usar `LISTEN`/`NOTIFY` y no Redis no fue escalar: fue que **un
`NOTIFY` lanzado dentro de una transacción solo se entrega si esa transacción
termina bien**. Eso resuelve gratis el fantasma — que el líder reciba el aviso
de algo que luego se revirtió, vaya a mirar, y no encuentre nada.

Es una garantía de la base, no de nuestro código, así que hay que comprobarla
contra la base de verdad: un doble en Python la daría por buena sin ejecutarla.

Estas pruebas NO usan la fixture `conexion`, que vive dentro de una transacción
revertida a propósito: aquí hace falta commitear para ver si el aviso sale. Se
limpian solas.
"""

from __future__ import annotations

import asyncio

import asyncpg
import pytest

from app.core import avisos_vivos
from app.core.config import settings

ESQUEMA = settings.DB_SCHEMA


class Buzon:
    """Recoge lo que llegue por el canal."""

    def __init__(self) -> None:
        self.recibido: list[str] = []
        self.hay_algo = asyncio.Event()

    def __call__(self, _conn, _pid, _canal, carga: str) -> None:
        self.recibido.append(carga)
        self.hay_algo.set()

    async def esperar(self, segundos: float = 3.0) -> bool:
        try:
            await asyncio.wait_for(self.hay_algo.wait(), timeout=segundos)
            return True
        except TimeoutError:
            return False


async def _conectar() -> asyncpg.Connection:
    return await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=settings.DB_NAME,
        user=settings.DB_USER,
        password=settings.DB_PASSWORD,
    )


@pytest.fixture
async def buzon():
    """Una conexión escuchando el canal, con su propio buzón."""
    conn = await _conectar()
    caja = Buzon()
    await conn.add_listener(avisos_vivos.CANAL, caja)
    try:
        yield caja
    finally:
        await conn.remove_listener(avisos_vivos.CANAL, caja)
        await conn.close()


async def test_el_aviso_sale_cuando_la_transaccion_termina_bien(buzon: Buzon):
    emisor = await _conectar()
    try:
        async with emisor.transaction():
            await avisos_vivos.avisar(emisor, "11111111-1111-1111-1111-111111111111", "aprobacion")
        assert await buzon.esperar(), "el aviso no llegó tras el commit"
        assert "11111111" in buzon.recibido[0]
        assert "aprobacion" in buzon.recibido[0]
    finally:
        await emisor.close()


async def test_si_la_transaccion_revierte_el_aviso_no_sale(buzon: Buzon):
    """La propiedad que sostiene todo el diseño.

    Sin ella habría que escribir maquinaria de «empujar después del commit», y
    el hueco entre el commit y ese empujón sería un aviso perdido. Postgres lo
    hace por nosotros.
    """
    emisor = await _conectar()
    try:
        tr = emisor.transaction()
        await tr.start()
        await avisos_vivos.avisar(emisor, "22222222-2222-2222-2222-222222222222", "rechazo")
        await tr.rollback()

        assert not await buzon.esperar(1.5), (
            "salió un aviso de algo que se revirtió: el líder iría a mirar y no "
            "encontraría nada"
        )
    finally:
        await emisor.close()


async def test_el_aviso_lleva_el_destinatario_y_el_tipo_y_nada_mas(buzon: Buzon):
    """El socket nunca lleva datos: los permisos se aplican al consultar.

    Si el aviso llevara contenido, esa comprobación habría que repetirla en el
    camino del empujón.
    """
    import json

    emisor = await _conectar()
    try:
        async with emisor.transaction():
            await avisos_vivos.avisar(emisor, "33333333-3333-3333-3333-333333333333", "prorroga_aprobada")
        assert await buzon.esperar()
        datos = json.loads(buzon.recibido[0])
        assert set(datos) == {"usuario_uuid", "tipo"}
    finally:
        await emisor.close()


# --------------------------------------------------------------------------
# El registro en memoria
# --------------------------------------------------------------------------


class SocketFalso:
    def __init__(self) -> None:
        self.enviados: list[dict] = []

    async def send_json(self, mensaje: dict) -> None:
        self.enviados.append(mensaje)


def test_olvidar_el_ultimo_socket_borra_la_entrada_entera():
    """Sin esto el diccionario crecería para siempre.

    Guardaría la huella de cada usuario que alguna vez se conectó, aunque no
    quede ni un socket suyo abierto.
    """
    uno, otro = SocketFalso(), SocketFalso()
    avisos_vivos.registrar("u1", uno)
    avisos_vivos.registrar("u1", otro)
    assert avisos_vivos.cuantos_conectados() >= 2

    avisos_vivos.olvidar("u1", uno)
    assert "u1" in avisos_vivos._conectados
    avisos_vivos.olvidar("u1", otro)
    assert "u1" not in avisos_vivos._conectados


def test_olvidar_algo_que_no_esta_no_revienta():
    """Se llama desde un `finally`: si lanzara, taparía el error de verdad."""
    avisos_vivos.olvidar("no-existe", SocketFalso())


async def test_un_socket_roto_no_impide_que_los_demas_reciban():
    """Perder un empujón cuesta el siguiente sondeo; tumbar el listener dejaría
    a TODO el proceso sin tiempo real."""

    class SocketRoto:
        async def send_json(self, _mensaje: dict) -> None:
            raise RuntimeError("cerrado sin avisar")

    sano = SocketFalso()
    avisos_vivos.registrar("u2", SocketRoto())
    avisos_vivos.registrar("u2", sano)
    try:
        await avisos_vivos._al_recibir(
            None, 0, avisos_vivos.CANAL,
            '{"usuario_uuid": "u2", "tipo": "aprobacion"}',
        )
        assert sano.enviados == [{"tipo": "aprobacion"}]
    finally:
        avisos_vivos._conectados.pop("u2", None)


async def test_una_carga_con_formato_raro_no_tumba_el_listener():
    await avisos_vivos._al_recibir(None, 0, avisos_vivos.CANAL, "esto no es json")
    await avisos_vivos._al_recibir(None, 0, avisos_vivos.CANAL, '{"falta": "el uuid"}')


# --------------------------------------------------------------------------
# El empujón a bodega, que no va a una persona sino a una cola
# --------------------------------------------------------------------------


async def test_el_aviso_a_bodega_llega_a_su_agencia_y_no_a_otra(buzon: Buzon):
    """Bodega no recibe filas: recibe un «vuelve a preguntar».

    Su campana deriva de la cola de solicitudes, así que no hay nada que
    escribirle. Pero el empujón va vacío, y eso sirve igual — no le importa de
    dónde saque los datos la campana que lo recibe.
    """
    import json

    emisor = await _conectar()
    try:
        async with emisor.transaction():
            await avisos_vivos.avisar_a_bodega(
                emisor, "44444444-4444-4444-4444-444444444444", "solicitud_nueva"
            )
        assert await buzon.esperar()
        datos = json.loads(buzon.recibido[0])
        assert datos == {
            "agencia_uuid": "44444444-4444-4444-4444-444444444444",
            "tipo": "solicitud_nueva",
        }
    finally:
        await emisor.close()


async def test_el_reparto_distingue_persona_de_bodega():
    """Un mismo canal, dos clases de destinatario.

    Sin esta distinción, un aviso dirigido a una bodega no encontraría a nadie
    —buscaría un usuario con ese uuid— y se perdería en silencio.
    """
    de_persona, de_bodega = SocketFalso(), SocketFalso()
    avisos_vivos.registrar("u9", de_persona)
    avisos_vivos.registrar("u9", de_bodega, agencia_uuid="ag9")
    try:
        await avisos_vivos._al_recibir(
            None, 0, avisos_vivos.CANAL,
            '{"agencia_uuid": "ag9", "tipo": "solicitud_nueva"}',
        )
        assert de_bodega.enviados == [{"tipo": "solicitud_nueva"}]
        # El de persona también está en «ag9» porque comparte usuario en esta
        # prueba; lo que importa es que el reparto por agencia encontró a alguien.
        assert avisos_vivos._bodega.get("ag9")
    finally:
        avisos_vivos.olvidar("u9", de_persona)
        avisos_vivos.olvidar("u9", de_bodega)
        assert not avisos_vivos._bodega.get("ag9"), "la agencia quedó con restos"


async def test_un_aviso_sin_destinatario_no_tumba_el_listener():
    """Ni usuario ni agencia: se descarta con un aviso en el log."""
    await avisos_vivos._al_recibir(
        None, 0, avisos_vivos.CANAL, '{"tipo": "solicitud_nueva"}'
    )


# --------------------------------------------------------------------------
# La regla, en las dos direcciones
# --------------------------------------------------------------------------
#
#   el líder emite  ->  se enteran bodega y administración
#   bodega emite    ->  se entera el líder
#
# Es simétrica a propósito: quien pide algo tiene derecho a saber qué pasó con
# ello, y quien tiene que decidir tiene derecho a saber que le llegó.


def test_pedir_un_traspaso_avisa_a_bodega():
    """La cuarta cosa que el líder deja esperando una decisión de bodega.

    Al desvincular a un integrante con equipos, el líder puede pedir que pasen
    a otro. Eso crea una `reasignacion` pendiente que bodega tiene que aprobar
    o rechazar — pero durante un tiempo NADIE se lo dijo: el traspaso aparecía
    en su pantalla solo si entraba a mirar.

    La renovación con destino «reasignar» NO entra aquí, y es a propósito: ese
    traspaso nace cuando bodega entrega el reemplazo, o sea de su propia acción.
    Avisarle de lo que acaba de hacer sería ruido.
    """
    import inspect

    from app.api.v1.endpoints import asignacion as EP

    fuente = inspect.getsource(EP.desvincular_persona)
    assert "avisar_a_bodega" in fuente, (
        "desvincular con traspaso deja algo esperando a bodega y no la avisa"
    )
    # DENTRO de la transaccion: si la desvinculacion se revierte, Postgres
    # descarta el NOTIFY solo. Fuera, bodega correria a mirar algo que no paso.
    assert fuente.index("async with conn.transaction()") < fuente.index(
        "avisar_a_bodega"
    ), "el aviso quedo fuera de la transaccion: se emitiria aunque falle"


def test_las_tres_emisiones_del_lider_avisan_a_bodega():
    """Levantar solicitud, pedir prórroga y pedir devolución.

    Las tres ponen algo en la cola de bodega esperando una decisión. Durante un
    tiempo solo avisaba la primera: bodega se enteraba de las otras dos por el
    sondeo, hasta 45 s tarde, mientras que abrir la pantalla se las enseñaba al
    instante.

    Se comprueba leyendo el código y no ejecutando porque son tres flujos con
    montajes muy distintos; lo que importa aquí es que ninguno se quede fuera
    cuando alguien añada el cuarto.
    """
    import inspect

    from app.services import solicitud_service as SS

    for nombre in ("crear_solicitud", "prorrogar_linea", "solicitar_devolucion"):
        fuente = inspect.getsource(getattr(SS, nombre))
        assert "avisar_a_bodega" in fuente, (
            f"«{nombre}» pone algo en la cola de bodega y no la avisa"
        )


def test_todo_lo_que_decide_bodega_avisa_al_lider():
    """La otra dirección. Cada decisión escribe una fila, y escribirla avisa.

    El `NOTIFY` viaja dentro de `NotificacionRepository.crear`, así que basta
    con que la decisión escriba su aviso para que el líder se entere.
    """
    import inspect

    from app.api.v1.endpoints import asignacion as EP_ASIG
    from app.services import solicitud_service as SS

    decisiones_de_bodega = [
        (SS, "aprobar_linea"),
        (SS, "rechazar_linea"),
        (SS, "confirmar_prorroga"),
        (SS, "rechazar_prorroga"),
        (SS, "confirmar_devolucion"),
        (SS, "rechazar_devolucion"),
        (EP_ASIG, "aprobar_reasignacion"),
        (EP_ASIG, "rechazar_reasignacion"),
    ]
    for modulo, nombre in decisiones_de_bodega:
        fuente = inspect.getsource(getattr(modulo, nombre))
        assert "NotificacionRepository" in fuente, (
            f"«{nombre}» decide algo que el líder pidió y no le avisa"
        )


# --------------------------------------------------------------------------
# La escucha se recupera sola
# --------------------------------------------------------------------------


async def _hasta(condicion, segundos: float = 5.0) -> bool:
    for _ in range(int(segundos / 0.05)):
        if condicion():
            return True
        await asyncio.sleep(0.05)
    return False


async def test_si_se_corta_la_escucha_se_recupera_sola(monkeypatch):
    """Un reinicio de Postgres dejaba el tiempo real apagado para siempre."""
    monkeypatch.setattr(avisos_vivos, "ESPERAS_S", (0.1,))
    socket = SocketFalso()
    avisos_vivos.registrar("u-corte", socket)
    emisor = await _conectar()
    await avisos_vivos.empezar_a_escuchar()
    try:
        primera = avisos_vivos._escucha
        await emisor.execute(
            "SELECT pg_terminate_backend($1)", primera.get_server_pid()
        )
        assert await _hasta(
            lambda: avisos_vivos.escuchando() and avisos_vivos._escucha is not primera
        ), "no volvió a conectarse"
        # Al volver, todos miran de nuevo: lo publicado en el corte se perdió.
        assert await _hasta(lambda: {"tipo": "novedad"} in socket.enviados)

        await avisos_vivos.avisar(emisor, "u-corte", "aprobacion")
        assert await _hasta(lambda: {"tipo": "aprobacion"} in socket.enviados)
    finally:
        await avisos_vivos.dejar_de_escuchar()
        avisos_vivos.olvidar("u-corte", socket)
        await emisor.close()
    assert not avisos_vivos.escuchando()


async def test_si_la_base_no_esta_al_arrancar_se_sigue_intentando(monkeypatch):
    monkeypatch.setattr(avisos_vivos, "ESPERAS_S", (0.1,))
    abrir, intentos = avisos_vivos._abrir_escucha, []

    async def falla_dos_veces(perdida):
        intentos.append(1)
        if len(intentos) < 3:
            raise OSError("la base aún no responde")
        return await abrir(perdida)

    monkeypatch.setattr(avisos_vivos, "_abrir_escucha", falla_dos_veces)
    await avisos_vivos.empezar_a_escuchar()
    try:
        assert not avisos_vivos.escuchando()
        assert await _hasta(avisos_vivos.escuchando)
    finally:
        await avisos_vivos.dejar_de_escuchar()


async def test_irse_no_deja_un_error_en_el_log(monkeypatch):
    """Cada pestaña cerrada dejaba un «Task exception was never retrieved»."""
    import gc
    from types import SimpleNamespace

    from fastapi import WebSocketDisconnect

    from app.api.v1.endpoints import ws_notificacion

    class SocketQueSeVa(SocketFalso):
        async def accept(self) -> None: ...

        async def receive_text(self) -> str:
            raise WebSocketDisconnect(1001)

    async def quien(_ws):
        return SimpleNamespace(
            uuid="u-ida", correo="x@example.com", rol="lider", agencia_uuid=None
        )

    monkeypatch.setattr(ws_notificacion, "usuario_del_socket", quien)
    monkeypatch.setattr(ws_notificacion, "segundos_hasta_caducar", lambda _ws: 60)
    quejas: list[dict] = []
    asyncio.get_running_loop().set_exception_handler(lambda _l, c: quejas.append(c))

    await ws_notificacion.notificaciones_en_vivo(SocketQueSeVa())
    await asyncio.sleep(0)
    gc.collect()

    assert quejas == []
    assert "u-ida" not in avisos_vivos._conectados
