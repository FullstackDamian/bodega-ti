/** Persistencia de deep-link post-login (p. ej. QR → `/equipo/:uuid`). */
export const AUTH_RETURN_URL_KEY = 'bodega_auth_return_url';

/** Solo rutas internas relativas seguras. */
export function isSafeInternalReturnUrl(url: string | null | undefined): boolean {
  const value = (url ?? '').trim();
  return value.startsWith('/') && !value.startsWith('//');
}

export function saveAuthReturnUrl(url: string): void {
  if (!isSafeInternalReturnUrl(url)) return;
  try {
    sessionStorage.setItem(AUTH_RETURN_URL_KEY, url.trim());
  } catch {
    /* ignore */
  }
}

export function peekAuthReturnUrl(): string | null {
  try {
    const value = sessionStorage.getItem(AUTH_RETURN_URL_KEY)?.trim() ?? '';
    return isSafeInternalReturnUrl(value) ? value : null;
  } catch {
    return null;
  }
}

export function consumeAuthReturnUrl(): string | null {
  const value = peekAuthReturnUrl();
  clearAuthReturnUrl();
  return value;
}

export function clearAuthReturnUrl(): void {
  try {
    sessionStorage.removeItem(AUTH_RETURN_URL_KEY);
  } catch {
    /* ignore */
  }
}

/** Si la URL actual es ficha de equipo, la guarda para volver tras el login. */
export function captureEquipoReturnUrlFromRouterUrl(routerUrl: string): string | null {
  const path = (routerUrl ?? '').split('?')[0].split('#')[0];
  const match = path.match(/^\/equipo\/[0-9a-f-]{36}$/i);
  if (!match) return null;
  saveAuthReturnUrl(match[0]);
  return match[0];
}
