/** Dispara la descarga de un Blob como archivo local. */
export function descargarBlobComoArchivo(blob: Blob, nombreArchivo: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = nombreArchivo;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1500);
}

export function nombreArchivoDocumentoSolicitud(referenciaOrUuid: string): string {
  const safe = (referenciaOrUuid || 'solicitud')
    .trim()
    .replace(/[^a-zA-Z0-9-_]+/g, '-');
  return `solicitud-${safe || 'documento'}.pdf`;
}

export function nombreArchivoReporteMovimientos(scope = 'todas'): string {
  const safe = (scope || 'todas').trim().replace(/[^a-zA-Z0-9-_]+/g, '-') || 'todas';
  const stamp = new Date()
    .toISOString()
    .slice(0, 16)
    .replace(/[-:T]/g, '');
  return `reporte-prestamos-${safe}-${stamp}.pdf`;
}

export function nombreArchivoInventarioAgencia(scope = 'agencia'): string {
  const safe = (scope || 'agencia').trim().replace(/[^a-zA-Z0-9-_]+/g, '-') || 'agencia';
  const stamp = new Date()
    .toISOString()
    .slice(0, 16)
    .replace(/[-:T]/g, '');
  return `inventario-${safe}-${stamp}.pdf`;
}

/**
 * Extrae un mensaje legible de errores HTTP con `responseType: 'blob'`
 * (el body suele venir como Blob JSON de FastAPI).
 */
export async function mensajeErrorDescargaBlob(
  err: unknown,
  fallback = 'No fue posible descargar el documento.',
): Promise<string> {
  const body = (err as { error?: unknown } | null)?.error;
  if (body instanceof Blob) {
    try {
      const text = (await body.text()).trim();
      if (text) {
        try {
          const json = JSON.parse(text) as { detail?: unknown };
          const detail = json?.detail;
          if (typeof detail === 'string' && detail.trim()) {
            return detail.trim();
          }
          if (Array.isArray(detail)) {
            const parts = detail
              .map((item) => {
                if (typeof item === 'string') return item;
                if (item && typeof item === 'object' && 'msg' in item) {
                  const msg = (item as { msg?: unknown }).msg;
                  return typeof msg === 'string' ? msg : '';
                }
                return '';
              })
              .filter(Boolean);
            if (parts.length) return parts.join(' · ');
          }
        } catch {
          return text.slice(0, 240);
        }
      }
    } catch {
      /* ignore */
    }
  }
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail?: unknown }).detail;
    if (typeof detail === 'string' && detail.trim()) {
      return detail.trim();
    }
  }
  const status = (err as { status?: number } | null)?.status;
  if (status === 401 || status === 403) {
    return 'No tienes permiso para descargar este documento.';
  }
  if (status === 404) {
    return 'No se encontró el documento solicitado.';
  }
  return fallback;
}
