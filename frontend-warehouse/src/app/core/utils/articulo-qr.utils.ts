import { environment } from '../../../environments/environment';

export { badgeTipoDesdeEstado } from './estado-colores.utils';

const UUID_RE =
  /[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}/i;

export const QR_PUBLIC_ORIGIN_KEY = 'bodega_qr_public_origin';

export const MSG_AGENCIA_SIN_ACCESO =
  'No posee acceso a la información de esta agencia.';

/** ¿El origen apunta a localhost / loopback? (el teléfono no puede abrirlo). */
export function isLoopbackOrigin(origin: string): boolean {
  try {
    const host = new URL(origin).hostname.toLowerCase();
    return host === 'localhost' || host === '127.0.0.1' || host === '[::1]' || host === '::1';
  } catch {
    return /localhost|127\.0\.0\.1/i.test(origin);
  }
}

/**
 * Origen que se imprime en el QR físico.
 * Prioridad: localStorage → environment.appPublicUrl → window.location.origin
 */
export function getQrPublicOrigin(): string {
  try {
    const stored = localStorage.getItem(QR_PUBLIC_ORIGIN_KEY)?.trim();
    if (stored) return stored.replace(/\/$/, '');
  } catch {
    /* ignore */
  }

  const fromEnv = (environment.appPublicUrl ?? '').trim();
  if (fromEnv) return fromEnv.replace(/\/$/, '');

  if (typeof window !== 'undefined' && window.location?.origin) {
    return window.location.origin.replace(/\/$/, '');
  }
  return '';
}

export function setQrPublicOrigin(origin: string): void {
  const clean = origin.trim().replace(/\/$/, '');
  try {
    if (!clean) {
      localStorage.removeItem(QR_PUBLIC_ORIGIN_KEY);
      return;
    }
    localStorage.setItem(QR_PUBLIC_ORIGIN_KEY, clean);
  } catch {
    /* ignore */
  }
}

/** getUserMedia solo funciona en contexto seguro (HTTPS o localhost). */
export function puedeUsarCamaraEnEsteOrigen(): boolean {
  return typeof window !== 'undefined' && window.isSecureContext;
}

/** URL absoluta que abre la ficha del equipo al escanear el QR físico. */
export function buildArticuloQrUrl(
  articuloUuid: string,
  origin: string = getQrPublicOrigin()
): string {
  const base = (origin || '').replace(/\/$/, '');
  return `${base}/equipo/${articuloUuid}`;
}

/** Extrae el UUID del artículo desde un QR (URL, JSON legacy o UUID plano). */
export function extractArticuloUuidFromQr(raw: string): string | null {
  const text = (raw ?? '').trim();
  if (!text) return null;

  try {
    const url = new URL(text);
    const fromPath = url.pathname.match(/\/equipo\/([0-9a-f-]{36})/i);
    if (fromPath?.[1]) return fromPath[1];
  } catch {
    /* no es URL absoluta */
  }

  const relative = text.match(/(?:^|\/)equipo\/([0-9a-f-]{36})/i);
  if (relative?.[1]) return relative[1];

  try {
    const data = JSON.parse(text) as {
      tipo?: string;
      id?: string;
      articulo_uuid?: string;
    };
    if (typeof data.articulo_uuid === 'string' && UUID_RE.test(data.articulo_uuid)) {
      return data.articulo_uuid;
    }
    if (data.tipo === 'equipo' && typeof data.id === 'string' && UUID_RE.test(data.id)) {
      return data.id;
    }
  } catch {
    /* no es JSON */
  }

  if (text.length === 36 && UUID_RE.test(text)) return text;

  const found = text.match(UUID_RE);
  return found?.[0] ?? null;
}

export function mensajeErrorCamara(): string {
  if (!puedeUsarCamaraEnEsteOrigen()) {
    return (
      'El navegador bloquea la cámara en HTTP con IP de red. ' +
      'Abre la app con HTTPS (README, sección «Códigos QR») o usa localhost en este mismo dispositivo.'
    );
  }
  return 'No se pudo acceder a la cámara. Revisa los permisos del navegador.';
}
