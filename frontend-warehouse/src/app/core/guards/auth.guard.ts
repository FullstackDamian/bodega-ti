import { inject } from "@angular/core";
import { CanActivateFn, Router, UrlTree } from "@angular/router";
import { map } from "rxjs";

import { AuthSessionService } from "../services/auth-session.service";
import {
  isSafeInternalReturnUrl,
  saveAuthReturnUrl,
} from "../utils/auth-return-url.utils";
import { esCodigoBodega } from "../utils/catalogo.utils";

/**
 * Manda al login conservando a dónde iba, para volver ahí tras autenticarse.
 * Mismo mecanismo que usa el flujo del QR (`bodega_auth_return_url`).
 */
function alLogin(router: Router, url: string): UrlTree {
  if (!isSafeInternalReturnUrl(url)) {
    return router.parseUrl("/");
  }
  saveAuthReturnUrl(url);
  return router.createUrlTree(["/"], { queryParams: { returnUrl: url } });
}

/** Exige sesión activa. Sin ella, al login. */
export const authGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthSessionService);
  const router = inject(Router);

  return auth
    .sesionResuelta()
    .pipe(map((session) => (session ? true : alLogin(router, state.url))));
};

/**
 * Exige rol de bodega (admin o bodeguero) para el panel `/admin`.
 *
 * El criterio se toma prestado del backend (`es_bodega` en core/catalogo.py):
 * bodega es admin o bodeguero, y cualquier otro rol del catálogo —hoy
 * `team_leader`— cae del lado del portal. Así, un rol nuevo en BD no entra
 * al panel por defecto.
 *
 * A quien tiene sesión pero no el rol se le redirige al portal en vez de al
 * login: ya está autenticado, lo que le falta es permiso, y mandarlo al login
 * daría a entender que su sesión caducó.
 */
export const bodegaGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthSessionService);
  const router = inject(Router);

  return auth.sesionResuelta().pipe(
    map((session) => {
      if (!session) return alLogin(router, state.url);
      if (esCodigoBodega(session.backendRole)) return true;
      return router.parseUrl("/portal/bodega");
    }),
  );
};

/**
 * Exige ser líder de equipo para «Mi equipo».
 *
 * No basta con `authGuard`: esa pantalla gestiona integrantes y sus equipos, y
 * hasta ahora cualquiera con sesión —un bodeguero incluido— entraba y veía la
 * gente de los líderes de su agencia.
 *
 * El criterio es tener ficha de líder activa, no el rol. Es el mismo que aplica
 * el backend en `crear_solicitud` (`es_lider`): alguien es líder cuando tiene
 * cuadrilla, no cuando le pusieron una etiqueta. Un `team_leader` sin ficha no
 * tendría integrantes que gestionar y vería una pantalla vacía sin saber por qué.
 *
 * El backend ya acota por líder en cada endpoint; esto solo evita mostrar una
 * pantalla que no le corresponde a quien mira.
 */
export const liderGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthSessionService);
  const router = inject(Router);

  return auth.sesionResuelta().pipe(
    map((session) => {
      if (!session) return alLogin(router, state.url);
      if (session.liderUuid) return true;
      return router.parseUrl(
        esCodigoBodega(session.backendRole) ? '/admin/entregas' : '/portal/bodega',
      );
    }),
  );
};
