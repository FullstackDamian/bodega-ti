export type AgenciaId = 'andes' | 'boreal' | 'costa' | 'delta' | 'estepa' | 'faro';

export interface Agencia {
  id: AgenciaId;
  label: string;
  shortLabel: string;
  logo: string;
}

export const AGENCIAS: Agencia[] = [
  { id: 'andes', label: 'ANDES', shortLabel: 'ANDES', logo: 'images/agencias/andes.svg' },
  { id: 'boreal', label: 'BOREAL', shortLabel: 'BOREAL', logo: 'images/agencias/boreal.svg' },
  { id: 'costa', label: 'COSTA', shortLabel: 'COSTA', logo: 'images/agencias/costa.svg' },
  {
    id: 'delta',
    label: 'Delta',
    shortLabel: 'DELTA',
    logo: 'images/agencias/delta.svg',
  },
  { id: 'estepa', label: 'ESTEPA', shortLabel: 'ESTEPA', logo: 'images/agencias/estepa.svg' },
  { id: 'faro', label: 'FARO', shortLabel: 'FARO', logo: 'images/agencias/faro.svg' },
];

/** Agencias visibles en el rail de Movimientos e inventario destacado */
export const MOVIMIENTOS_AGENCIAS: AgenciaId[] = ['andes', 'costa', 'boreal', 'delta', 'estepa'];

const LEGACY_AGENCIA_MAP: Record<string, AgenciaId> = {
  central: 'andes',
  norte: 'boreal',
  sur: 'costa',
  oriente: 'delta',
  poniente: 'faro',
};

function compactKey(value: string): string {
  return value
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
}

/** Resuelve id conocido desde código o nombre de BD. */
export function resolverAgenciaId(
  codigo: string | undefined,
  nombre?: string | undefined,
): AgenciaId | null {
  const candidates = [codigo, nombre]
    .map((v) => (v ?? '').trim())
    .filter(Boolean);
  for (const raw of candidates) {
    const lower = raw.toLowerCase();
    const compact = compactKey(raw);
    const byId = AGENCIAS.find((a) => a.id === lower || a.id === compact);
    if (byId) return byId.id;
    const legacy = LEGACY_AGENCIA_MAP[lower] ?? LEGACY_AGENCIA_MAP[compact];
    if (legacy) return legacy;
  }
  return null;
}

export function labelAgencia(id: AgenciaId | string): string {
  return AGENCIAS.find((a) => a.id === id)?.label ?? id;
}

export function shortLabelAgencia(id: AgenciaId | string): string {
  return AGENCIAS.find((a) => a.id === id)?.shortLabel ?? id;
}

export function logoAgencia(id: AgenciaId | string): string {
  return AGENCIAS.find((a) => a.id === id)?.logo ?? 'images/agencias/andes.svg';
}

/** Logo solo si el código mapea a una agencia conocida; si no, `null` (usar avatar). */
export function logoAgenciaSiConocida(codigo: string | undefined): string | null {
  if (!codigo) return null;
  const known = resolverAgenciaId(codigo);
  return known ? logoAgencia(known) : null;
}

/**
 * True solo si el nombre aporta info distinta al código.
 * Evita "Costa Producciones" + "Costa Producciones" en el desplegable.
 */
export function agenciaMostrarSubtitulo(
  codigo: string | undefined,
  nombre: string | undefined,
): boolean {
  const c = (codigo ?? '').trim();
  const n = (nombre ?? '').trim();
  if (!n || !c) return false;
  const ck = compactKey(c);
  const nk = compactKey(n);
  if (ck === nk) return false;
  // Redundante si el nombre solo extiende el código (ej. "COSTA" → "Costa Producciones").
  if (nk.startsWith(ck)) return false;
  return true;
}

/** Iniciales cortas para avatar cuando no hay logo (máx. 4 chars). */
export function inicialesAgencia(codigo: string | undefined, nombre?: string): string {
  const known = resolverAgenciaId(codigo, nombre);
  if (known) return shortLabelAgencia(known);

  const code = (codigo ?? '').trim();
  if (code) {
    const parts = code.split(/[\s_-]+/).filter(Boolean);
    if (parts.length >= 2) {
      const last = parts[parts.length - 1];
      if (/^\d+$/.test(last)) {
        return (parts[0][0] + last).toUpperCase().slice(0, 4);
      }
      return (parts[0][0] + parts[1][0]).toUpperCase();
    }
    return code.slice(0, 4).toUpperCase();
  }

  const name = (nombre ?? '').trim();
  if (!name) return '?';
  const parts = name.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    const last = parts[parts.length - 1];
    if (/^\d+$/.test(last)) {
      return (parts[0][0] + last).toUpperCase().slice(0, 4);
    }
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return name.slice(0, 3).toUpperCase();
}

export function agenciaById(id: AgenciaId): Agencia | undefined {
  return AGENCIAS.find((a) => a.id === id);
}

export function normalizarAgenciaId(id: string | undefined): AgenciaId {
  if (!id) return 'andes';
  if (AGENCIAS.some((a) => a.id === id)) return id as AgenciaId;
  return LEGACY_AGENCIA_MAP[id] ?? LEGACY_AGENCIA_MAP[compactKey(id)] ?? 'andes';
}
