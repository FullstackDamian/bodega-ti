"""A qué manos llega el equipo, según el papel que se firma.

POR QUÉ EXISTEN ESTAS PRUEBAS. El acta de préstamo imprimía el nombre del
líder en DOS rayas de firma —«Responsable del elemento» y «Usuario del
elemento»— con la misma cadena en las dos. Un equipo que acababa en manos de
una integrante salía en el papel a nombre del líder, firmado por el líder, sin
que ella apareciera en ningún sitio. Si ese equipo se pierde, el documento
señala a la persona equivocada.

No era un descuido de etiquetas: `listar_lineas` no seleccionaba
`sd.persona_uuid` ni miraba `asignacion`, así que el renderizador **no tenía
ningún otro nombre que poner**. Por eso el arreglo trae datos nuevos y no solo
cambia cadenas.

QUÉ SE PRUEBA AQUÍ. Solo lógica pura: `_manos_de_caso` y `_firmas_de` no tocan
reportlab ni la base. Son las que deciden cuántas rayas salen y con qué nombre,
que es exactamente lo que se rompió. La consulta que las alimenta se prueba
aparte, contra la base de verdad.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.core.config import settings
from app.repositories.asignacion_repository import AsignacionRepository
from app.repositories.solicitud_repository import SolicitudRepository
from app.schemas.solicitud import LineaSolicitudResponse
from app.services.solicitud_documento_caso import (
    CasoDocumento,
    _firmas_de,
    _frase_manos,
    _grupos_de_firma,
    _manos_de_caso,
)
from tests import fabricas as F

ESQUEMA = settings.DB_SCHEMA
LIDER = "Daniela Espinosa"
AHORA = datetime.now().astimezone()
ANTES = AHORA - timedelta(days=10)


def _linea(**kw) -> LineaSolicitudResponse:
    base = dict(
        uuid="linea-1",
        articulo_uuid="art-1",
        estado_nombre="entregada",
        articulo_codigo="BOREAL-0001",
        articulo_nombre="iMac 12",
    )
    base.update(kw)
    return LineaSolicitudResponse(**base)


def _custodia(nombre: str, *, cerrada: datetime | None = None, uuid_="p1") -> dict:
    return {
        "persona_uuid": uuid_,
        "persona_nombre": nombre,
        "persona_rut": "12.345.678-9",
        "persona_cargo": "Técnico de terreno",
        "fecha_asignacion": ANTES,
        "fecha_retorno_lider": cerrada,
    }


def _manos(linea, custodia_info):
    return _manos_de_caso(CasoDocumento(linea=linea, custodia=custodia_info), lider=LIDER)


def test_el_equipo_se_queda_con_el_lider_y_hay_DOS_firmas():
    """El caso que hoy sale mal, y el que más se repite.

    Sin integrante no hay tercera mano. Antes se dibujaba una tercera raya con
    el nombre del líder repetido; ahora salen dos rayas más anchas y el papel
    lo DICE con letra, para que quien lo lea no crea que alguien se olvidó de
    firmar.
    """
    manos = _manos(_linea(fecha_entrega=AHORA), {"custodias": []})
    names, labels, _ = _firmas_de(manos)

    assert manos.fase == "lider"
    assert len(names) == 2, "una raya huérfana en un papel firmado es peor que una menos"
    assert [n for n in names].count(LIDER) == 1, (
        "el nombre del líder aparecía en dos rayas: como responsable y como usuario"
    )
    assert "usa el equipo" in labels[1]


def test_el_integrante_que_lo_tiene_es_quien_firma():
    """Lo que este arreglo existe para conseguir."""
    manos = _manos(_linea(fecha_entrega=AHORA), {"custodias": [_custodia("Catalina Soto")]})
    names, _, hints = _firmas_de(manos)

    assert manos.fase == "tiene"
    assert len(names) == 3
    assert names[2] == "Catalina Soto"
    assert names[2] != names[1], "las dos últimas rayas llevaban el mismo nombre"
    assert "12.345.678-9" in hints[2], "el RUT del integrante sí lo tenemos: va impreso"


def test_una_devolucion_pedida_no_borra_al_integrante():
    """El caso que convertía el fallo en cotidiano, no en una rareza de archivo.

    Al PEDIR la devolución la custodia del integrante se cierra en el acto. Si
    el documento solo mirara las custodias vivas, toda línea en
    `devolucion_solicitada` —un estado del día a día— se imprimiría como «se
    quedó con el líder», que es falso: ese equipo estuvo en otras manos y el
    papel es la única prueba de ello.
    """
    manos = _manos(
        _linea(estado_nombre="devolucion_solicitada", fecha_entrega=AHORA),
        {"custodias": [_custodia("Catalina Soto", cerrada=AHORA)]},
    )
    names, labels, _ = _firmas_de(manos)

    assert manos.fase == "tuvo"
    assert len(names) == 3 and names[2] == "Catalina Soto"
    assert "usó el equipo" in labels[2], "en pasado: ya no lo tiene"
    assert "conserva en su poder" not in _frase_manos(manos)


def test_antes_de_entregar_el_papel_habla_en_futuro():
    """Se puede imprimir para firmarlo EN el acto de entrega, y debe decirlo."""
    manos = _manos(
        _linea(estado_nombre="aprobada"),
        {"persona_uuid": "p1", "persona_nombre": "Catalina Soto", "custodias": []},
    )
    _, labels, _ = _firmas_de(manos)

    assert manos.fase == "previsto"
    assert "Recibirá" in labels[2]


def test_un_traspaso_deja_ver_las_dos_verdades():
    """Se pidió para una persona y acabó en otra: las dos son ciertas.

    El papel no elige una. Nombra a quien lo tiene —que es quien firma— y deja
    constancia de para quién se había pedido.
    """
    manos = _manos(
        _linea(fecha_entrega=AHORA),
        {
            "persona_uuid": "p1",
            "persona_nombre": "Ana Rojas",
            "custodias": [
                _custodia("Ana Rojas", cerrada=ANTES, uuid_="p1"),
                _custodia("Catalina Soto", uuid_="p2"),
            ],
        },
    )

    assert manos.integrante == "Catalina Soto", "firma quien lo tiene"
    assert manos.pedido_para == "Ana Rojas", "y se deja dicho para quién se pidió"


def test_equipos_a_manos_distintas_llevan_un_bloque_cada_uno():
    """Una solicitud puede repartirse entre dos personas."""
    a = _manos(_linea(fecha_entrega=AHORA), {"custodias": [_custodia("Ana Rojas", uuid_="p1")]})
    b = _manos(_linea(fecha_entrega=AHORA), {"custodias": [_custodia("Catalina Soto", uuid_="p2")]})

    assert len(_grupos_de_firma([a, b])) == 2
    assert len(_grupos_de_firma([a, a])) == 1, "mismo destino, un solo bloque"


def test_una_linea_rechazada_no_genera_firmas():
    """No hubo entrega: no hay cambio de manos que firmar."""
    manos = _manos(_linea(estado_nombre="rechazada"), {"custodias": []})

    assert manos.fase == "rechazado"
    assert _grupos_de_firma([manos]) == []


@pytest.mark.asyncio
async def test_custodia_para_documento_ve_la_viva_y_la_cerrada(conexion, agencia):
    """La consulta que alimenta todo lo de arriba, contra la base de verdad.

    Son las dos mitades y hay que verlas por separado: si solo trajera las
    custodias vivas, el acta de una devolución pedida mentiría.
    """
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    persona = equipo.personas[0]
    linea = await F.crear_linea(
        conexion, agencia, equipo.usuario_uuid, persona, "entregada"
    )
    repo = AsignacionRepository(conexion)
    custodia_uuid = await repo.crear(linea.linea_uuid, persona, "prueba")

    doc_repo = SolicitudRepository(conexion)
    datos = await doc_repo.custodia_para_documento(linea.solicitud_uuid)
    fila = datos[linea.linea_uuid]
    assert len(fila["custodias"]) == 1
    assert fila["custodias"][0]["fecha_retorno_lider"] is None, "está viva"

    await repo.marcar_retorno_lider(custodia_uuid, "devolución pedida")

    datos = await doc_repo.custodia_para_documento(linea.solicitud_uuid)
    fila = datos[linea.linea_uuid]
    assert len(fila["custodias"]) == 1, "la custodia cerrada NO desaparece"
    assert fila["custodias"][0]["fecha_retorno_lider"] is not None
