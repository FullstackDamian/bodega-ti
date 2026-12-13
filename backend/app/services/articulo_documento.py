"""PDF de inventario — listado de artículos por agencia (formato BodegaTI)."""

from __future__ import annotations

import unicodedata
from datetime import datetime
from io import BytesIO

import asyncpg
from fastapi import Response
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas

from app.repositories.agencia_repository import AgenciaRepository
from app.repositories.articulo_repository import ArticuloRepository
from app.repositories.bodega_repository import BodegaRepository
from app.repositories.log_acceso_repository import LogAccesoRepository
from app.schemas.articulo import ArticuloResponse
from app.schemas.usuario import UsuarioEnSesion
from app.services.solicitud_documento import (
    BORDER,
    INK,
    MUTED,
    ROW_ALT,
    _clip,
    _draw_brand_header,
    _draw_doc_footer,
    _draw_meta_strip,
    _draw_periodo_box,
    _draw_table_header,
    _txt,
)

_COLS_INVENTARIO = (
    ("Código", 0.14),
    ("Nombre / categoría", 0.32),
    ("Bodega", 0.18),
    ("Estado", 0.14),
    ("Serie", 0.12),
    ("Asignado", 0.10),
)


def _compact(value: str) -> str:
    text = unicodedata.normalize("NFD", (value or "").strip().lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return "".join(c for c in text if c.isalnum())


def _layout_cols_inv(
    margin: float, content_w: float
) -> tuple[list[tuple[str, float]], list[float]]:
    total_frac = sum(f for _, f in _COLS_INVENTARIO) or 1.0
    cols = [(label, frac / total_frac) for label, frac in _COLS_INVENTARIO]
    xs: list[float] = []
    acc = margin
    for _, frac in cols:
        xs.append(acc)
        acc += content_w * frac
    return cols, xs


def render_inventario_agencia_pdf(
    articulos: list[ArticuloResponse],
    *,
    agencia_label: str,
    bodega_por_uuid: dict[str, str],
    generado_por: str,
) -> bytes:
    _, page_count = _render_inventario_once(
        articulos,
        agencia_label=agencia_label,
        bodega_por_uuid=bodega_por_uuid,
        generado_por=generado_por,
        page_count=None,
    )
    pdf, _ = _render_inventario_once(
        articulos,
        agencia_label=agencia_label,
        bodega_por_uuid=bodega_por_uuid,
        generado_por=generado_por,
        page_count=page_count,
    )
    return pdf


def _render_inventario_once(
    articulos: list[ArticuloResponse],
    *,
    agencia_label: str,
    bodega_por_uuid: dict[str, str],
    generado_por: str,
    page_count: int | None,
) -> tuple[bytes, int]:
    page_w, page_h = A4
    margin = 14 * mm
    content_w = page_w - 2 * margin
    footer_h = 12 * mm

    now = datetime.now().astimezone()
    doc_number = f"INV-{now.strftime('%Y%m%d-%H%M')}"
    emitted_at = now.strftime("%d/%m/%Y %H:%M")
    periodo = now.strftime("%m/%Y")

    buffer = BytesIO()
    c = pdfcanvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"Inventario — {agencia_label} — {doc_number}")
    c.setAuthor("BodegaTI")

    cols, xs = _layout_cols_inv(margin, content_w)
    page_num = 1

    por_estado: dict[str, int] = {}
    for art in articulos:
        key = (art.estado_nombre or "—").strip() or "—"
        por_estado[key] = por_estado.get(key, 0) + 1

    def col_w(i: int) -> float:
        return content_w * cols[i][1] - 2 * mm

    def col_right(i: int) -> float:
        if i + 1 < len(xs):
            return xs[i + 1] - 2 * mm
        return page_w - margin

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
            right_label="INVENTARIO DE EQUIPOS",
            right_value=doc_number,
        )
        if first:
            c.setFillColorRGB(*INK)
            c.setFont("Helvetica-Bold", 20)
            c.drawString(margin, y, "Registro de inventario")
            _draw_periodo_box(c, margin=margin, page_w=page_w, y=y, periodo=periodo)

            y -= 8 * mm
            c.setFillColorRGB(*MUTED)
            c.setFont("Helvetica", 8.5)
            c.drawString(
                margin,
                y,
                "Catálogo de equipos de la agencia seleccionada",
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
                    ("Emitido por", generado_por),
                    ("Total equipos", str(len(articulos))),
                    ("Estados", str(len(por_estado))),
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

    if not articulos:
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 10)
        c.drawString(margin, row_y, "No hay artículos registrados en esta agencia.")
        c.save()
        return buffer.getvalue(), page_num

    for idx, art in enumerate(articulos):
        row_h = 11 * mm
        if row_y - row_h < footer_h + 8 * mm:
            c.showPage()
            page_num += 1
            row_y = draw_page_header(first=False)
            draw_footer()

        if idx % 2 == 1:
            c.setFillColorRGB(*ROW_ALT)
            c.rect(margin, row_y - row_h + 2 * mm, content_w, row_h, fill=1, stroke=0)

        codigo = _txt(art.codigo)
        nombre = _txt(art.nombre)
        categoria = _txt(art.categoria_nombre)
        subcategoria = _txt(art.subcategoria_nombre)
        detalle_cat = (
            categoria
            if subcategoria == "—"
            else (f"{categoria} · {subcategoria}" if categoria != "—" else subcategoria)
        )
        bodega = _txt(bodega_por_uuid.get(art.bodega_uuid) or None)
        estado = _txt(art.estado_nombre)
        serie = _txt(art.numero_serie)
        asignado = _txt(art.asignado_a)

        top_text = row_y - 3.5 * mm
        sub_text = row_y - 7.2 * mm

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(
            xs[0] + 1.5 * mm,
            top_text,
            _clip(c, codigo, "Helvetica-Bold", 8, col_w(0)),
        )
        c.drawString(xs[1], top_text, _clip(c, nombre, "Helvetica-Bold", 8, col_w(1)))
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 7)
        c.drawString(xs[1], sub_text, _clip(c, detalle_cat, "Helvetica", 7, col_w(1)))

        c.setFillColorRGB(*INK)
        c.setFont("Helvetica", 8)
        c.drawString(xs[2], top_text, _clip(c, bodega, "Helvetica", 8, col_w(2)))
        c.drawString(xs[3], top_text, _clip(c, estado, "Helvetica", 8, col_w(3)))
        c.drawRightString(
            col_right(4),
            top_text,
            _clip(c, serie, "Helvetica", 8, col_w(4)),
        )
        c.drawRightString(
            col_right(5),
            top_text,
            _clip(c, asignado, "Helvetica", 8, col_w(5)),
        )

        row_y -= row_h

    if row_y < footer_h + 40 * mm:
        c.showPage()
        page_num += 1
        row_y = draw_page_header(first=False)
        draw_footer()

    y = row_y - 4 * mm
    box_w = 78 * mm
    x0 = page_w - margin - box_w
    resumen = [("Total de equipos", str(len(articulos)))]
    for nombre_estado, cant in sorted(por_estado.items(), key=lambda x: (-x[1], x[0])):
        resumen.append((nombre_estado, str(cant)))
    for lab, val in resumen:
        c.setStrokeColorRGB(*BORDER)
        c.setLineWidth(0.6)
        c.line(x0, y, page_w - margin, y)
        c.setFillColorRGB(*MUTED)
        c.setFont("Helvetica", 8.5)
        c.drawString(x0, y - 4.5 * mm, _clip(c, lab, "Helvetica", 8.5, box_w - 20 * mm))
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawRightString(page_w - margin, y - 4.5 * mm, val)
        y -= 7 * mm
    c.setStrokeColorRGB(*INK)
    c.setLineWidth(1.4)
    c.line(x0, y, page_w - margin, y)

    c.save()
    return buffer.getvalue(), page_num


async def generar_reporte_agencia(
    conn: asyncpg.Connection,
    usuario: UsuarioEnSesion,
    *,
    agencia_uuid: str,
) -> tuple[bytes, str]:
    agencia = await AgenciaRepository(conn).obtener_por_uuid(agencia_uuid)
    if agencia is None:
        from app.core.exceptions import RecursoNoEncontradoError

        raise RecursoNoEncontradoError(f"No existe agencia con uuid {agencia_uuid}")

    articulos = await ArticuloRepository(conn).listar(agencia_uuid=agencia_uuid)
    bodegas = await BodegaRepository(conn).listar()
    bodega_por_uuid = {b.uuid: b.nombre for b in bodegas}

    agencia_label = agencia.codigo or agencia.nombre
    contenido = render_inventario_agencia_pdf(
        articulos,
        agencia_label=agencia_label,
        bodega_por_uuid=bodega_por_uuid,
        generado_por=usuario.correo,
    )

    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M")
    scope = _compact(agencia_label) or "agencia"
    nombre = f"inventario-{scope}-{stamp}.pdf"

    LogAccesoRepository.registrar_en_background(
        usuario_correo=usuario.correo,
        accion="GENERAR_REPORTE_INVENTARIO",
        detalles={
            "agencia_uuid": agencia_uuid,
            "agencia": agencia_label,
            "articulos": len(articulos),
            "archivo": nombre,
            "formato": "pdf",
            "plantilla": "inventario-bodega-ti",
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
