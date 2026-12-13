"""PDF de préstamos — formato BodegaTI (documento por solicitud y reporte global)."""

from __future__ import annotations

import unicodedata
from datetime import date, datetime
from io import BytesIO

import asyncpg
from fastapi import Response
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas

from app.core.config import settings
from app.repositories.agencia_repository import AgenciaRepository
from app.repositories.articulo_repository import ArticuloRepository
from app.repositories.bodega_repository import BodegaRepository
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.repositories.solicitud_repository import SolicitudRepository
from app.schemas.agencia import AgenciaResponse
from app.schemas.solicitud import LineaColaResponse, SolicitudResponse
from app.schemas.usuario import UsuarioEnSesion
from app.services import solicitud_service


def _rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.removeprefix("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255)


INK = _rgb("#171b24")
MUTED = _rgb("#6a7181")
BORDER = _rgb("#d3d8e2")
ROW_ALT = _rgb("#f6f7fa")

_ESTADOS_PENDIENTES = frozenset(
    {
        "entregada",
        "devolucion_solicitada",
        "extension_solicitada",
        "aprobada",
    }
)

_COLS_PRESTAMO = (
    ("Código", 0.12),
    ("Descripción del equipo", 0.28),
    ("Solicitante / agencia", 0.22),
    ("Bodega", 0.14),
    ("Préstamo", 0.12),
    ("Devolución", 0.12),
)


def _compact(value: str) -> str:
    text = unicodedata.normalize("NFD", (value or "").strip().lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return "".join(c for c in text if c.isalnum())


def _fmt_fecha(valor: date | datetime | None) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, datetime):
        local = valor.astimezone() if valor.tzinfo else valor
        return local.strftime("%d/%m/%Y")
    return valor.strftime("%d/%m/%Y")


def _txt(valor: str | None) -> str:
    text = (valor or "").strip()
    return text if text else "—"


def _estado_label(nombre: str) -> str:
    return (nombre or "—").replace("_", " ").strip().title() or "—"


def _estado_linea(estado_nombre: str, dias_prorroga: int = 0) -> str:
    if estado_nombre == "entregada" and int(dias_prorroga or 0) > 0:
        return "Plazo extendido"
    return _estado_label(estado_nombre)


def _fmt_plazo(
    *,
    dias_prestamo: int = 0,
    dias_prorroga: int = 0,
    vencida: bool = False,
) -> str:
    """Texto corto del tiempo de préstamo (base + prórroga)."""
    base = max(0, int(dias_prestamo or 0))
    extra = max(0, int(dias_prorroga or 0))
    if base == 0 and extra == 0:
        return "—"
    total = base + extra
    if extra:
        text = f"{total} d ({base}+{extra})"
    elif total == 1:
        text = "1 día"
    else:
        text = f"{total} días"
    if vencida:
        return f"Vencida · {text}"
    return text


def _clip(c: pdfcanvas.Canvas, text: str, font: str, size: float, max_w: float) -> str:
    if c.stringWidth(text, font, size) <= max_w:
        return text
    ell = "…"
    if c.stringWidth(ell, font, size) >= max_w:
        return ""
    out = text
    while out and c.stringWidth(out + ell, font, size) > max_w:
        out = out[:-1]
    return out + ell


def _wrapped_lines(
    c: pdfcanvas.Canvas, text: str, font: str, size: float, max_width: float
) -> list[str]:
    c.setFont(font, size)
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        if c.stringWidth(trial, font, size) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _layout_cols(margin: float, content_w: float) -> tuple[list[tuple[str, float]], list[float]]:
    total_frac = sum(f for _, f in _COLS_PRESTAMO) or 1.0
    cols = [(label, frac / total_frac) for label, frac in _COLS_PRESTAMO]
    xs: list[float] = []
    acc = margin
    for _, frac in cols:
        xs.append(acc)
        acc += content_w * frac
    return cols, xs


def _draw_doc_footer(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    page_w: float,
    footer_h: float,
    emitted_at: str,
    page_num: int | None = None,
    page_count: int | None = None,
) -> None:
    c.setStrokeColorRGB(*BORDER)
    c.setLineWidth(0.8)
    c.line(margin, footer_h, page_w - margin, footer_h)
    c.setFillColorRGB(*MUTED)
    c.setFont("Helvetica", 7)
    c.drawString(margin, footer_h - 5 * mm, "Generado automáticamente · BodegaTI")
    if page_num is not None and page_count is not None and page_count > 0:
        c.drawCentredString(
            page_w / 2,
            footer_h - 5 * mm,
            f"Página {page_num} de {page_count}",
        )
    c.drawRightString(page_w - margin, footer_h - 5 * mm, emitted_at)


def _draw_brand_header(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    page_w: float,
    page_h: float,
    right_label: str,
    right_value: str,
) -> float:
    """Cabecera BodegaTI. Devuelve Y debajo de la regla."""
    y = page_h - margin
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(margin, y - 4.2 * mm, "BodegaTI")
    c.setFillColorRGB(*MUTED)
    c.setFont("Helvetica", 7)
    c.drawString(margin, y - 8 * mm, "CONTROL DE ACTIVOS — BODEGAS")

    c.setFillColorRGB(*MUTED)
    c.setFont("Helvetica", 7)
    c.drawRightString(page_w - margin, y - 3.5 * mm, right_label)
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(page_w - margin, y - 8 * mm, right_value)

    y -= 12 * mm
    c.setStrokeColorRGB(*INK)
    c.setLineWidth(1.6)
    c.line(margin, y, page_w - margin, y)
    return y - 10 * mm


def _draw_periodo_box(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    page_w: float,
    y: float,
    periodo: str,
) -> None:
    box_w, box_h = 42 * mm, 12 * mm
    box_x = page_w - margin - box_w
    box_y = y - 4 * mm
    c.setStrokeColorRGB(*INK)
    c.setLineWidth(1)
    c.rect(box_x, box_y, box_w, box_h, stroke=1, fill=0)
    c.setFillColorRGB(*MUTED)
    c.setFont("Helvetica", 6.5)
    c.drawRightString(box_x + box_w - 3 * mm, box_y + 7.5 * mm, "PERÍODO")
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(box_x + box_w - 3 * mm, box_y + 2.5 * mm, periodo)


def _draw_meta_strip(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    page_w: float,
    content_w: float,
    y: float,
    meta: list[tuple[str, str]],
    close: bool = True,
) -> float:
    c.setStrokeColorRGB(*BORDER)
    c.setLineWidth(0.8)
    c.line(margin, y, page_w - margin, y)
    y -= 2 * mm
    meta_w = content_w / len(meta)
    for i, (lab, val) in enumerate(meta):
        mx = margin + i * meta_w
        pad = 2 * mm if i else 0
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6.5)
        c.drawString(mx + pad, y - 3.5 * mm, lab.upper())
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 9)
        c.drawString(
            mx + pad,
            y - 8 * mm,
            _clip(c, _txt(val), "Helvetica", 9, meta_w - 4 * mm),
        )
        if i < len(meta) - 1:
            c.setStrokeColorRGB(*BORDER)
            c.setLineWidth(0.6)
            c.line(mx + meta_w, y - 1 * mm, mx + meta_w, y - 11 * mm)
    y -= 14 * mm
    if close:
        c.setStrokeColorRGB(*BORDER)
        c.setLineWidth(0.8)
        c.line(margin, y, page_w - margin, y)
        return y - 6 * mm
    return y


def _draw_table_header(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    content_w: float,
    page_w: float,
    y: float,
    cols: list[tuple[str, float]],
    xs: list[float],
) -> float:
    th = 8 * mm

    def col_right(i: int) -> float:
        if i + 1 < len(xs):
            return xs[i + 1] - 2 * mm
        return page_w - margin

    c.setFillColorRGB(*INK)
    c.rect(margin, y - th, content_w, th, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 7)
    baseline = y - th + 2.8 * mm
    for i, (label, _) in enumerate(cols):
        if i >= 4:
            c.drawRightString(col_right(i), baseline, label.upper())
        else:
            c.drawString(xs[i] + (1.5 * mm if i == 0 else 0), baseline, label.upper())
    return y - th - 5 * mm


def _draw_totals_box(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    page_w: float,
    start_y: float,
    rows: list[tuple[str, str]],
    pendientes: int,
) -> float:
    y = start_y - 4 * mm
    box_w = 78 * mm
    x0 = page_w - margin - box_w
    for lab, val in rows:
        c.setStrokeColorRGB(*BORDER)
        c.setLineWidth(0.6)
        c.line(x0, y, page_w - margin, y)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 8.5)
        c.drawString(x0, y - 4.5 * mm, lab)
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawRightString(page_w - margin, y - 4.5 * mm, val)
        y -= 7 * mm
    c.setStrokeColorRGB(*INK)
    c.setLineWidth(1.4)
    c.line(x0, y, page_w - margin, y)
    c.setFillColorRGB(*INK)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(x0, y - 5.5 * mm, "Pendientes de devolución")
    c.drawRightString(page_w - margin, y - 5.5 * mm, str(pendientes))
    return y - 14 * mm


def _draw_firmas(
    c: pdfcanvas.Canvas,
    *,
    margin: float,
    content_w: float,
    footer_h: float,
    start_y: float,
) -> None:
    y = start_y - 18 * mm
    if y < footer_h + 16 * mm:
        return
    gap = 12 * mm
    col_w_f = (content_w - gap) / 2
    for i, label in enumerate(("Entrega — Bodega", "Recepción — Solicitante")):
        x = margin + i * (col_w_f + gap)
        c.setStrokeColorRGB(*INK)
        c.setLineWidth(0.8)
        c.line(x, y, x + col_w_f, y)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawString(x, y - 4.5 * mm, label.upper())


def render_documento_pdf(
    solicitud: SolicitudResponse,
    *,
    agencia_nombre: str,
    agencia_codigo: str | None,
    bodega_nombre: str | None,
    usuario_correo: str | None,
    generado_por: str,
) -> bytes:
    """PDF de una solicitud (formato BodegaTI / reporte de préstamos)."""
    _, page_count = _render_documento_pdf_once(
        solicitud,
        agencia_nombre=agencia_nombre,
        agencia_codigo=agencia_codigo,
        bodega_nombre=bodega_nombre,
        usuario_correo=usuario_correo,
        generado_por=generado_por,
        page_count=None,
    )
    pdf, _ = _render_documento_pdf_once(
        solicitud,
        agencia_nombre=agencia_nombre,
        agencia_codigo=agencia_codigo,
        bodega_nombre=bodega_nombre,
        usuario_correo=usuario_correo,
        generado_por=generado_por,
        page_count=page_count,
    )
    return pdf


def _render_documento_pdf_once(
    solicitud: SolicitudResponse,
    *,
    agencia_nombre: str,
    agencia_codigo: str | None,
    bodega_nombre: str | None,
    usuario_correo: str | None,
    generado_por: str,
    page_count: int | None,
) -> tuple[bytes, int]:
    page_w, page_h = A4
    margin = 14 * mm
    content_w = page_w - 2 * margin
    footer_h = 12 * mm

    now = datetime.now().astimezone()
    ref = solicitud.referencia or solicitud.uuid
    emitted_at = now.strftime("%d/%m/%Y %H:%M")
    periodo = now.strftime("%m/%Y")
    agencia_label = agencia_codigo or agencia_nombre

    buffer = BytesIO()
    c = pdfcanvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"Documento de préstamo — {ref}")
    c.setAuthor("BodegaTI")

    cols, xs = _layout_cols(margin, content_w)

    def col_w(i: int) -> float:
        return content_w * cols[i][1] - 2 * mm

    def col_right(i: int) -> float:
        if i + 1 < len(xs):
            return xs[i + 1] - 2 * mm
        return page_w - margin

    lineas = list(solicitud.lineas)
    pendientes = sum(1 for l in lineas if l.estado_nombre in _ESTADOS_PENDIENTES)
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

    def draw_page_header(*, first: bool) -> float:
        y = _draw_brand_header(
            c,
            margin=margin,
            page_w=page_w,
            page_h=page_h,
            right_label="DOCUMENTO DE PRÉSTAMO",
            right_value=ref,
        )
        if first:
            c.setFillColorRGB(*INK)
            c.setFont("Helvetica-Bold", 20)
            c.drawString(margin, y, "Registro de préstamo")
            _draw_periodo_box(c, margin=margin, page_w=page_w, y=y, periodo=periodo)

            y -= 8 * mm
            c.setFillColorRGB(*MUTED)
            c.setFont("Helvetica", 8.5)
            c.drawString(
                margin,
                y,
                "Detalle de la solicitud · equipos en custodia temporal",
            )
            y -= 8 * mm
            y = _draw_meta_strip(
                c,
                margin=margin,
                page_w=page_w,
                content_w=content_w,
                y=y,
                meta=[
                    ("Agencia", agencia_label),
                    ("Bodega", bodega_nombre or "—"),
                    ("Solicitante", solicitud.usuario_nombre),
                    ("Emitido por", generado_por),
                ],
                close=False,
            )
            y = _draw_meta_strip(
                c,
                margin=margin,
                page_w=page_w,
                content_w=content_w,
                y=y,
                meta=[
                    ("Correo", usuario_correo or "—"),
                    ("Departamento", solicitud.departamento or "—"),
                    ("Solicitado", _fmt_fecha(solicitud.fecha_solicitud)),
                    ("Necesaria", _fmt_fecha(solicitud.fecha_necesaria)),
                ],
            )
        else:
            c.setFillColorRGB(*INK)
            c.setFont("Helvetica-Bold", 10)
            c.drawString(margin, y, "Continuación")
            y -= 8 * mm

        return _draw_table_header(
            c,
            margin=margin,
            content_w=content_w,
            page_w=page_w,
            y=y,
            cols=cols,
            xs=xs,
        )

    def draw_info_motivo(start_y: float) -> float:
        y = start_y - 2 * mm
        motivo = _txt(solicitud.motivo)
        notas = _txt(solicitud.notas_adicionales)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6.5)
        c.drawString(margin, y, "MOTIVO")
        y -= 4.5 * mm
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 9)
        for wrapped in _wrapped_lines(c, motivo, "Helvetica", 9, content_w):
            c.drawString(margin, y, wrapped)
            y -= 4.2 * mm
        y -= 2 * mm
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 6.5)
        c.drawString(margin, y, "NOTAS")
        y -= 4.5 * mm
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 9)
        for wrapped in _wrapped_lines(c, notas, "Helvetica", 9, content_w):
            c.drawString(margin, y, wrapped)
            y -= 4.2 * mm
        return y - 6 * mm

    row_y = draw_page_header(first=True)
    draw_footer()

    if not lineas:
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 10)
        c.drawString(margin, row_y, "Sin equipos en esta solicitud.")
        c.save()
        return buffer.getvalue(), page_num

    for idx, linea in enumerate(lineas):
        row_h = 11 * mm
        if row_y - row_h < footer_h + 8 * mm:
            c.showPage()
            page_num += 1
            row_y = draw_page_header(first=False)
            draw_footer()

        if idx % 2 == 1:
            c.setFillColorRGB(*ROW_ALT)
            c.rect(margin, row_y - row_h + 2 * mm, content_w, row_h, fill=1, stroke=0)

        codigo = _txt(linea.articulo_codigo)
        equipo = _txt(linea.articulo_nombre)
        detalle = _estado_linea(linea.estado_nombre, linea.dias_prorroga)
        solicitante = _txt(solicitud.usuario_nombre)
        prestamo = _fmt_fecha(linea.fecha_entrega or solicitud.fecha_solicitud)
        devolucion = _fmt_fecha(
            linea.fecha_devolucion_efectiva
            or linea.fecha_devolucion_prevista
            or linea.fecha_devolucion_real
        )
        plazo = _fmt_plazo(
            dias_prestamo=linea.dias_prestamo,
            dias_prorroga=linea.dias_prorroga,
            vencida=linea.vencida,
        )

        top_text = row_y - 3.5 * mm
        sub_text = row_y - 7.2 * mm

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(
            xs[0] + 1.5 * mm,
            top_text,
            _clip(c, codigo, "Helvetica-Bold", 8, col_w(0)),
        )
        c.drawString(xs[1], top_text, _clip(c, equipo, "Helvetica-Bold", 8, col_w(1)))
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawString(xs[1], sub_text, _clip(c, detalle, "Helvetica", 7, col_w(1)))

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 8)
        c.drawString(xs[2], top_text, _clip(c, solicitante, "Helvetica", 8, col_w(2)))
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawString(
            xs[2],
            sub_text,
            _clip(c, _txt(agencia_label).upper(), "Helvetica", 7, col_w(2)),
        )

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 8)
        c.drawString(
            xs[3],
            top_text,
            _clip(c, _txt(bodega_nombre), "Helvetica", 8, col_w(3)),
        )
        c.drawRightString(col_right(4), top_text, prestamo)
        c.drawRightString(col_right(5), top_text, devolucion)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawRightString(col_right(5), sub_text, plazo)

        row_y -= row_h

    if row_y < footer_h + 70 * mm:
        c.showPage()
        page_num += 1
        row_y = draw_page_header(first=False)
        draw_footer()

    y_after = _draw_totals_box(
        c,
        margin=margin,
        page_w=page_w,
        start_y=row_y,
        rows=[
            ("Total de líneas", str(len(lineas))),
            ("Total de equipos", str(len(lineas))),
        ],
        pendientes=pendientes,
    )
    y_after = draw_info_motivo(y_after)
    _draw_firmas(
        c,
        margin=margin,
        content_w=content_w,
        footer_h=footer_h,
        start_y=y_after,
    )

    c.save()
    return buffer.getvalue(), page_num


def render_reporte_global_pdf(
    lineas: list[LineaColaResponse],
    *,
    agencias: list[AgenciaResponse],
    agencia_filtro_label: str,
    estados_filtro_label: str,
    generado_por: str,
    bodega_por_agencia: dict[str, str] | None = None,
) -> bytes:
    """PDF reporte de préstamos (formato BodegaTI)."""
    _, page_count = _render_reporte_global_pdf_once(
        lineas,
        agencias=agencias,
        agencia_filtro_label=agencia_filtro_label,
        estados_filtro_label=estados_filtro_label,
        generado_por=generado_por,
        bodega_por_agencia=bodega_por_agencia,
        page_count=None,
    )
    pdf, _ = _render_reporte_global_pdf_once(
        lineas,
        agencias=agencias,
        agencia_filtro_label=agencia_filtro_label,
        estados_filtro_label=estados_filtro_label,
        generado_por=generado_por,
        bodega_por_agencia=bodega_por_agencia,
        page_count=page_count,
    )
    return pdf


def _render_reporte_global_pdf_once(
    lineas: list[LineaColaResponse],
    *,
    agencias: list[AgenciaResponse],
    agencia_filtro_label: str,
    estados_filtro_label: str,
    generado_por: str,
    bodega_por_agencia: dict[str, str] | None = None,
    page_count: int | None,
) -> tuple[bytes, int]:
    page_w, page_h = A4
    margin = 14 * mm
    content_w = page_w - 2 * margin
    footer_h = 12 * mm

    now = datetime.now().astimezone()
    doc_number = f"RP-{now.strftime('%Y%m%d-%H%M')}"
    emitted_at = now.strftime("%d/%m/%Y %H:%M")
    periodo = now.strftime("%m/%Y")

    buffer = BytesIO()
    c = pdfcanvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"Reporte de préstamos — {doc_number}")
    c.setAuthor("BodegaTI")

    agencia_by_uuid = {a.uuid: a for a in agencias}
    bodega_map = bodega_por_agencia or {}
    cols, xs = _layout_cols(margin, content_w)

    def col_w(i: int) -> float:
        return content_w * cols[i][1] - 2 * mm

    def col_right(i: int) -> float:
        if i + 1 < len(xs):
            return xs[i + 1] - 2 * mm
        return page_w - margin

    pendientes = sum(1 for l in lineas if l.estado_nombre in _ESTADOS_PENDIENTES)
    total_equipos = len(lineas)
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

    def draw_page_header(*, first: bool) -> float:
        y = _draw_brand_header(
            c,
            margin=margin,
            page_w=page_w,
            page_h=page_h,
            right_label="REPORTE DE PRÉSTAMOS",
            right_value=doc_number,
        )
        if first:
            c.setFillColorRGB(*INK)
            c.setFont("Helvetica-Bold", 20)
            c.drawString(margin, y, "Registro de préstamos")
            _draw_periodo_box(c, margin=margin, page_w=page_w, y=y, periodo=periodo)

            y -= 8 * mm
            c.setFillColorRGB(*MUTED)
            c.setFont("Helvetica", 8.5)
            c.drawString(
                margin,
                y,
                "Un registro por línea · equipos entregados en custodia temporal",
            )
            y -= 8 * mm
            y = _draw_meta_strip(
                c,
                margin=margin,
                page_w=page_w,
                content_w=content_w,
                y=y,
                meta=[
                    ("Agencia", agencia_filtro_label),
                    ("Estados", estados_filtro_label),
                    ("Emitido por", generado_por),
                    ("Total de registros", str(len(lineas))),
                ],
            )
        else:
            c.setFillColorRGB(*INK)
            c.setFont("Helvetica-Bold", 10)
            c.drawString(margin, y, "Continuación")
            y -= 8 * mm

        return _draw_table_header(
            c,
            margin=margin,
            content_w=content_w,
            page_w=page_w,
            y=y,
            cols=cols,
            xs=xs,
        )

    row_y = draw_page_header(first=True)
    draw_footer()

    if not lineas:
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 10)
        c.drawString(
            margin,
            row_y,
            "No hay líneas de préstamo para los filtros seleccionados.",
        )
        c.save()
        return buffer.getvalue(), page_num

    for idx, linea in enumerate(lineas):
        row_h = 11 * mm
        if row_y - row_h < footer_h + 8 * mm:
            c.showPage()
            page_num += 1
            row_y = draw_page_header(first=False)
            draw_footer()

        if idx % 2 == 1:
            c.setFillColorRGB(*ROW_ALT)
            c.rect(margin, row_y - row_h + 2 * mm, content_w, row_h, fill=1, stroke=0)

        ag = agencia_by_uuid.get(linea.agencia_uuid)
        ag_label = (ag.codigo if ag and ag.codigo else None) or (
            ag.nombre if ag else "—"
        )
        bodega = bodega_map.get(linea.agencia_uuid) or ag_label
        codigo = _txt(linea.articulo_codigo or linea.referencia)
        equipo = _txt(linea.articulo_nombre)
        estado = _estado_linea(linea.estado_nombre, linea.dias_prorroga)
        detalle = _txt(linea.motivo) if linea.motivo else estado
        solicitante = _txt(linea.usuario_nombre)
        prestamo = _fmt_fecha(linea.fecha_entrega or linea.fecha_solicitud)
        devolucion = _fmt_fecha(
            linea.fecha_devolucion_efectiva
            or linea.fecha_devolucion_prevista
            or linea.fecha_devolucion_real
        )
        plazo = _fmt_plazo(
            dias_prestamo=linea.dias_prestamo,
            dias_prorroga=linea.dias_prorroga,
            vencida=linea.vencida,
        )

        top_text = row_y - 3.5 * mm
        sub_text = row_y - 7.2 * mm

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(
            xs[0] + 1.5 * mm,
            top_text,
            _clip(c, codigo, "Helvetica-Bold", 8, col_w(0)),
        )
        c.drawString(xs[1], top_text, _clip(c, equipo, "Helvetica-Bold", 8, col_w(1)))
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawString(xs[1], sub_text, _clip(c, detalle, "Helvetica", 7, col_w(1)))

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 8)
        c.drawString(xs[2], top_text, _clip(c, solicitante, "Helvetica", 8, col_w(2)))
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawString(
            xs[2],
            sub_text,
            _clip(c, ag_label.upper(), "Helvetica", 7, col_w(2)),
        )

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 8)
        c.drawString(xs[3], top_text, _clip(c, _txt(bodega), "Helvetica", 8, col_w(3)))
        c.drawRightString(col_right(4), top_text, prestamo)
        c.drawRightString(col_right(5), top_text, devolucion)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawRightString(col_right(5), sub_text, plazo)

        row_y -= row_h

    if row_y < footer_h + 55 * mm:
        c.showPage()
        page_num += 1
        row_y = draw_page_header(first=False)
        draw_footer()

    y_after = _draw_totals_box(
        c,
        margin=margin,
        page_w=page_w,
        start_y=row_y,
        rows=[
            ("Total de préstamos", str(len(lineas))),
            ("Total de equipos entregados", str(total_equipos)),
        ],
        pendientes=pendientes,
    )
    _draw_firmas(
        c,
        margin=margin,
        content_w=content_w,
        footer_h=footer_h,
        start_y=y_after,
    )

    c.save()
    return buffer.getvalue(), page_num


async def generar_reporte_global(
    conn: asyncpg.Connection,
    usuario: UsuarioEnSesion,
    *,
    agencia_uuid: str | None = None,
    estados: list[str] | None = None,
) -> tuple[bytes, str]:
    lineas = await SolicitudRepository(conn).listar_lineas_reporte(
        agencia_uuid=agencia_uuid,
        estados=estados,
    )
    agencias = await AgenciaRepository(conn).listar()
    bodegas = await BodegaRepository(conn).listar()
    bodega_por_agencia: dict[str, str] = {}
    for b in bodegas:
        if b.activa and b.agencia_uuid not in bodega_por_agencia:
            bodega_por_agencia[b.agencia_uuid] = b.nombre

    if agencia_uuid:
        ag = next((a for a in agencias if a.uuid == agencia_uuid), None)
        agencia_label = (ag.codigo or ag.nombre) if ag else agencia_uuid
    else:
        agencia_label = "Todas"

    if estados:
        estados_label = ", ".join(_estado_label(e) for e in estados)
    else:
        estados_label = "Todos"

    contenido = render_reporte_global_pdf(
        lineas,
        agencias=agencias,
        agencia_filtro_label=agencia_label,
        estados_filtro_label=estados_label,
        generado_por=usuario.correo,
        bodega_por_agencia=bodega_por_agencia,
    )

    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M")
    scope = _compact(agencia_label) or "todas"
    nombre = f"reporte-prestamos-{scope}-{stamp}.pdf"

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="GENERAR_REPORTE_MOVIMIENTOS",
        detalles={
            "agencia_uuid": agencia_uuid,
            "agencia_filtro": agencia_label,
            "estados": estados,
            "lineas": len(lineas),
            "archivo": nombre,
            "formato": "pdf",
            "plantilla": "reporte-prestamos-bodega-ti",
        },
    )
    return contenido, nombre


async def _correo_usuario(conn: asyncpg.Connection, usuario_uuid: str) -> str | None:
    row = await conn.fetchrow(
        f"SELECT correo FROM {settings.DB_SCHEMA}.usuario WHERE uuid = $1",
        usuario_uuid,
    )
    return str(row["correo"]) if row and row["correo"] else None


async def _resolver_bodega_nombre(
    conn: asyncpg.Connection,
    solicitud: SolicitudResponse,
) -> str | None:
    """Bodega desde el primer artículo de la solicitud; si no, primera bodega de la agencia."""
    if solicitud.lineas:
        art = await ArticuloRepository(conn).obtener_por_uuid(
            solicitud.lineas[0].articulo_uuid
        )
        if art and art.bodega_uuid:
            bodega = await BodegaRepository(conn).obtener_por_uuid(art.bodega_uuid)
            if bodega:
                return bodega.nombre

    bodegas = await BodegaRepository(conn).listar()
    for b in bodegas:
        if b.agencia_uuid == solicitud.agencia_uuid and b.activa:
            return b.nombre
    return None


async def generar_y_registrar(
    conn: asyncpg.Connection,
    solicitud_uuid: str,
    usuario: UsuarioEnSesion,
) -> tuple[bytes, str]:
    from app.services.solicitud_documento_caso import (
        construir_casos,
        render_documento_prestamo_pdf,
    )

    solicitud = await solicitud_service.obtener_solicitud(conn, solicitud_uuid, usuario)

    agencia = await AgenciaRepository(conn).obtener_por_uuid(solicitud.agencia_uuid)
    agencia_nombre = agencia.nombre if agencia else solicitud.agencia_uuid
    agencia_codigo = agencia.codigo if agencia else None
    correo = await _correo_usuario(conn, solicitud.usuario_uuid)
    bodega_nombre = await _resolver_bodega_nombre(conn, solicitud)

    art_repo = ArticuloRepository(conn)
    articulos_por_uuid: dict = {}
    for linea in solicitud.lineas:
        if linea.articulo_uuid in articulos_por_uuid:
            continue
        art = await art_repo.obtener_por_uuid(linea.articulo_uuid)
        if art:
            articulos_por_uuid[linea.articulo_uuid] = art

    # A qué manos llega cada línea. Consulta aparte de `listar_lineas` porque el
    # RUT y las custodias cerradas solo los usa el PDF: publicarlas en el schema
    # las expondría en todos los endpoints de solicitud sin que nadie las pida.
    custodia = await SolicitudRepository(conn).custodia_para_documento(solicitud_uuid)
    casos = construir_casos(solicitud, articulos_por_uuid, custodia_por_linea=custodia)
    contenido = render_documento_prestamo_pdf(
        solicitud,
        casos=casos,
        agencia_nombre=agencia_nombre,
        agencia_codigo=agencia_codigo,
        bodega_nombre=bodega_nombre,
        usuario_correo=correo,
        # El NOMBRE de quien imprime, no su correo, y rotulado «Impreso por»:
        # antes ese correo iba bajo la raya de «quien realiza la entrega».
        impreso_por=usuario.nombre or usuario.correo,
    )

    ref_safe = "".join(
        ch if ch.isalnum() or ch in "-_" else "-" for ch in solicitud.referencia
    )
    nombre = f"solicitud-{ref_safe or solicitud.uuid}.pdf"

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="GENERAR_DOCUMENTO_SOLICITUD",
        detalles={
            "solicitud_uuid": solicitud.uuid,
            "referencia": solicitud.referencia,
            "agencia_uuid": solicitud.agencia_uuid,
            "agencia_codigo": agencia_codigo,
            "lineas": len(solicitud.lineas),
            "archivo": nombre,
            "formato": "pdf",
            "plantilla": "carta-responsiva-bodega-ti",
            "casos_con_foto": sum(1 for c in casos if c.foto_articulo),
        },
    )
    return contenido, nombre


def response_descarga(contenido: bytes, nombre_archivo: str) -> Response:
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo}"',
            "Cache-Control": "no-store",
        },
    )
