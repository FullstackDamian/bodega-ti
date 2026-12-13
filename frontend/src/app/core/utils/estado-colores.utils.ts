import { codigoDeEstado, slugCodigo } from "./catalogo.utils";

export interface BadgeEstadoView {
  tipo: string;
  label: string;
  fondoColor?: string | null;
  textoColor?: string | null;
}

/** Fallback si la BD aún no tiene color para ese código. */
export const COLOR_ESTADO_INVENTARIO: Record<
  string,
  { fondo: string; texto: string }
> = {
  disponibles: { fondo: "#ecfdf5", texto: "#10b981" },
  reservado: { fondo: "#f5f3ff", texto: "#8b5cf6" },
  en_uso: { fondo: "#fef2f2", texto: "#ef4444" },
  no_disponible: { fondo: "#fef2f2", texto: "#ef4444" },
  en_mantencion: { fondo: "#fff7ed", texto: "#d97706" },
  chatarra: { fondo: "#f1f5f9", texto: "#64748b" },
};

export const COLOR_ESTADO_INICIAL: Record<
  string,
  { fondo: string; texto: string }
> = {
  nuevo: { fondo: "#eff6ff", texto: "#3b82f6" },
  sellado: { fondo: "#ecfeff", texto: "#0e7490" },
  reacondicionado: { fondo: "#fdf2f8", texto: "#ec4899" },
  usado: { fondo: "#f1f5f9", texto: "#64748b" },
};

export function coloresFallbackEstado(
  codigo: string,
): { fondo: string; texto: string } | null {
  return COLOR_ESTADO_INVENTARIO[codigo] ?? null;
}

export function coloresFallbackEstadoInicial(
  slug: string,
): { fondo: string; texto: string } | null {
  return COLOR_ESTADO_INICIAL[slug] ?? null;
}

/** Clase CSS de `app-status-badge` cuando no hay colores dinámicos. */
export function badgeTipoDesdeEstado(
  estadoNombre: string,
  estadoCodigo?: string,
): string {
  const c = codigoDeEstado({
    estado_nombre: estadoNombre,
    estado_codigo: estadoCodigo,
  });
  if (c === "disponibles") return "disponible";
  if (c === "en_uso") return "en_uso";
  if (c === "en_mantencion") return "en_mantenimiento";
  if (c === "reservado") return "reservado";
  if (c === "chatarra") return "chatarra";
  if (c === "no_disponible") return "no_disponible";
  return "pendiente";
}

export function badgeTipoDesdeEstadoInicial(
  nombre: string | null | undefined,
): string {
  const slug = slugCodigo(nombre);
  if (slug in COLOR_ESTADO_INICIAL) return `inicial_${slug}`;
  return slug ? `inicial_${slug}` : "pendiente";
}
