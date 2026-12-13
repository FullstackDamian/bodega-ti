import { cargar, lienzo } from './imagen.utils';

/** Tope de la API y de la tabla `articulo_imagen`. */
export const MAX_BYTES_FOTO = 40_000;

const MAX_BYTES_ORIGINAL = 20 * 1024 * 1024;

/** Primero se baja la calidad; solo si no alcanza, también el tamaño. */
const LADOS = [800, 640, 480, 320];
const CALIDADES = [0.75, 0.6, 0.45];

/**
 * Reduce la foto antes de enviarla y la devuelve como data URL.
 *
 * El original no sale del navegador, y con él se quedan sus metadatos, que en
 * una foto de móvil pueden incluir dónde se hizo.
 */
export async function comprimirFoto(archivo: File): Promise<string> {
  if (!archivo.type.startsWith('image/')) throw new Error('Elige un archivo de imagen.');
  if (archivo.size > MAX_BYTES_ORIGINAL) throw new Error('La imagen supera los 20 MB.');

  const imagen = await cargar(archivo);
  const w = imagen.naturalWidth || LADOS[0];
  const h = imagen.naturalHeight || LADOS[0];

  for (const lado of LADOS) {
    // Nunca se agranda: ocuparía más sin verse mejor.
    const escala = Math.min(1, lado / Math.max(w, h));
    const { canvas, ctx } = lienzo(
      Math.max(1, Math.round(w * escala)),
      Math.max(1, Math.round(h * escala)),
    );
    ctx.drawImage(imagen, 0, 0, canvas.width, canvas.height);

    for (const calidad of CALIDADES) {
      let url = canvas.toDataURL('image/webp', calidad);
      if (!url.startsWith('data:image/webp')) {
        // Safari no escribe WebP y devuelve PNG. JPEG no tiene transparencia:
        // sin fondo blanco, saldría en negro.
        ctx.globalCompositeOperation = 'destination-over';
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        url = canvas.toDataURL('image/jpeg', calidad);
      }
      if (bytesDeDataUrl(url) <= MAX_BYTES_FOTO) return url;
    }
  }
  throw new Error('No se pudo reducir la imagen lo suficiente. Prueba con otra.');
}

export function bytesDeDataUrl(url: string): number {
  const datos = url.slice(url.indexOf(',') + 1);
  return Math.floor((datos.length * 3) / 4) - (datos.match(/=+$/)?.[0].length ?? 0);
}
