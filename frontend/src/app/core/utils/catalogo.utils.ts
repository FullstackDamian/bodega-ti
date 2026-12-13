/** Slug estable a partir de un label. El API envía `codigo`; esto es fallback. */
export function slugCodigo(texto: string | null | undefined): string {
  const raw = (texto ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim()
    .toLowerCase();
  const slug = raw.replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  return slug || 'item';
}

export function codigoDeRol(input: {
  rol_codigo?: string | null;
  codigo?: string | null;
  rol_nombre?: string | null;
  nombre?: string | null;
  rol?: string | null;
}): string {
  const directo = (input.rol_codigo || input.codigo || '').trim().toLowerCase();
  if (directo) return directo;
  return slugCodigo(input.rol_nombre || input.nombre || input.rol);
}

export function codigoDeEstado(input: {
  estado_codigo?: string | null;
  codigo?: string | null;
  estado_nombre?: string | null;
  estado?: string | null;
}): string {
  const directo = (input.estado_codigo || input.codigo || '').trim().toLowerCase();
  if (directo) return directo;
  return slugCodigo(input.estado_nombre || input.estado);
}

export function esCodigoAdmin(codigo: string | null | undefined): boolean {
  const c = (codigo || '').trim().toLowerCase();
  return c === 'admin' || c === 'administrador';
}

export function esCodigoBodega(codigo: string | null | undefined): boolean {
  const c = (codigo || '').trim().toLowerCase();
  return esCodigoAdmin(c) || c === 'bodeguero';
}

export function esCodigoDisponible(codigo: string | null | undefined): boolean {
  return (codigo || '') === 'disponibles';
}

export function esCodigoChatarra(codigo: string | null | undefined): boolean {
  return (codigo || '') === 'chatarra';
}

export function esCodigoNoDisponible(codigo: string | null | undefined): boolean {
  return (codigo || '') === 'no_disponible';
}
