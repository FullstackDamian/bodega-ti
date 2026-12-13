import { labelAgencia } from '../../core/models/agencia.model';
import { Equipo } from '../../core/models/equipo.model';
import { ESTADOS_SOLICITUD, Solicitud } from '../../core/models/solicitud.model';

export interface FilaDocumentoSolicitud {
  solicitud: Solicitud;
  equipo: Equipo | undefined;
  agenciaLabel: string;
}

function labelEstado(estado: string): string {
  return ESTADOS_SOLICITUD.find((e) => e.value === estado)?.label ?? estado;
}

function refSolicitud(s: Solicitud): string {
  return s.referencia ?? `#${s.id}`;
}

function esc(text: string | undefined): string {
  return (text ?? '—')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function filasHtml(filas: FilaDocumentoSolicitud[]): string {
  if (!filas.length) {
    return '<p class="empty">No hay solicitudes para este criterio.</p>';
  }

  return `
    <table>
      <thead>
        <tr>
          <th>Ref.</th>
          <th>Fecha</th>
          <th>Agencia</th>
          <th>Solicitante</th>
          <th>Correo</th>
          <th>Departamento</th>
          <th>Equipo</th>
          <th>Código</th>
          <th>Entrega est.</th>
          <th>Estado</th>
        </tr>
      </thead>
      <tbody>
        ${filas
          .map(
            (f) => `
          <tr>
            <td><strong>${esc(refSolicitud(f.solicitud))}</strong></td>
            <td>${esc(f.solicitud.fechaSolicitud)}</td>
            <td>${esc(f.agenciaLabel)}</td>
            <td>${esc(f.solicitud.solicitante)}</td>
            <td>${esc(f.solicitud.correo)}</td>
            <td>${esc(f.solicitud.departamento)}</td>
            <td>${esc(f.equipo?.nombre)}</td>
            <td><code>${esc(f.equipo?.codigo)}</code></td>
            <td>${esc(f.solicitud.fechaNecesaria ?? 'Permanente')}</td>
            <td><span class="estado estado--${f.solicitud.estado}">${esc(labelEstado(f.solicitud.estado))}</span></td>
          </tr>
          <tr class="detalle">
            <td colspan="10">
              <strong>Motivo:</strong> ${esc(f.solicitud.motivo)}
              ${
                f.solicitud.observaciones
                  ? `<br><strong>Notas:</strong> ${esc(f.solicitud.observaciones)}`
                  : ''
              }
            </td>
          </tr>`
          )
          .join('')}
      </tbody>
    </table>`;
}

function buildHtml(titulo: string, subtitulo: string, filas: FilaDocumentoSolicitud[], generadoEn: string): string {
  const porAgencia = new Map<string, FilaDocumentoSolicitud[]>();
  for (const f of filas) {
    const key = f.agenciaLabel;
    if (!porAgencia.has(key)) porAgencia.set(key, []);
    porAgencia.get(key)!.push(f);
  }

  const cuerpo =
    porAgencia.size <= 1
      ? filasHtml(filas)
      : [...porAgencia.entries()]
          .map(
            ([ag, items]) => `
        <section class="bloque-agencia">
          <h2>${esc(ag)} <span class="count">${items.length} solicitud${items.length === 1 ? '' : 'es'}</span></h2>
          ${filasHtml(items)}
        </section>`
          )
          .join('');

  return `<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <title>${esc(titulo)}</title>
  <style>
    * { box-sizing: border-box; }
    body { font-family: 'Segoe UI', system-ui, sans-serif; color: #0f172a; margin: 0; padding: 2rem; background: #f8fafc; }
    .doc { max-width: 1100px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 2rem; }
    .doc-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; border-bottom: 2px solid #1a1b5e; padding-bottom: 1rem; margin-bottom: 1.5rem; }
    .brand { font-size: 1.35rem; font-weight: 800; color: #1a1b5e; letter-spacing: -0.02em; }
    .brand small { display: block; font-size: 0.75rem; font-weight: 500; color: #64748b; margin-top: 0.2rem; }
    .meta { text-align: right; font-size: 0.8rem; color: #64748b; }
    h1 { margin: 0 0 0.35rem; font-size: 1.25rem; }
    .sub { margin: 0 0 1.25rem; color: #64748b; font-size: 0.88rem; }
    h2 { font-size: 1rem; margin: 1.5rem 0 0.75rem; color: #1a1b5e; display: flex; align-items: center; gap: 0.5rem; }
    .count { font-size: 0.75rem; font-weight: 600; color: #64748b; background: #f1f5f9; padding: 0.15rem 0.5rem; border-radius: 999px; }
    table { width: 100%; border-collapse: collapse; font-size: 0.78rem; margin-bottom: 0.5rem; }
    th, td { border: 1px solid #e2e8f0; padding: 0.45rem 0.55rem; text-align: left; vertical-align: top; }
    th { background: #f1f5f9; font-weight: 700; color: #334155; }
    tr.detalle td { background: #fafbfc; color: #475569; font-size: 0.74rem; border-top: none; }
    code { font-size: 0.72rem; background: #eff6ff; color: #1d4ed8; padding: 0.1rem 0.35rem; border-radius: 4px; }
    .estado { display: inline-block; padding: 0.12rem 0.45rem; border-radius: 999px; font-size: 0.68rem; font-weight: 700; }
    .estado--pendiente { background: #fef3c7; color: #b45309; }
    .estado--aprobada { background: #dbeafe; color: #1d4ed8; }
    .estado--rechazada { background: #fee2e2; color: #dc2626; }
    .estado--entregada { background: #d1fae5; color: #059669; }
    .estado--devuelta { background: #e0e7ff; color: #4338ca; }
    .estado--cancelada { background: #f1f5f9; color: #64748b; }
    .empty { color: #94a3b8; font-style: italic; }
    .foot { margin-top: 2rem; padding-top: 1rem; border-top: 1px solid #e2e8f0; font-size: 0.72rem; color: #94a3b8; }
    .no-print { margin-bottom: 1rem; }
    .no-print button { background: #1a1b5e; color: #fff; border: none; padding: 0.55rem 1.1rem; border-radius: 8px; font-weight: 600; cursor: pointer; margin-right: 0.5rem; }
    .no-print button.secondary { background: #fff; color: #1a1b5e; border: 1px solid #cbd5e1; }
    @media print {
      body { background: #fff; padding: 0; }
      .doc { border: none; border-radius: 0; padding: 0; }
      .no-print { display: none; }
    }
  </style>
</head>
<body>
  <div class="no-print">
    <button type="button" onclick="window.print()">Imprimir / Guardar PDF</button>
    <button type="button" class="secondary" onclick="window.close()">Cerrar</button>
  </div>
  <article class="doc">
    <header class="doc-head">
      <div>
        <div class="brand">BodegaTI<small>Portal de inventario — Bodega</small></div>
      </div>
      <div class="meta">
        Generado: ${esc(generadoEn)}<br>
        Total: ${filas.length} solicitud${filas.length === 1 ? '' : 'es'}
      </div>
    </header>
    <h1>${esc(titulo)}</h1>
    <p class="sub">${esc(subtitulo)}</p>
    ${cuerpo}
    <footer class="foot">
      Documento generado automáticamente desde el módulo de Movimientos · BodegaTI Inventario
    </footer>
  </article>
</body>
</html>`;
}

export function abrirDocumentoSolicitudes(
  titulo: string,
  subtitulo: string,
  filas: FilaDocumentoSolicitud[]
): void {
  const generadoEn = new Date().toLocaleString('es-CL', {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
  const html = buildHtml(titulo, subtitulo, filas, generadoEn);
  const ventana = window.open('', '_blank', 'noopener,noreferrer,width=1100,height=800');
  if (!ventana) {
    alert('Permite ventanas emergentes para ver el documento.');
    return;
  }
  ventana.document.open();
  ventana.document.write(html);
  ventana.document.close();
  ventana.focus();
}

export function filasDocumentoDesdeSolicitudes(
  solicitudes: Solicitud[],
  resolverEquipo: (id: string) => Equipo | undefined
): FilaDocumentoSolicitud[] {
  return solicitudes.map((solicitud) => {
    const equipo = resolverEquipo(solicitud.equipoId);
    const agencia = equipo?.agencia ?? 'andes';
    return {
      solicitud,
      equipo,
      agenciaLabel: labelAgencia(agencia),
    };
  });
}
