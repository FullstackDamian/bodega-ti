import { trazarSilueta } from './trazo-icono.utils';

/**
 * Convierte la imagen que elige el usuario en un icono para el menú.
 *
 * Los iconos del menú cambian de color solos: gris, blanco al seleccionarlos,
 * claro u oscuro según el tema. Para que uno propio haga lo mismo se toma solo
 * su SILUETA y se pasa a trazo; el color lo pone la pantalla.
 */
const LADO = 128;
const MARGEN = 6;
const MAX_BYTES = 5 * 1024 * 1024;

export const FORMATOS_ICONO = 'image/png,image/svg+xml,image/webp,image/jpeg';

/**
 * Deja en `datos` (RGBA) solo la silueta, en negro. Devuelve el recuadro que
 * ocupa, o null si no se distingue ninguna.
 *
 * Con fondo transparente, la silueta es lo que no lo es. Sin transparencia se
 * toma como fondo el color de las esquinas, y cuenta lo que contrasta con él.
 */
export function extraerSilueta(
  datos: Uint8ClampedArray,
  ancho: number,
  alto: number,
): { x: number; y: number; ancho: number; alto: number } | null {
  const brillo = (p: number) =>
    0.299 * datos[p * 4] + 0.587 * datos[p * 4 + 1] + 0.114 * datos[p * 4 + 2];
  const total = ancho * alto;

  let opaca = true;
  for (let p = 0; p < total && opaca; p++) opaca = datos[p * 4 + 3] > 250;

  let alfa = (p: number) => datos[p * 4 + 3];
  if (opaca) {
    const esquinas = [0, ancho - 1, total - ancho, total - 1];
    const fondo = esquinas.reduce((suma, p) => suma + brillo(p), 0) / esquinas.length;
    let contraste = 0;
    for (let p = 0; p < total; p++) contraste = Math.max(contraste, Math.abs(brillo(p) - fondo));
    if (contraste < 40) return null;
    alfa = (p) => (Math.abs(brillo(p) - fondo) / contraste) * 255;
  }

  let [x0, y0, x1, y1] = [ancho, alto, -1, -1];
  for (let p = 0; p < total; p++) {
    const a = alfa(p);
    datos[p * 4] = datos[p * 4 + 1] = datos[p * 4 + 2] = 0;
    datos[p * 4 + 3] = a;
    // Por debajo de esto es ruido de compresión, no dibujo.
    if (a < 24) continue;
    const x = p % ancho;
    const y = Math.floor(p / ancho);
    x0 = Math.min(x0, x);
    x1 = Math.max(x1, x);
    y0 = Math.min(y0, y);
    y1 = Math.max(y1, y);
  }
  return x1 < 0 ? null : { x: x0, y: y0, ancho: x1 - x0 + 1, alto: y1 - y0 + 1 };
}

/** Devuelve el trazo del icono. Rechaza con un mensaje para mostrar. */
export async function imagenATrazo(archivo: File): Promise<string> {
  if (!FORMATOS_ICONO.split(',').includes(archivo.type)) {
    throw new Error('Elige una imagen PNG, SVG, WebP o JPG.');
  }
  if (archivo.size > MAX_BYTES) throw new Error('La imagen supera los 5 MB.');

  const imagen = await cargar(archivo);
  // Un SVG puede no declarar medidas.
  const w = imagen.naturalWidth || LADO;
  const h = imagen.naturalHeight || LADO;
  const escala = (LADO * 2) / Math.max(w, h);
  const origen = lienzo(Math.max(1, Math.round(w * escala)), Math.max(1, Math.round(h * escala)));
  origen.ctx.drawImage(imagen, 0, 0, origen.canvas.width, origen.canvas.height);

  const pixeles = origen.ctx.getImageData(0, 0, origen.canvas.width, origen.canvas.height);
  const caja = extraerSilueta(pixeles.data, pixeles.width, pixeles.height);
  if (!caja) {
    throw new Error('No se distingue el dibujo. Prueba con uno que contraste con el fondo.');
  }
  origen.ctx.putImageData(pixeles, 0, 0);

  // Se recorta al dibujo y se centra: si no, los márgenes de cada archivo
  // harían que unos iconos se vieran más pequeños que otros.
  const util = LADO - MARGEN * 2;
  const f = util / Math.max(caja.ancho, caja.alto);
  const [dw, dh] = [caja.ancho * f, caja.alto * f];
  const salida = lienzo(LADO, LADO);
  salida.ctx.drawImage(
    origen.canvas,
    caja.x,
    caja.y,
    caja.ancho,
    caja.alto,
    (LADO - dw) / 2,
    (LADO - dh) / 2,
    dw,
    dh,
  );
  const { data } = salida.ctx.getImageData(0, 0, LADO, LADO);
  const trazo = trazarSilueta(
    data.filter((_, i) => i % 4 === 3),
    LADO,
  );
  if (!trazo) {
    throw new Error('El dibujo tiene demasiado detalle para un icono. Prueba con uno más simple.');
  }
  return trazo;
}

function lienzo(ancho: number, alto: number) {
  const canvas = document.createElement('canvas');
  canvas.width = ancho;
  canvas.height = alto;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) throw new Error('El navegador no pudo preparar la imagen.');
  ctx.imageSmoothingQuality = 'high';
  return { canvas, ctx };
}

function cargar(archivo: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(archivo);
    const imagen = new Image();
    imagen.onload = () => {
      URL.revokeObjectURL(url);
      resolve(imagen);
    };
    imagen.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('No se pudo abrir la imagen.'));
    };
    imagen.src = url;
  });
}
