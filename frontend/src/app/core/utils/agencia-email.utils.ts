import { AgenciaId } from '../models/agencia.model';

/** Dominios de correo → agencia (mock; en producción viene del backend). */
export const DOMINIO_AGENCIA: Record<string, AgenciaId> = {
  'andes.example': 'andes',
  'boreal.example': 'boreal',
  'costa.example': 'costa',
  'delta.example': 'delta',
  'estepa.example': 'estepa',
  'faro.example': 'faro',
};

export function esCorreoValido(correo: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(correo.trim());
}

export function dominioDesdeCorreo(correo: string): string | null {
  const match = correo.trim().toLowerCase().match(/@([^@]+)$/);
  return match ? match[1] : null;
}

export function agenciaDesdeCorreo(correo: string): AgenciaId | null {
  const dominio = dominioDesdeCorreo(correo);
  if (!dominio) return null;
  return DOMINIO_AGENCIA[dominio] ?? null;
}

export function inicialesDesdeCorreo(correo: string): string {
  const local = correo.split('@')[0] ?? '';
  const parts = local.split(/[._-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return local.slice(0, 2).toUpperCase() || 'US';
}
