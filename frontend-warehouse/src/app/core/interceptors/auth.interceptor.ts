import { HttpErrorResponse, HttpInterceptorFn } from "@angular/common/http";
import { Injector, inject } from "@angular/core";
import { Router } from "@angular/router";
import { catchError, switchMap, throwError } from "rxjs";
import { environment } from "../../../environments/environment";
import { AuthSessionService } from "../services/auth-session.service";
import { captureEquipoReturnUrlFromRouterUrl } from "../utils/auth-return-url.utils";

function isApiRequest(url: string): boolean {
  return url.startsWith(environment.apiUrl) || url.includes("/api/v1/");
}

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  // Se pide al usarlo y no aqui: el servicio llama a /me desde su constructor, y
  // resolverlo en ese momento seria una dependencia circular. La peticion no
  // llegaba a salir y cada recarga de pagina expulsaba al login.
  const injector = inject(Injector);
  const auth = () => injector.get(AuthSessionService);
  const router = inject(Router);

  if (!isApiRequest(req.url)) {
    return next(req);
  }

  const apiReq = req.clone({ withCredentials: true });

  if (
    apiReq.url.includes("/auth/login") ||
    apiReq.url.includes("/auth/refresh") ||
    apiReq.url.includes("/auth/logout")
  ) {
    return next(apiReq);
  }

  const forceLogout = () => {
    // Conserva deep-link del QR antes de mandar al login.
    const equipoUrl = captureEquipoReturnUrlFromRouterUrl(router.url);
    auth().logout().subscribe({
      next: () => {
        if (equipoUrl) {
          void router.navigate(["/"], {
            queryParams: { returnUrl: equipoUrl },
          });
          return;
        }
        void router.navigateByUrl("/");
      },
      error: () => {
        if (equipoUrl) {
          void router.navigate(["/"], {
            queryParams: { returnUrl: equipoUrl },
          });
          return;
        }
        void router.navigateByUrl("/");
      },
    });
  };

  return next(apiReq).pipe(
    catchError((error: unknown) => {
      if (!(error instanceof HttpErrorResponse) || error.status !== 401) {
        return throwError(() => error);
      }

      if (
        apiReq.url.includes("/auth/refresh") ||
        apiReq.headers.has("X-Auth-Retry")
      ) {
        // Probe anónimo (/me sin cookies): no redirigir; rompe returnUrl del QR.
        if (!auth().isLoggedIn()) {
          return throwError(() => error);
        }
        forceLogout();
        return throwError(() => error);
      }

      return auth().refreshAccessToken().pipe(
        switchMap((ok) => {
          if (!ok) {
            if (!auth().isLoggedIn()) {
              return throwError(() => error);
            }
            forceLogout();
            return throwError(() => error);
          }

          const retryReq = apiReq.clone({
            setHeaders: { "X-Auth-Retry": "1" },
          });
          return next(retryReq);
        }),
        catchError((refreshError) => {
          if (!auth().isLoggedIn()) {
            return throwError(() => refreshError);
          }
          forceLogout();
          return throwError(() => refreshError);
        }),
      );
    }),
  );
};
