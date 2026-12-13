"""PDF responsiva de préstamo por solicitud — formato BodegaTI (con logo y fotos)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdfcanvas

from app.schemas.articulo import ArticuloResponse
from app.schemas.solicitud import LineaSolicitudResponse, SolicitudResponse
from app.services.devolucion_storage import images_root
from app.services.solicitud_documento import (
    BORDER,
    INK,
    MUTED,
    ROW_ALT,
    _clip,
    _draw_doc_footer,
    _estado_linea,
    _fmt_fecha,
    _fmt_plazo,
    _txt,
    _wrapped_lines,
)

_ASSETS_AGENCIAS = Path(__file__).resolve().parent.parent / "assets" / "agencias"
_LOGO_MARCA = _ASSETS_AGENCIAS / "logo.png"
_MARK_MARCA = _ASSETS_AGENCIAS / "marca.png"
_IMG_EXTS = {".jpg", ".jpeg", ".png", ".gif"}
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

_INCLUIDO_LABELS = {
    "cable_alimentacion": "Cable de alimentación",
    "teclado": "Teclado",
    "mouse": "Mouse",
    "monitor": "Monitor",
    "cargador_notebook": "Cargador notebook",
    "cargador": "Cargador",
}

_CONDICION_LABELS = {
    "condiciones_fisicas": "Condiciones físicas",
    "condiciones_esteticas": "Condiciones estéticas",
    "condiciones_funcionales": "Condiciones funcionales",
    "fallas_internas": "Fallas internas",
}

_SPEC_LABELS = {
    "procesador": "Procesador",
    "ram": "RAM",
    "almacenamiento": "Almacenamiento",
    "grafica": "Gráfica",
}

# Las normas nombran ahora a las DOS manos que pueden tener el equipo. Antes
# hablaban de «el colaborador», en singular, como si solo hubiera una — y por
# eso no decían nunca quién responde ante bodega cuando el equipo lo usa un
# integrante, que es la pregunta que el papel tiene que contestar.
_NORMAS_MARCA = (
    "El equipo y sus accesorios son propiedad de la agencia / BodegaTI y se "
    "entregan en calidad de préstamo temporal.",
    "El líder solicitante es el responsable del equipo ante bodega durante todo "
    "el préstamo, lo tenga él o un integrante a su cargo.",
    "Quien tenga el equipo debe resguardarlo, usarlo solo para labores "
    "autorizadas y reportar de inmediato daño, extravío o robo.",
    "No se debe instalar software no autorizado ni ceder el equipo a terceros. "
    "Cualquier cambio de manos entre integrantes lo autoriza bodega antes de "
    "producirse.",
    "Al término del préstamo el equipo se devuelve en bodega: el integrante lo "
    "devuelve a su líder y el líder lo devuelve en bodega, en condiciones "
    "equivalentes a las de entrega; la recepción la confirma el personal de "
    "bodega.",
    "La aceptación de este documento implica conocimiento de estas normas.",
)


@dataclass
class CasoDocumento:
    """Un caso = una línea de solicitud enriquecida con ficha y evidencia visual."""

    linea: LineaSolicitudResponse
    articulo: ArticuloResponse | None = None
    foto_articulo: Path | None = None
    fotos_devolucion: list[Path] = field(default_factory=list)
    # Fila de `custodia_para_documento`, con su lista "custodias". Es de donde
    # sale a qué manos llegó el equipo; sin ella el documento solo conoce al
    # líder y por eso repetía su nombre en dos rayas de firma.
    custodia: dict | None = None


def _path_foto_articulo(articulo_uuid: str) -> Path | None:
    dest = images_root() / "articulos" / articulo_uuid
    if not dest.is_dir():
        return None
    for path in sorted(dest.iterdir()):
        if path.is_file() and path.suffix.lower() in _IMG_EXTS:
            return path
    return None


def _paths_fotos_devolucion(linea_uuid: str) -> list[Path]:
    dest = images_root() / "devoluciones" / linea_uuid
    if not dest.is_dir():
        return []
    return [
        p
        for p in sorted(dest.iterdir())
        if p.is_file() and p.suffix.lower() in _IMG_EXTS
    ]


def construir_casos(
    solicitud: SolicitudResponse,
    articulos_por_uuid: dict[str, ArticuloResponse],
    custodia_por_linea: dict[str, dict] | None = None,
) -> list[CasoDocumento]:
    casos: list[CasoDocumento] = []
    for linea in solicitud.lineas:
        art = articulos_por_uuid.get(linea.articulo_uuid)
        casos.append(
            CasoDocumento(
                linea=linea,
                articulo=art,
                foto_articulo=_path_foto_articulo(linea.articulo_uuid),
                fotos_devolucion=_paths_fotos_devolucion(linea.uuid),
                custodia=(custodia_por_linea or {}).get(linea.uuid),
            )
        )
    return casos


# ---------------------------------------------------------------------------
# A QUÉ MANOS LLEGA EL EQUIPO
#
# Todo lo de este bloque es lógica pura: ni toca el canvas ni la base. Es lo
# que decide cuántas firmas salen y con qué nombre, y por eso es lo que se
# prueba. Antes esta decisión no existía: el documento imprimía el nombre del
# líder en dos rayas distintas —como responsable Y como usuario— aunque el
# equipo estuviera en manos de otra persona. No era un descuido, era que el
# renderizador no tenía ningún otro nombre que poner.
#
# Recordatorio del modelo, que es lo que hace esto menos obvio de lo que
# parece: el LÍDER no es una fila de `persona`. Cuando el equipo se queda con
# él NO existe fila en `asignacion`. Que no haya custodia no es un dato que
# falte: es la afirmación de que no hay tercera mano.
# ---------------------------------------------------------------------------

_FASE_TIENE = "tiene"
_FASE_TUVO = "tuvo"
_FASE_LIDER = "lider"
_FASE_PREVISTO = "previsto"
_FASE_PREVISTO_LIDER = "previsto_lider"
_FASE_RECHAZADO = "rechazado"

# Si hubo custodia pero la ficha no trae nombre, se conserva la tercera raya y
# se dice que falta la ficha. Degradar a «dos manos» afirmaría algo falso.
_SIN_FICHA = "Integrante (ficha no disponible)"


@dataclass(frozen=True)
class ManosCaso:
    """A qué manos llega ESTA línea. Se DERIVA de la custodia, no se duplica."""

    fase: str
    lider: str
    integrante: str | None = None
    integrante_uuid: str | None = None
    integrante_rut: str | None = None
    integrante_cargo: str | None = None
    desde: datetime | None = None
    hasta: datetime | None = None
    pedido_para: str | None = None
    bodeguero_aprobo: str | None = None
    tipo_asignacion: str | None = None

    @property
    def firmas(self) -> int:
        """Dos manos o tres. No hay más casos, y no hay rayas huérfanas."""
        return 2 if self.integrante is None else 3

    @property
    def clave_grupo(self) -> tuple[str, str]:
        return (self.integrante_uuid or "-", self.fase)


def _manos_de_caso(caso: CasoDocumento, *, lider: str) -> ManosCaso:
    """Decide la fase de una línea. El ORDEN de las ramas es la regla."""
    linea = caso.linea
    info = caso.custodia or {}
    custodias = info.get("custodias") or []
    viva = next((x for x in custodias if x.get("fecha_retorno_lider") is None), None)
    ultima = custodias[-1] if custodias else None  # vienen por fecha_asignacion
    pedido = (info.get("persona_nombre") or "").strip() or None
    base = dict(
        lider=lider,
        bodeguero_aprobo=(info.get("bodeguero_nombre") or "").strip() or None,
        tipo_asignacion=info.get("tipo_asignacion"),
    )

    def _con_custodia(fila: dict, fase: str, hasta) -> ManosCaso:
        nombre = (fila.get("persona_nombre") or "").strip() or _SIN_FICHA
        return ManosCaso(
            **base,
            fase=fase,
            integrante=nombre,
            integrante_uuid=fila.get("persona_uuid"),
            integrante_rut=(fila.get("persona_rut") or "").strip() or None,
            integrante_cargo=(fila.get("persona_cargo") or "").strip() or None,
            desde=fila.get("fecha_asignacion"),
            hasta=hasta,
            # Si coinciden, una sola línea. Si no, las dos: las dos son ciertas.
            pedido_para=pedido if pedido and pedido != nombre else None,
        )

    # HECHO vivo: un integrante tiene el equipo en la mano ahora mismo.
    if viva is not None:
        return _con_custodia(viva, _FASE_TIENE, None)
    # HECHO pasado: lo tuvo un integrante y su custodia ya se cerró. Ocurre al
    # PEDIR la devolución, no solo al reimprimir un préstamo cerrado: sin esta
    # rama, toda línea en `devolucion_solicitada` —un estado del día a día— se
    # imprimiría como «se quedó con el líder», que es mentira.
    if ultima is not None:
        return _con_custodia(ultima, _FASE_TUVO, ultima.get("fecha_retorno_lider"))

    if linea.estado_nombre == "rechazada":
        fase = _FASE_RECHAZADO
    elif linea.fecha_entrega is not None:
        # Salió de bodega y nunca hubo fila en `asignacion`: DOS manos.
        fase = _FASE_LIDER
    elif info.get("persona_uuid"):
        fase = _FASE_PREVISTO
    else:
        fase = _FASE_PREVISTO_LIDER

    previsto = fase == _FASE_PREVISTO
    return ManosCaso(
        **base,
        fase=fase,
        integrante=(pedido or _SIN_FICHA) if previsto else None,
        integrante_uuid=info.get("persona_uuid") if previsto else None,
        integrante_rut=((info.get("persona_rut") or "").strip() or None) if previsto else None,
        integrante_cargo=((info.get("persona_cargo") or "").strip() or None) if previsto else None,
    )


_MODALIDAD = {
    "por_tiempo": "Préstamo por tiempo",
    "permanente": "Asignación permanente",
}


def _pares_manos(manos: ManosCaso) -> list[tuple[str, str]]:
    """Los pares que se insertan en la ficha del caso: a qué manos llega."""
    fase = manos.fase
    if fase == _FASE_RECHAZADO:
        return [("Entrega", "Rechazada por bodega · el equipo no se entregó")]

    if manos.integrante is not None:
        cadena = f"Bodega — {manos.lider} — {manos.integrante}"
    else:
        cadena = f"Bodega — {manos.lider} (líder solicitante)"

    if fase in (_FASE_PREVISTO, _FASE_PREVISTO_LIDER):
        pares = [("A qué manos llegará", cadena)]
        pares.append(
            ("Aún en bodega", "No ha salido de bodega en la fecha de impresión")
            if fase == _FASE_PREVISTO
            else ("Aún en bodega", "No ha salido. No se asigna a ningún integrante")
        )
    else:
        pares = [("A qué manos llegó", cadena)]
        if fase == _FASE_TIENE:
            detalle = manos.integrante_cargo or "integrante"
            pares.append(("En poder de", f"{manos.integrante} · {detalle}"))
        elif fase == _FASE_TUVO:
            tramo = f"del {_fmt_fecha(manos.desde)} al {_fmt_fecha(manos.hasta)}"
            pares.append(("Custodia del integrante", f"{manos.integrante} · {tramo}"))
        else:  # _FASE_LIDER
            pares.append(
                ("En poder de", f"{manos.lider} · líder solicitante, sin integrante")
            )

    if manos.pedido_para:
        pares.append(
            ("Se pidió para", f"{manos.pedido_para} · cambió de manos tras la entrega")
        )
    modalidad = _MODALIDAD.get(manos.tipo_asignacion or "")
    if modalidad:
        pares.append(("Modalidad", modalidad))
    # Se OMITE entero si es nulo: «Aprobó la salida: —» no dice nada.
    if manos.bodeguero_aprobo:
        pares.append(("Aprobó la salida (bodega)", manos.bodeguero_aprobo))
    return pares


def _frase_manos(manos: ManosCaso) -> str:
    """La prosa que va encima de cada bloque de rayas."""
    lider, integrante = manos.lider, manos.integrante
    if manos.fase == _FASE_TIENE:
        return (
            f"Cadena de custodia: el equipo salió de bodega, lo recibió {lider} "
            f"como líder solicitante y responsable ante bodega, y lo tiene "
            f"{integrante} como integrante. Firman las tres manos."
        )
    if manos.fase == _FASE_TUVO:
        return (
            f"Cadena de custodia: el equipo salió de bodega, lo recibió {lider} "
            f"como líder solicitante y responsable ante bodega, y lo usó "
            f"{integrante} como integrante. Las firmas acreditan esa entrega; la "
            f"custodia del integrante se cerró el {_fmt_fecha(manos.hasta)}."
        )
    if manos.fase == _FASE_LIDER:
        return (
            f"Cadena de custodia: el equipo salió de bodega y lo recibió {lider}, "
            f"líder solicitante, que lo conserva en su poder. No se asignó a "
            f"ningún integrante: no hay una tercera mano, y por eso este bloque "
            f"lleva dos firmas y no tres."
        )
    if manos.fase == _FASE_PREVISTO:
        return (
            f"Entrega prevista: de bodega a {lider}, líder solicitante y "
            f"responsable ante bodega, y de él a {integrante}, integrante. En la "
            f"fecha de impresión el equipo aún no ha salido de bodega: las firmas "
            f"acreditan la entrega en el momento en que se produzca."
        )
    return (
        f"Entrega prevista: de bodega a {lider}, líder solicitante, que conservará "
        f"el equipo. No se asigna a ningún integrante, y por eso este bloque lleva "
        f"dos firmas y no tres. En la fecha de impresión el equipo aún no ha "
        f"salido de bodega."
    )


def _firmas_de(
    manos: ManosCaso,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """(nombres, rótulos, rótulo pequeño) de las rayas de un bloque.

    La raya de bodega va SIN NOMBRE a propósito. El sistema no sabe quién
    entrega físicamente —`bodeguero_uuid` es quien APROBÓ— y antes se imprimía
    ahí el correo de quien descarga el PDF: si el líder se bajaba su propia
    acta, el papel atestiguaba que él hizo la entrega desde bodega. Un hueco
    rotulado para rellenar a mano es una raya vacía legítima; un nombre que el
    sistema no conoce es un dato falso.

    El RUT del integrante sí se imprime —lo tenemos— y va en el rótulo pequeño,
    no bajo la raya, porque ahí sobra sitio y no compite con nombres largos.
    """
    if manos.integrante is None:
        rotulo = (
            "Recibirá de bodega, responderá y usará el equipo — líder solicitante"
            if manos.fase == _FASE_PREVISTO_LIDER
            else "Recibe de bodega, responde y usa el equipo — líder solicitante"
        )
        return (
            ("", manos.lider),
            ("Entrega desde bodega — admin / bodeguero", rotulo),
            ("NOMBRE, RUT Y FIRMA", "RUT Y FIRMA"),
        )

    if manos.fase == _FASE_TUVO:
        rot_int = "Recibió del líder y usó el equipo — integrante"
    elif manos.fase == _FASE_PREVISTO:
        rot_int = "Recibirá del líder y usará el equipo — integrante"
    else:
        rot_int = "Recibe del líder y usa el equipo — integrante"

    hint_int = (
        f"RUT {manos.integrante_rut} · FIRMA" if manos.integrante_rut else "RUT Y FIRMA"
    )
    return (
        ("", manos.lider, manos.integrante),
        (
            "Entrega desde bodega — admin / bodeguero",
            "Recibe de bodega y responde — líder solicitante",
            rot_int,
        ),
        ("NOMBRE, RUT Y FIRMA", "RUT Y FIRMA", hint_int),
    )


def _grupos_de_firma(manos: list[ManosCaso]) -> list[list[int]]:
    """Índices de casos agrupados por destino. Un bloque de firmas por grupo.

    Las líneas rechazadas no generan grupo: no hubo entrega que firmar. El
    `dict` conserva el orden de inserción, así que los bloques salen en el
    orden en que aparecen los casos.
    """
    grupos: dict[tuple[str, str], list[int]] = {}
    for i, m in enumerate(manos):
        if m.fase == _FASE_RECHAZADO:
            continue
        grupos.setdefault(m.clave_grupo, []).append(i)
    return list(grupos.values())


def _subtitulo(casos: list[CasoDocumento], manos: list[ManosCaso]) -> str:
    """Qué acto se firma. Antes era un texto fijo que no decía nada del caso."""
    cola = " · BodegaTI"
    if manos and all(m.fase == _FASE_RECHAZADO for m in manos):
        return "Solicitud rechazada por bodega · no hubo entrega de equipos" + cola

    vivos = [c for c, m in zip(casos, manos) if m.fase != _FASE_RECHAZADO]
    if not vivos:
        return "Registro de custodia" + cola

    entregas = [c.linea.fecha_entrega for c in vivos]
    devoluciones = [c.linea.fecha_devolucion_real for c in vivos]

    def _unica(valores):
        fechas = {_fmt_fecha(v) for v in valores if v is not None}
        return fechas.pop() if len(fechas) == 1 else None

    if all(v is not None for v in devoluciones):
        fecha = _unica(devoluciones)
        if fecha:
            return (
                f"Copia de un préstamo cerrado · devolución confirmada el {fecha}" + cola
            )
        return (
            "Copia de un préstamo cerrado · cada caso indica su fecha de devolución"
            + cola
        )

    if all(v is None for v in entregas):
        return "Documento previo a la entrega · se firma en el acto de entrega" + cola

    if all(v is not None for v in entregas):
        fecha = _unica(entregas)
        if fecha:
            return f"Acta de entrega y custodia · equipos entregados el {fecha}" + cola
        return (
            "Acta de entrega y custodia · cada caso indica su fecha de entrega" + cola
        )

    return "Acta de entrega y custodia · casos en distinto estado, ver cada caso" + cola


def _ficha_valor(value: str | None) -> str:
    text = (value or "").strip()
    if not text or text.lower() == "no aplica":
        return "—"
    if _UUID_RE.match(text):
        return "Incluido"
    low = text.lower()
    if low in {"si", "sí", "true", "1", "yes"}:
        return "Sí"
    if low in {"no", "false", "0"}:
        return "No"
    return text


def _json_pairs(
    data: dict | None,
    labels: dict[str, str],
) -> list[tuple[str, str]]:
    if not isinstance(data, dict):
        return []
    out: list[tuple[str, str]] = []
    for key, label in labels.items():
        raw = data.get(key)
        val = _ficha_valor(None if raw is None else str(raw))
        if val == "—":
            continue
        out.append((label, val))
    for key, raw in data.items():
        k = str(key)
        if k in labels:
            continue
        val = _ficha_valor(None if raw is None else str(raw))
        if val == "—":
            continue
        label = _INCLUIDO_LABELS.get(k) or k.replace("_", " ").title()
        out.append((label, val))
    return out


def _logo_path() -> Path | None:
    if _LOGO_MARCA.is_file():
        return _LOGO_MARCA
    if _MARK_MARCA.is_file():
        return _MARK_MARCA
    return None


def _draw_image(
    c: pdfcanvas.Canvas,
    path: Path,
    *,
    x: float,
    y: float,
    max_w: float,
    max_h: float,
) -> float:
    """Dibuja imagen contenida; retorna alto usado."""
    try:
        img = ImageReader(str(path))
        iw, ih = img.getSize()
    except Exception:  # noqa: BLE001
        return 0.0
    if iw <= 0 or ih <= 0:
        return 0.0
    scale = min(max_w / iw, max_h / ih)
    w, h = iw * scale, ih * scale
    c.drawImage(
        img,
        x,
        y - h,
        width=w,
        height=h,
        preserveAspectRatio=True,
        mask="auto",
    )
    return h


def _draw_section_bar(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    content_w: float,
    y: float,
    title: str,
) -> float:
    bar_h = 7 * mm
    c.setFillColorRGB(*INK)
    c.rect(margin, y - bar_h, content_w, bar_h, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(margin + 2.5 * mm, y - 4.8 * mm, title.upper())
    return y - bar_h - 3 * mm


def _draw_subsection_title(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    y: float,
    title: str,
    space_before: float = 5.5 * mm,
    space_after: float = 5 * mm,
) -> float:
    """Título de bloque interno (specs / condiciones) con aire arriba y abajo."""
    y -= space_before
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(margin, y, title)
    title_w = c.stringWidth(title, "Helvetica-Bold", 8.5)
    c.setStrokeColorRGB(*BORDER)
    c.setLineWidth(0.55)
    c.line(margin, y - 1.4 * mm, margin + max(title_w, 28 * mm), y - 1.4 * mm)
    return y - space_after


def _draw_kv_grid(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    content_w: float,
    y: float,
    pairs: list[tuple[str, str]],
    cols: int = 2,
) -> float:
    if not pairs:
        return y
    col_w = content_w / cols
    row_h = 10.2 * mm
    for i, (lab, val) in enumerate(pairs):
        col = i % cols
        if col == 0 and i:
            y -= row_h
        x = margin + col * col_w
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6.5)
        c.drawString(x, y - 3 * mm, lab.upper())
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 9)
        c.drawString(
            x,
            y - 7.4 * mm,
            _clip(c, _txt(val), "Helvetica", 9, col_w - 4 * mm),
        )
    return y - row_h - 3.5 * mm


def render_documento_prestamo_pdf(
    solicitud: SolicitudResponse,
    *,
    casos: list[CasoDocumento],
    agencia_nombre: str,
    agencia_codigo: str | None,
    bodega_nombre: str | None,
    usuario_correo: str | None,
    impreso_por: str,
) -> bytes:
    """Carta responsiva / registro de préstamo con logo e imágenes por caso."""
    _, page_count = _render_once(
        solicitud,
        casos=casos,
        agencia_nombre=agencia_nombre,
        agencia_codigo=agencia_codigo,
        bodega_nombre=bodega_nombre,
        usuario_correo=usuario_correo,
        impreso_por=impreso_por,
        page_count=None,
    )
    pdf, _ = _render_once(
        solicitud,
        casos=casos,
        agencia_nombre=agencia_nombre,
        agencia_codigo=agencia_codigo,
        bodega_nombre=bodega_nombre,
        usuario_correo=usuario_correo,
        impreso_por=impreso_por,
        page_count=page_count,
    )
    return pdf


def _render_once(
    solicitud: SolicitudResponse,
    *,
    casos: list[CasoDocumento],
    agencia_nombre: str,
    agencia_codigo: str | None,
    bodega_nombre: str | None,
    usuario_correo: str | None,
    impreso_por: str,
    page_count: int | None,
) -> tuple[bytes, int]:
    page_w, page_h = A4
    margin = 12 * mm
    content_w = page_w - 2 * margin
    footer_h = 12 * mm
    bottom_limit = footer_h + 8 * mm

    # A qué manos llega cada caso. Se calcula UNA vez y se reusa en la ficha,
    # en el subtítulo y en las firmas, para que las tres cosas no puedan
    # contradecirse entre sí dentro del mismo papel.
    lider_nombre = _txt(solicitud.usuario_nombre)
    manos_por_caso = [_manos_de_caso(caso, lider=lider_nombre) for caso in casos]

    now = datetime.now().astimezone()
    ref = solicitud.referencia or solicitud.uuid
    emitted_at = now.strftime("%d/%m/%Y %H:%M")
    agencia_label = agencia_codigo or agencia_nombre

    buffer = BytesIO()
    c = pdfcanvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"Carta responsiva de préstamo — {ref}")
    c.setAuthor("BodegaTI")

    page_num = 1

    def draw_footer() -> None:
        _draw_doc_footer(
            c,
            margin=margin,
            page_w=page_w,
            footer_h=footer_h,
            emitted_at=emitted_at,
            page_num=page_num if page_count else None,
            page_count=page_count,
        )

    def new_page() -> float:
        nonlocal page_num
        c.showPage()
        page_num += 1
        draw_footer()
        return _draw_header(c, margin=margin, page_w=page_w, page_h=page_h, ref=ref)

    def ensure_space(y: float, need: float) -> float:
        if y - need < bottom_limit:
            return new_page()
        return y

    draw_footer()
    y = _draw_header(c, margin=margin, page_w=page_w, page_h=page_h, ref=ref)

    # Título principal
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(margin, y, "Carta responsiva de préstamo de equipos")
    y -= 5 * mm
    c.setFillColorRGB(*MUTED)
    c.setFont("Helvetica", 8)
    c.drawString(margin, y, _subtitulo(casos, manos_por_caso))
    y -= 7 * mm

    # Meta tipo Axity (motivo / fechas / ticket)
    y = _draw_meta_box(
        c,
        margin=margin,
        content_w=content_w,
        y=y,
        pairs=[
            ("Motivo", _txt(solicitud.motivo) if solicitud.motivo else "Préstamo"),
            ("Fecha solicitud", _fmt_fecha(solicitud.fecha_solicitud)),
            ("Fecha necesaria", _fmt_fecha(solicitud.fecha_necesaria)),
            ("Referencia", ref),
            ("Agencia", agencia_label),
            ("Bodega", bodega_nombre or "—"),
            # «Emitido por» sobre el correo de QUIEN DESCARGA sugería autoría
            # del acto: el endpoint lo puede pedir un colaborador. «Impreso
            # por» es cierto siempre. La trazabilidad de quién lo bajó sigue
            # en `log_acceso`, que es su sitio.
            ("Impreso por", impreso_por),
            ("Código doc.", "FOR-BTI-PREST-02"),
        ],
    )

    # Datos del solicitante
    y = ensure_space(y, 35 * mm)
    y = _draw_section_bar(
        c, margin=margin, content_w=content_w, y=y, title="Datos del líder solicitante"
    )
    y = _draw_kv_grid(
        c,
        margin=margin,
        content_w=content_w,
        y=y,
        pairs=[
            ("Nombre", _txt(solicitud.usuario_nombre)),
            ("Correo", usuario_correo or "—"),
            ("Departamento", _txt(solicitud.departamento)),
            ("Notas", _txt(solicitud.notas_adicionales)),
        ],
    )

    if not casos:
        y = ensure_space(y, 20 * mm)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 10)
        c.drawString(margin, y, "Sin equipos en esta solicitud.")
        c.save()
        return buffer.getvalue(), page_num

    for idx, caso in enumerate(casos, start=1):
        y = ensure_space(y, 55 * mm)
        y = _draw_caso(
            c,
            caso=caso,
            manos=manos_por_caso[idx - 1],
            index=idx,
            total=len(casos),
            margin=margin,
            content_w=content_w,
            y=y,
            ensure_space=ensure_space,
        )

    # Checklist de recepción, partido por DECLARANTE. Antes era una sola lista
    # en primera persona sin decir quién la firmaba, y su último punto obligaba
    # a «devolver el equipo en bodega» a quienquiera que lo leyese — cuando el
    # modelo asigna esa obligación al líder, no al integrante.
    grupos_firma = _grupos_de_firma(manos_por_caso)
    hay_integrante = any(
        manos_por_caso[g[0]].integrante is not None for g in grupos_firma
    )

    y = ensure_space(y, 58 * mm)
    y = _draw_section_bar(
        c,
        margin=margin,
        content_w=content_w,
        y=y,
        title="Checklist de recepción",
    )
    y = _draw_subsection_title(
        c,
        margin=margin,
        y=y,
        title=f"Declara el líder solicitante — {lider_nombre}",
    )
    y = _draw_checklist(
        c,
        margin=margin,
        content_w=content_w,
        y=y,
        items=(
            "Recibí de bodega el(los) equipo(s) descrito(s) en este documento, en buen estado de operación.",
            "Recibí los periféricos / incluidos listados (cargador, cables u otros aplicables).",
            "Verifiqué número de serie y coincidencia con la ficha de cada caso.",
            "Respondo ante bodega por este(os) equipo(s) mientras dure el préstamo, esté en mis manos o en las de un integrante a mi cargo.",
            "Me comprometo a devolverlo(s) en bodega al término del préstamo.",
        ),
        ensure_space=ensure_space,
    )

    if hay_integrante:
        y = ensure_space(y, 40 * mm)
        y = _draw_subsection_title(
            c,
            margin=margin,
            y=y,
            title=(
                "Declara el integrante que recibe cada equipo"
                if len(grupos_firma) > 1
                else "Declara el integrante que recibe el equipo"
            ),
        )
        y = _draw_checklist(
            c,
            margin=margin,
            content_w=content_w,
            y=y,
            items=(
                "Recibí el equipo de manos de mi líder, en buen estado de operación y con los incluidos listados.",
                "Verifiqué número de serie y coincidencia con la ficha del caso.",
                "Usaré el equipo solo para labores autorizadas y avisaré de inmediato de cualquier daño, extravío o robo.",
                "Me comprometo a devolver el equipo a mi líder, que es quien lo devuelve en bodega.",
            ),
            ensure_space=ensure_space,
        )
    elif grupos_firma:
        y = ensure_space(y, 12 * mm)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica-Oblique", 7.5)
        aviso = (
            "Esta solicitud no lleva integrante: el líder conserva el equipo y "
            "declara también como usuario final."
        )
        for line in _wrapped_lines(c, aviso, "Helvetica-Oblique", 7.5, content_w):
            c.drawString(margin, y, line)
            y -= 3.6 * mm
        y -= 2 * mm

    # Firmas: UN bloque por destino. Antes había uno solo, con el nombre del
    # líder repetido en dos rayas — como responsable y como usuario— aunque el
    # equipo acabara en manos de otra persona, que no aparecía en el papel.
    y = ensure_space(y, 58 * mm)
    y = _draw_section_bar(
        c,
        margin=margin,
        content_w=content_w,
        y=y,
        title="Firmas · a qué manos llega el equipo",
    )

    if not grupos_firma:
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 8)
        sin_firmas = (
            "Bodega rechazó todas las líneas de esta solicitud: no hubo entrega "
            "de equipos y no hay ningún cambio de manos que firmar."
        )
        for line in _wrapped_lines(c, sin_firmas, "Helvetica", 8, content_w):
            c.drawString(margin, y, line)
            y -= 3.8 * mm
    else:
        if len(grupos_firma) > 1:
            c.setFillColorRGB(*MUTED)
            c.setFont("Helvetica", 8)
            multi = (
                "Los equipos de esta solicitud no llegan a las mismas manos. Hay "
                "un bloque de firmas por cada destino, y la ficha de cada caso "
                "indica a qué manos llega el suyo."
            )
            for line in _wrapped_lines(c, multi, "Helvetica", 8, content_w):
                c.drawString(margin, y, line)
                y -= 3.8 * mm
            y -= 2 * mm

        for grupo in grupos_firma:
            manos = manos_por_caso[grupo[0]]
            y = ensure_space(y, 46 * mm)

            if len(grupos_firma) > 1:
                codigos = " · ".join(
                    _txt(casos[i].linea.articulo_codigo) for i in grupo
                )
                c.setFillColorRGB(*MUTED)
                c.setFont("Helvetica", 6.5)
                c.drawString(
                    margin,
                    y,
                    _clip(c, f"Equipos de este bloque: {codigos}", "Helvetica", 6.5, content_w),
                )
                y -= 4 * mm

            c.setFillColorRGB(*INK)
            c.setFont("Helvetica", 7.5)
            for line in _wrapped_lines(
                c, _frase_manos(manos), "Helvetica", 7.5, content_w
            ):
                c.drawString(margin, y, line)
                y -= 3.6 * mm
            y -= 2 * mm

            names, labels, hints = _firmas_de(manos)
            y = _draw_firmas_manos(
                c,
                margin=margin,
                content_w=content_w,
                y=y,
                names=names,
                labels=labels,
                hints=hints,
            )

    # Normas
    y = ensure_space(y, 50 * mm)
    y = _draw_section_bar(
        c,
        margin=margin,
        content_w=content_w,
        y=y,
        title="Normas de uso del equipo asignado",
    )
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica", 8)
    for i, norma in enumerate(_NORMAS_MARCA, start=1):
        block = f"{i}. {norma}"
        lines = _wrapped_lines(c, block, "Helvetica", 8, content_w)
        y = ensure_space(y, 4.2 * mm * len(lines) + 2 * mm)
        for line in lines:
            c.drawString(margin, y, line)
            y -= 3.8 * mm
        y -= 1.5 * mm

    y = ensure_space(y, 12 * mm)
    c.setFillColorRGB(*MUTED)
    c.setFont("Helvetica-Oblique", 7.5)
    cierre = (
        "El equipo se entrega en condiciones de operación para uso laboral "
        "autorizado. El líder solicitante responde de su conservación y de su "
        "devolución en bodega; el integrante que lo usa responde ante su líder. "
        "Las firmas de este documento acreditan los cambios de manos indicados "
        "en cada caso."
    )
    for line in _wrapped_lines(c, cierre, "Helvetica-Oblique", 7.5, content_w):
        c.drawString(margin, y, line)
        y -= 3.6 * mm

    c.save()
    return buffer.getvalue(), page_num


def _draw_header(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    page_w: float,
    page_h: float,
    ref: str,
) -> float:
    y = page_h - margin
    logo = _logo_path()
    logo_h = 0.0
    if logo:
        logo_h = _draw_image(
            c,
            logo,
            x=margin,
            y=y,
            max_w=28 * mm,
            max_h=10 * mm,
        )

    c.setFillColorRGB(*MUTED)
    c.setFont("Helvetica", 7)
    c.drawRightString(page_w - margin, y - 3 * mm, "DOCUMENTO DE PRÉSTAMO")
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(page_w - margin, y - 7.5 * mm, ref)

    y -= max(logo_h, 10 * mm) + 3 * mm
    c.setStrokeColorRGB(*INK)
    c.setLineWidth(1.4)
    c.line(margin, y, page_w - margin, y)
    return y - 6 * mm


def _draw_meta_box(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    content_w: float,
    y: float,
    pairs: list[tuple[str, str]],
) -> float:
    cols = 4
    col_w = content_w / cols
    row_h = 11 * mm
    rows = (len(pairs) + cols - 1) // cols
    box_h = rows * row_h + 2 * mm
    c.setStrokeColorRGB(*BORDER)
    c.setLineWidth(0.8)
    c.setFillColorRGB(*ROW_ALT)
    c.rect(margin, y - box_h, content_w, box_h, stroke=1, fill=1)

    for i, (lab, val) in enumerate(pairs):
        r, col = divmod(i, cols)
        x = margin + col * col_w
        yy = y - r * row_h
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6)
        c.drawString(x + 2 * mm, yy - 3.5 * mm, lab.upper())
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(
            x + 2 * mm,
            yy - 7.8 * mm,
            _clip(c, _txt(val), "Helvetica-Bold", 8, col_w - 4 * mm),
        )
        if col < cols - 1:
            c.setStrokeColorRGB(*BORDER)
            c.setLineWidth(0.5)
            c.line(x + col_w, yy - 1.5 * mm, x + col_w, yy - row_h + 1.5 * mm)
    return y - box_h - 5 * mm


def _draw_caso(
    c: pdfcanvas.Canvas,
    *,
    caso: CasoDocumento,
    manos: ManosCaso,
    index: int,
    total: int,
    margin: float,
    content_w: float,
    y: float,
    ensure_space,
) -> float:
    linea = caso.linea
    art = caso.articulo
    nombre = _txt(linea.articulo_nombre or (art.nombre if art else None))
    serie = _txt(linea.articulo_numero_serie or (art.numero_serie if art else None))
    codigo = _txt(linea.articulo_codigo or (art.codigo if art else None))

    title = f"Caso {index} de {total} · {nombre}"
    y = _draw_section_bar(c, margin=margin, content_w=content_w, y=y, title=title)

    # Foto + datos principales
    photo_w = 38 * mm
    photo_h = 30 * mm
    gap = 4 * mm
    text_x = margin + photo_w + gap
    text_w = content_w - photo_w - gap

    y = ensure_space(y, photo_h + 8 * mm)
    box_top = y
    c.setStrokeColorRGB(*BORDER)
    c.setFillColorRGB(1, 1, 1)
    c.setLineWidth(0.7)
    c.rect(margin, y - photo_h, photo_w, photo_h, stroke=1, fill=1)
    if caso.foto_articulo:
        pad = 1.5 * mm
        _draw_image(
            c,
            caso.foto_articulo,
            x=margin + pad,
            y=y - pad,
            max_w=photo_w - 2 * pad,
            max_h=photo_h - 2 * pad,
        )
    else:
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawCentredString(margin + photo_w / 2, y - photo_h / 2, "Sin imagen")

    anio_txt = "—"
    if art and art.anio:
        anio_txt = str(art.anio.year if hasattr(art.anio, "year") else art.anio)

    pairs = [
        ("N.º de serie", serie),
        ("Código", codigo),
        ("Estado", _estado_linea(linea.estado_nombre, linea.dias_prorroga)),
        ("Marca", _ficha_valor(art.marca if art else None)),
        ("Modelo", _ficha_valor(art.modelo if art else None)),
        ("Año", anio_txt),
        ("Color", _ficha_valor(art.color if art else None)),
        ("Categoría", _txt(art.categoria_nombre if art else None)),
        ("Subcategoría", _txt(art.subcategoria_nombre if art else None)),
        ("Entrega", _fmt_fecha(linea.fecha_entrega)),
        (
            "Devolución prevista",
            _fmt_fecha(
                linea.fecha_devolucion_efectiva
                or linea.fecha_devolucion_prevista
                or linea.fecha_devolucion_real
            ),
        ),
        (
            "Plazo",
            _fmt_plazo(
                dias_prestamo=linea.dias_prestamo,
                dias_prorroga=linea.dias_prorroga,
                vencida=linea.vencida,
            ),
        ),
    ]
    # A qué manos llega ESTE equipo. Va en la posición 10 para que caiga en la
    # rejilla de abajo —la que ya dibuja `_draw_kv_grid`— y los diez pares que
    # acompañan a la foto se queden exactamente donde estaban.
    pairs[10:10] = _pares_manos(manos)

    if linea.motivo_devolucion:
        pairs.append(("Motivo devolución", linea.motivo_devolucion))
    if linea.comentarios_devolucion:
        pairs.append(("Comentarios devolución", linea.comentarios_devolucion))

    # KV al lado de la foto (2 cols en el ancho restante)
    yy = box_top
    col_w = text_w / 2
    row_h = 8.2 * mm
    for i, (lab, val) in enumerate(pairs[:10]):
        col = i % 2
        if col == 0 and i:
            yy -= row_h
        x = text_x + col * col_w
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6)
        c.drawString(x, yy - 2.8 * mm, lab.upper())
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 8)
        c.drawString(x, yy - 6.5 * mm, _clip(c, _txt(val), "Helvetica", 8, col_w - 2 * mm))
    y = min(box_top - photo_h, yy - row_h) - 5 * mm

    # Resto de pares debajo
    rest = pairs[10:]
    if rest:
        y = ensure_space(y, 12 * mm)
        y = _draw_kv_grid(c, margin=margin, content_w=content_w, y=y, pairs=rest)

    # Especificaciones / incluidos / condiciones (con aire entre bloques)
    if art:
        specs = _json_pairs(art.especificacion, _SPEC_LABELS)
        if specs:
            y = ensure_space(y, 28 * mm)
            y = _draw_subsection_title(c, margin=margin, y=y, title="Especificaciones")
            y = _draw_kv_grid(c, margin=margin, content_w=content_w, y=y, pairs=specs)

        incluidos = _json_pairs(art.incluidos, _INCLUIDO_LABELS)
        if incluidos:
            y = ensure_space(y, 28 * mm)
            y = _draw_subsection_title(
                c, margin=margin, y=y, title="Incluidos / periféricos"
            )
            y = _draw_kv_grid(c, margin=margin, content_w=content_w, y=y, pairs=incluidos)

        condiciones = _json_pairs(art.condiciones, _CONDICION_LABELS)
        if condiciones:
            y = ensure_space(y, 28 * mm)
            y = _draw_subsection_title(
                c, margin=margin, y=y, title="Condiciones al registrar"
            )
            y = _draw_kv_grid(
                c, margin=margin, content_w=content_w, y=y, pairs=condiciones, cols=1
            )

    # Evidencia de devolución
    if caso.fotos_devolucion:
        y = ensure_space(y, 36 * mm)
        y = _draw_subsection_title(
            c,
            margin=margin,
            y=y,
            title="Evidencia fotográfica de devolución",
            space_before=4 * mm,
            space_after=4 * mm,
        )
        thumb_w = 32 * mm
        thumb_h = 24 * mm
        gap_t = 3 * mm
        x = margin
        row_top = y
        for foto in caso.fotos_devolucion[:4]:
            if x + thumb_w > margin + content_w:
                x = margin
                y = row_top - thumb_h - gap_t
                row_top = y
                y = ensure_space(y, thumb_h + 4 * mm)
                row_top = y
            c.setStrokeColorRGB(*BORDER)
            c.rect(x, y - thumb_h, thumb_w, thumb_h, stroke=1, fill=0)
            _draw_image(
                c,
                foto,
                x=x + 1 * mm,
                y=y - 1 * mm,
                max_w=thumb_w - 2 * mm,
                max_h=thumb_h - 2 * mm,
            )
            x += thumb_w + gap_t
        y = row_top - thumb_h - 4 * mm

    c.setStrokeColorRGB(*BORDER)
    c.setLineWidth(0.6)
    c.line(margin, y, margin + content_w, y)
    return y - 5 * mm


def _draw_checklist(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    content_w: float,
    y: float,
    items: tuple[str, ...],
    ensure_space=None,
) -> float:
    """Ahora son dos listas (líder e integrante), así que puede no caber.

    Hasta hoy dibujaba sin paginar y solo lo protegía una reserva de espacio
    hecha fuera. Con el doble de ítems eso deja de bastar.
    """
    box = 3.2 * mm
    for item in items:
        lines = _wrapped_lines(c, item, "Helvetica", 8, content_w - box - 3 * mm)
        need = max(box + 1 * mm, 3.6 * mm * len(lines) + 1.5 * mm)
        if ensure_space is not None:
            y = ensure_space(y, need)
        c.setStrokeColorRGB(*INK)
        c.setLineWidth(0.9)
        c.rect(margin, y - box, box, box, stroke=1, fill=0)
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 8)
        ty = y - 2.6 * mm
        for line in lines:
            c.drawString(margin + box + 2.5 * mm, ty, line)
            ty -= 3.6 * mm
        y -= need
    return y - 3 * mm


def _draw_firmas_manos(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    content_w: float,
    y: float,
    names: tuple[str, ...],
    labels: tuple[str, ...],
    hints: tuple[str, ...] | None = None,
) -> float:
    """Las rayas de firma de un bloque. DOS o TRES, según haya integrante.

    Antes eran tres fijas. Con `n == 3` la aritmética da exactamente el mismo
    valor que antes, así que el trazado de tres rayas sale idéntico: esto NO es
    un rediseño, es la misma caja aceptando dos columnas cuando no hay una
    tercera mano. Una raya huérfana en un papel firmado es peor que una raya
    menos: quien lo lee no sabe si alguien se olvidó de firmar.

    `hints` es el rótulo pequeño bajo el nombre —antes siempre «FIRMA»—, que
    ahora lleva el RUT del integrante cuando lo tenemos y el hueco a rellenar
    a mano cuando no.
    """
    n = max(1, len(names))
    gap = 4 * mm
    col_w = (content_w - (n - 1) * gap) / n
    line_y = y - 18 * mm
    for i in range(n):
        x = margin + i * (col_w + gap)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6.5)
        for j, line in enumerate(_wrapped_lines(c, labels[i].upper(), "Helvetica", 6.5, col_w)):
            c.drawString(x, y - 3 * mm - j * 3 * mm, line)
        c.setStrokeColorRGB(*INK)
        c.setLineWidth(0.8)
        c.line(x, line_y, x + col_w, line_y)
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 7.5)
        c.drawString(
            x,
            line_y - 4.5 * mm,
            _clip(c, names[i], "Helvetica", 7.5, col_w),
        )
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6)
        c.drawString(x, line_y - 8.5 * mm, hints[i] if hints else "FIRMA")
    return line_y - 14 * mm
