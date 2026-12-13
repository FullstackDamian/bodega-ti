import { esCodigoAdmin, esCodigoBodega, slugCodigo } from './catalogo.utils';
import { BackendRole, LoginRole } from '../models/auth.model';

export function normalizeBackendRole(role: string | null | undefined): BackendRole {
  if (!role || typeof role !== 'string') return 'colaborador';
  const raw = slugCodigo(role);
  if (esCodigoAdmin(raw)) return 'admin';
  if (raw === 'bodeguero') return 'bodeguero';
  if (raw === 'colaborador') return 'colaborador';
  return raw;
}

export function isAdminRole(role: string | null | undefined): boolean {
  return esCodigoAdmin(slugCodigo(role));
}

export function canManageUsuarios(role: string | null | undefined): boolean {
  return isAdminRole(role);
}

export function backendRoleToLoginRole(backendRole: string): LoginRole {
  return esCodigoBodega(slugCodigo(backendRole)) ? 'bodeguero' : 'usuario';
}

export function destinationForLoginRole(role: LoginRole): string {
  return role === 'bodeguero' ? '/admin' : '/portal/bodega';
}

export function isBackendRole(value: string): value is BackendRole {
  return slugCodigo(value).length > 0;
}
