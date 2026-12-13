/** Coordenadas resueltas en runtime; la BD solo guarda `etiqueta` como texto. */
export interface Ubicacion {
  etiqueta: string;
  latitud: number;
  longitud: number;
}

/** Vista inicial del mapa en el drawer de bodega (mismo sesgo que Photon). */
export const UBICACION_MAPA_DEFAULT: Ubicacion = {
  etiqueta: "Santiago, Chile",
  latitud: -33.4489,
  longitud: -70.6693,
};

/** Resultado de autocompletado — al guardar solo persiste `etiqueta`. */
export interface SugerenciaDireccion {
  etiqueta: string;
  latitud?: number | null;
  longitud?: number | null;
}

/** Ubicación/sugerencia → texto para `bodega.direccion`. */
export function textoDesdeUbicacion(
  origen: Pick<Ubicacion | SugerenciaDireccion, "etiqueta">,
): string {
  return origen.etiqueta.trim();
}

/** Sugerencia con coordenadas → objeto de mapa en el frontend. */
export function ubicacionDesdeSugerencia(
  sugerencia: SugerenciaDireccion,
): Ubicacion | null {
  const lat = sugerencia.latitud;
  const lon = sugerencia.longitud;
  if (lat == null || lon == null || Number.isNaN(lat) || Number.isNaN(lon)) {
    return null;
  }
  return {
    etiqueta: sugerencia.etiqueta.trim(),
    latitud: lat,
    longitud: lon,
  };
}

/** URL embebida de OpenStreetMap para vista previa. */
export function urlMapaEmbebido(ubicacion: Ubicacion): string {
  const { latitud, longitud } = ubicacion;
  const delta = 0.008;
  const bbox = [
    longitud - delta,
    latitud - delta,
    longitud + delta,
    latitud + delta,
  ]
    .map((n) => encodeURIComponent(String(n)))
    .join("%2C");
  return `https://www.openstreetmap.org/export/embed.html?bbox=${bbox}&layer=mapnik&marker=${encodeURIComponent(String(latitud))}%2C${encodeURIComponent(String(longitud))}`;
}
