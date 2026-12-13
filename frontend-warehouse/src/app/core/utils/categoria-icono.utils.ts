/**
 * Icono de cada categoría del inventario, para el rail y la barra móvil.
 *
 * Las categorías son datos: las crea cada agencia y en la base solo tienen
 * nombre. El icono se deduce de ese nombre y es SOLO decorativo: dos categorías
 * pueden compartirlo, así que nunca sirve para saber cuál está seleccionada.
 * Para eso está su uuid.
 *
 * Un administrador puede subirle uno propio. Entonces se pinta ese, pero el
 * deducido sigue decidiendo el orden del rail: cambiar el dibujo no la mueve.
 */
export type IconoCategoria =
  | 'equipos'
  | 'perifericos'
  | 'audio'
  | 'filmacion'
  | 'moviles'
  | 'stands'
  | 'otro';

/** Trazos para un `<path>` de 24x24 sin relleno. */
export const TRAZO_CATEGORIA: Readonly<Record<IconoCategoria, string>> = {
  equipos:
    'M5 4h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM2 20h20',
  perifericos: 'M12 2a5 5 0 0 1 5 5v8a5 5 0 0 1-10 0V7a5 5 0 0 1 5-5zM12 6v4',
  audio:
    'M11 5L6 9H3v6h3l5 4V5zM15.54 8.46a5 5 0 0 1 0 7.07M18.07 5.93a9 9 0 0 1 0 12.14',
  filmacion: 'M4 8h4l2-2h4l2 2h4v10H4V8zM15 13a3 3 0 1 1-6 0 3 3 0 0 1 6 0z',
  moviles:
    'M9 2h6a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM11 18h2',
  stands:
    'M6.5 3h11A1.5 1.5 0 0 1 19 4.5v8a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 12.5v-8A1.5 1.5 0 0 1 6.5 3zM8 21h8M12 14v7M9 14l-2 7M15 14l2 7',
  otro: 'M21 8l-9-5-9 5v8l9 5 9-5V8zM3 8l9 5 9-5M12 13v8',
};

/** Comienzos de nombre, sin tildes y en minúscula. El orden es el del rail. */
const PREFIJOS: readonly (readonly [IconoCategoria, readonly string[]])[] = [
  ['equipos', ['equipo', 'comput', 'notebook', 'laptop']],
  ['perifericos', ['perifer', 'accesorio']],
  ['audio', ['audio']],
  ['filmacion', ['film', 'foto', 'video', 'camara']],
  ['moviles', ['movil', 'celular', 'telefon', 'tablet']],
  ['stands', ['stand', 'bodega']],
];

export function iconoDeCategoria(nombre: string): IconoCategoria {
  const n = nombre.trim().normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  return PREFIJOS.find(([, ps]) => ps.some((p) => n.startsWith(p)))?.[0] ?? 'otro';
}

/** Orden del rail. Las categorías sin icono propio van al final. */
export function compararPorIcono(a: IconoCategoria, b: IconoCategoria): number {
  const pos = (i: IconoCategoria) => {
    const p = PREFIJOS.findIndex(([icono]) => icono === i);
    return p === -1 ? PREFIJOS.length : p;
  };
  return pos(a) - pos(b);
}

export function etiquetaCategoria(nombre: string): string {
  const n = nombre.trim();
  return ['Stands', 'Stands publicitarios'].includes(n) ? 'Bodega' : n;
}

export interface RailCategoria {
  uuid: string;
  label: string;
  icono: IconoCategoria;
  /** Valor de `mask-image` de su icono subido, o null si usa el de siempre. */
  mascara: string | null;
}

export function mascaraDeIcono(ruta: string | null | undefined): string | null {
  return ruta ? `url("/${ruta}")` : null;
}

export function construirRailCategorias(
  categorias: readonly { uuid: string; nombre: string; icono_url?: string | null }[],
): RailCategoria[] {
  return categorias
    .map((c) => ({
      uuid: c.uuid,
      label: etiquetaCategoria(c.nombre),
      icono: iconoDeCategoria(c.nombre),
      mascara: mascaraDeIcono(c.icono_url),
    }))
    .sort((a, b) => compararPorIcono(a.icono, b.icono));
}

/**
 * Categoría a la que apunta una vista. Acepta su uuid o, en enlaces guardados
 * de antes (`?vista=perifericos`), el nombre del icono.
 */
export function buscarCategoria(
  rail: readonly RailCategoria[],
  vista: string,
): RailCategoria | undefined {
  return rail.find((c) => c.uuid === vista) ?? rail.find((c) => c.icono === vista);
}
