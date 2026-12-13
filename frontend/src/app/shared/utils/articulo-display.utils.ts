/** Etiqueta visible al usuario (nunca el código interno de inventario). */
export function etiquetaSerie(numeroSerie?: string | null): string {
  const serie = numeroSerie?.trim();
  return serie || 'Sin serie';
}

export function tituloArticuloSolicitud(
  nombre: string,
  numeroSerie?: string | null,
): string {
  return `${etiquetaSerie(numeroSerie)} — ${nombre}`;
}
