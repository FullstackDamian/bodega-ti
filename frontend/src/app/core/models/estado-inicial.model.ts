export interface EstadoInicialArticulo {
  uuid: string;
  nombre: string;
  color?: string | null;
  texto_color?: string | null;
}
export function labelEstadoInicial(nombre: string | null | undefined): string {
  const t = (nombre || "").trim();
  if (!t) return "—";
  return t.charAt(0).toUpperCase() + t.slice(1);
}
