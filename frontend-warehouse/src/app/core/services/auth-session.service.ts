import { Injectable, computed, inject, signal } from "@angular/core";
import { Router } from "@angular/router";
import {
  Observable,
  ReplaySubject,
  Subscription,
  catchError,
  finalize,
  map,
  of,
  switchMap,
  take,
  tap,
  throwError,
} from "rxjs";

import { BackendRole, LoginRole, UsuarioMe } from "../models/auth.model";
import { inicialesDesdeCorreo } from "../utils/agencia-email.utils";
import {
  backendRoleToLoginRole,
  canManageUsuarios as roleCanManageUsuarios,
  destinationForLoginRole,
  isAdminRole,
  normalizeBackendRole,
} from "../utils/auth-role.utils";
import { saveAuthReturnUrl } from "../utils/auth-return-url.utils";
import { AuthApiService } from "./auth-api.service";

export interface UserSession {
  role: LoginRole;
  backendRole: BackendRole;
  /** Valor crudo del rol devuelto por la API (para comprobaciones defensivas). */
  rolOriginal: string;
  email: string;
  userUuid: string;
  nombre: string;
  /** UUID de agencia asignada en BD — única fuente de verdad para inventario portal. */
  agenciaUuid: string | null;
  agenciaNombre: string | null;
  agenciaCodigo: string | null;
  bodegaUuid: string | null;
  /** true = debe personalizar contraseña antes de usar el sistema. */
  debeCambiarPassword: boolean;
  /**
   * Ficha de líder activa, si la tiene. Null = no dirige ninguna cuadrilla.
   *
   * Es lo que decide si se ve «Mi equipo» y si se pueden pedir equipos. Se
   * comprueba por ficha y no por rol, igual que el backend: alguien es líder
   * cuando tiene cuadrilla, no cuando le pusieron la etiqueta.
   */
  liderUuid: string | null;
}

/** Claves legacy que no deben persistir credenciales tras logout. */
const VOLATILE_AUTH_KEYS = [
  "bodega_auth_session",
  "bodega_auth_refresh",
  "bodega_demo_correo_usuario",
] as const;

const VOLATILE_AUTH_KEY_PREFIXES = [
  "bodega_auth_",
  "bodega_demo_correo",
] as const;

function inicialesDesdeSesion(session: UserSession): string {
  const nombre = session.nombre?.trim();
  if (nombre) {
    const partes = nombre.split(/\s+/).filter(Boolean);
    if (partes.length >= 2) {
      return (partes[0][0] + partes[partes.length - 1][0]).toUpperCase();
    }
    return nombre.slice(0, 2).toUpperCase();
  }
  return session.email ? inicialesDesdeCorreo(session.email) : "US";
}

@Injectable({ providedIn: "root" })
export class AuthSessionService {
  private readonly authApi = inject(AuthApiService);
  private readonly sessionSignal = signal<UserSession | null>(null);
  private restoreSubscription?: Subscription;
  private logoutInProgress = false;
  /** Emite una vez cuando el intento inicial de restaurar sesión ya terminó. */
  private readonly restauracionResuelta = new ReplaySubject<void>(1);

  readonly session = this.sessionSignal.asReadonly();
  readonly isLoggedIn = computed(() => this.sessionSignal() !== null);
  readonly email = computed(() => this.sessionSignal()?.email ?? "");
  readonly nombre = computed(() => this.sessionSignal()?.nombre?.trim() ?? "");
  /** @deprecated Preferir agenciaUuid / agenciaLabel; se mantiene por compatibilidad. */
  readonly agencia = computed(() => null);
  readonly agenciaLabel = computed(() => {
    const s = this.sessionSignal();
    if (!s?.agenciaUuid) return "";
    return (s.agenciaNombre || s.agenciaCodigo || "").trim();
  });
  readonly usuarioCorto = computed(() => {
    const correo = this.email();
    if (!correo) return "";
    return correo.split("@")[0] ?? correo;
  });
  readonly rolLabel = computed(() => {
    const session = this.sessionSignal();
    if (!session) return "";
    const labels: Record<string, string> = {
      admin: "Administrador",
      bodeguero: "Bodeguero",
      team_leader: "Team Leader",
      team_member: "Team Member",
    };
    return labels[session.backendRole] ?? session.rolOriginal;
  });
  readonly displayNombre = computed(
    () => this.nombre() || this.usuarioCorto() || "Usuario",
  );
  readonly userUuid = computed(() => this.sessionSignal()?.userUuid ?? "");
  readonly agenciaUuid = computed(
    () => this.sessionSignal()?.agenciaUuid ?? null,
  );
  readonly bodegaUuid = computed(
    () => this.sessionSignal()?.bodegaUuid ?? null,
  );
  readonly debeCambiarPassword = computed(
    () => this.sessionSignal()?.debeCambiarPassword ?? false,
  );
  /**
   * Dirige al menos una cuadrilla. Es lo que habilita «Mi equipo» y pedir
   * equipos; se deriva de la ficha, no del rol.
   */
  readonly esLider = computed(() => !!this.sessionSignal()?.liderUuid);

  readonly liderUuid = computed(
    () => this.sessionSignal()?.liderUuid ?? null,
  );

  readonly backendRole = computed(
    () => this.sessionSignal()?.backendRole ?? null,
  );
  readonly isAdmin = computed(() => {
    const session = this.sessionSignal();
    if (!session) return false;
    return session.backendRole === "admin" || isAdminRole(session.rolOriginal);
  });
  readonly canManageUsuarios = computed(() => {
    const session = this.sessionSignal();
    if (!session) return false;
    return (
      session.backendRole === "admin" ||
      roleCanManageUsuarios(session.rolOriginal)
    );
  });

  readonly iniciales = computed(() => {
    const session = this.sessionSignal();
    if (!session) return "US";
    return inicialesDesdeSesion(session);
  });

  constructor() {
    this.restoreSubscription = this.restoreSession();
  }

  loginWithCredentials(
    email: string,
    password: string,
    rememberSession: boolean,
  ): Observable<UserSession> {
    const correo = email.trim();

    return this.authApi.login(correo, password, rememberSession).pipe(
      switchMap(() => this.authApi.me()),
      map((me) => this.sessionFromMe(me)),
      tap((session) => this.sessionSignal.set(session)),
      catchError((error) => throwError(() => this.toLoginError(error))),
    );
  }

  refreshAccessToken(): Observable<boolean> {
    if (this.logoutInProgress) {
      return of(false);
    }

    return this.authApi.refresh().pipe(
      switchMap(() => this.authApi.me()),
      tap((me) => {
        if (!this.logoutInProgress && me) {
          this.sessionSignal.set(this.sessionFromMe(me));
        }
      }),
      map(() => true),
      catchError(() => of(false)),
    );
  }

  /** Reintenta hidratar la sesión si las cookies siguen válidas pero el signal está vacío. */
  ensureSession(): void {
    if (this.sessionSignal() || this.logoutInProgress) return;

    this.authApi
      .me()
      .pipe(catchError(() => of(null)))
      .subscribe((me) => {
        if (!this.logoutInProgress && me) {
          this.sessionSignal.set(this.sessionFromMe(me));
        }
      });
  }

  /**
   * Fuerza relectura de `/me` (p. ej. al entrar al portal tras un cambio de agencia
   * hecho por admin/bodeguero). Actualiza `agenciaUuid` desde BD, no desde el correo.
   */
  refreshSession(): Observable<UserSession | null> {
    if (this.logoutInProgress) return of(null);
    return this.syncFromMe();
  }

  /** Vuelve a leer `/me` y actualiza la sesión en memoria (p. ej. tras editar perfil). */
  syncFromMe(): Observable<UserSession | null> {
    return this.authApi.me().pipe(
      tap((me) => {
        if (!this.logoutInProgress && me) {
          this.sessionSignal.set(this.sessionFromMe(me));
        }
      }),
      map((me) => (me ? this.sessionFromMe(me) : null)),
      catchError(() => of(null)),
    );
  }

  /**
   * 1) Cancela restauración en vuelo y limpia memoria/storage de inmediato.
   * 2) Pide al backend que expire las cookies httpOnly (mismos atributos que al crearlas).
   */
  logout(): Observable<void> {
    this.logoutInProgress = true;
    this.restoreSubscription?.unsubscribe();
    this.restoreSubscription = undefined;
    this.clearLocalSession();

    return this.authApi.logout().pipe(
      tap(() => this.clearLocalSession()),
      map(() => undefined),
      catchError((err) => {
        console.warn(
          "[AuthSessionService] Logout en servidor falló; sesión local ya fue limpiada.",
          err,
        );
        return of(undefined);
      }),
      finalize(() => {
        this.logoutInProgress = false;
      }),
    );
  }

  logoutAndRedirect(router: Router): void {
    const path = (router.url ?? "").split("?")[0].split("#")[0];
    const equipoMatch = path.match(/^\/equipo\/[0-9a-f-]{36}$/i);
    const returnUrl = equipoMatch?.[0] ?? null;
    if (returnUrl) saveAuthReturnUrl(returnUrl);

    this.logout()
      .pipe(
        finalize(() => {
          if (returnUrl) {
            void router.navigate(["/"], { queryParams: { returnUrl } });
            return;
          }
          void router.navigateByUrl("/");
        }),
      )
      .subscribe();
  }

  private clearLocalSession(): void {
    this.sessionSignal.set(null);

    try {
      for (const key of VOLATILE_AUTH_KEYS) {
        localStorage.removeItem(key);
        sessionStorage.removeItem(key);
      }

      this.purgeVolatileAuthKeys(localStorage);
      this.purgeVolatileAuthKeys(sessionStorage);
    } catch {
      /* ignore */
    }
  }

  private purgeVolatileAuthKeys(storage: Storage): void {
    const keysToRemove: string[] = [];

    for (let i = 0; i < storage.length; i += 1) {
      const key = storage.key(i);
      if (!key) continue;

      if (VOLATILE_AUTH_KEY_PREFIXES.some((prefix) => key.startsWith(prefix))) {
        keysToRemove.push(key);
      }
    }

    for (const key of keysToRemove) {
      storage.removeItem(key);
    }
  }

  /**
   * Espera al intento inicial de restaurar sesión desde las cookies httpOnly.
   *
   * Los guards no pueden leer `session()` directo: al cargar la página el
   * signal aún está vacío aunque la cookie sea válida, y eso expulsaría al
   * login a alguien que sí tiene sesión. Emite una sola vez, ya resuelto.
   */
  sesionResuelta(): Observable<UserSession | null> {
    return this.restauracionResuelta.pipe(
      take(1),
      map(() => this.sessionSignal()),
    );
  }

  private restoreSession(): Subscription {
    return this.authApi
      .me()
      .pipe(
        catchError(() =>
          this.authApi.refresh().pipe(
            switchMap(() => this.authApi.me()),
            catchError(() => of(null)),
          ),
        ),
        // finalize y no next(): tiene que emitir también si falla o si logout
        // cancela la suscripción, o un guard se quedaría esperando para siempre.
        finalize(() => this.restauracionResuelta.next()),
      )
      .subscribe((me) => {
        if (this.logoutInProgress) return;

        if (me) {
          this.sessionSignal.set(this.sessionFromMe(me));
        }
      });
  }

  private sessionFromMe(me: UsuarioMe): UserSession {
    const rolOriginal = this.resolveMeRole(me);
    const backendRole = normalizeBackendRole(rolOriginal);

    return {
      role: backendRoleToLoginRole(backendRole),
      backendRole,
      rolOriginal,
      email: me.correo,
      userUuid: me.uuid,
      nombre: me.nombre,
      agenciaUuid: me.agencia_uuid ?? null,
      agenciaNombre: me.agencia_nombre?.trim() || null,
      agenciaCodigo: me.agencia_codigo?.trim() || null,
      bodegaUuid: me.bodega_uuid ?? null,
      debeCambiarPassword: Boolean(me.debe_cambiar_password),
      liderUuid: me.lider_uuid ?? null,
    };
  }

  /** Ruta home según rol tras login o cambio de contraseña. */
  homeRoute(): string {
    const session = this.sessionSignal();
    if (!session) return "/";
    return destinationForLoginRole(session.role);
  }

  /** Redirige a cambio obligatorio de contraseña si aplica. */
  redirectIfMustChangePassword(router: Router, currentUrl?: string): boolean {
    if (!this.debeCambiarPassword()) return false;
    const path = (currentUrl ?? router.url ?? "").split("?")[0];
    if (path === "/cambiar-contrasena") return false;
    void router.navigateByUrl("/cambiar-contrasena");
    return true;
  }

  private resolveMeRole(me: UsuarioMe): string {
    const candidate = me.rol_codigo ?? me.rol ?? me.rol_nombre ?? "";
    return typeof candidate === "string" ? candidate.trim() : "";
  }

  private toLoginError(error: unknown): Error {
    if (error && typeof error === "object" && "status" in error) {
      const status = (error as { status?: number }).status;
      if (status === 401) {
        return new Error("Correo o contraseña incorrectos.");
      }
      if (status === 0) {
        return new Error(
          "No se pudo conectar con el servidor. Verifica que la API esté en ejecución.",
        );
      }
    }
    return new Error("No fue posible iniciar sesión. Intenta nuevamente.");
  }
}
