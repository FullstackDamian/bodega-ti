import { Articulo, ArticuloJsonMap } from '../models/articulo.model';
import { codigoDeEstado, esCodigoChatarra, esCodigoNoDisponible } from './catalogo.utils';

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Estado solo visible/editable por admin/bodeguero — fuera del portal colaborador. */
export function esChatarra(estadoNombre: string | null | undefined): boolean {
  return esCodigoChatarra(codigoDeEstado({ estado_nombre: estadoNombre }));
}

export function esNoDisponible(estadoNombre: string | null | undefined): boolean {
  return esCodigoNoDisponible(codigoDeEstado({ estado_nombre: estadoNombre }));
}

/** Artículos que el portal de usuario puede ver (existencias / solicitar). */
export function articulosVisiblesEnPortal(items: Articulo[]): Articulo[] {
  return items.filter((a) => !esChatarra(a.estado_nombre) && !esNoDisponible(a.estado_nombre));
}

export function uuidsDeIncluidos(incluidos: ArticuloJsonMap | undefined | null): string[] {
  if (!incluidos) return [];
  const vistos: string[] = [];
  for (const raw of Object.values(incluidos)) {
    const text = String(raw ?? '').trim().toLowerCase();
    if (UUID_RE.test(text) && !vistos.includes(text)) vistos.push(text);
  }
  return vistos;
}

export function esPadreKit(articulo: Articulo): boolean {
  return uuidsDeIncluidos(articulo.incluidos).length > 0;
}

export function esAccesorioKit(articulo: Articulo): boolean {
  return Boolean(articulo.uuid_relacion) && !esPadreKit(articulo);
}

export function padreDelKit(articulo: Articulo, catalogo: Articulo[]): Articulo | null {
  if (!esAccesorioKit(articulo) || !articulo.uuid_relacion) return null;
  return (
    catalogo.find(
      (a) => a.uuid_relacion === articulo.uuid_relacion && esPadreKit(a),
    ) ?? null
  );
}

export function raizKit(articulo: Articulo, catalogo: Articulo[]): Articulo {
  if (esPadreKit(articulo)) return articulo;
  return padreDelKit(articulo, catalogo) ?? articulo;
}

/** Padre + accesorios que viajan juntos en la solicitud. */
export function uuidsKitSolicitud(articulo: Articulo, catalogo: Articulo[]): string[] {
  const raiz = raizKit(articulo, catalogo);
  return [raiz.uuid, ...uuidsDeIncluidos(raiz.incluidos).filter((id) => id !== raiz.uuid)];
}

export function unidadesSeleccion(ids: string[], catalogo: Articulo[]): number {
  const byId = new Map(catalogo.map((a) => [a.uuid, a]));
  const raices = new Set<string>();
  for (const id of ids) {
    const art = byId.get(id);
    raices.add(art ? raizKit(art, catalogo).uuid : id);
  }
  return raices.size;
}

export function textoFichaVista(value: string | null | undefined): string {
  const text = (value ?? '').trim();
  if (!text || text.toLowerCase() === 'no aplica') return '—';
  return text.charAt(0).toUpperCase() + text.slice(1);
}
