import { Injectable, OnDestroy, computed, effect, inject, signal, untracked } from '@angular/core';
import { catchError, firstValueFrom, forkJoin, map, of, Subscription } from 'rxjs';
import { AdminNotificacion } from '../models/admin-notificacion.model';
import { LineaColaApi } from '../models/solicitud-api.model';
import { AgenciaScopeService } from './agencia-scope.service';
import { AuthSessionService } from './auth-session.service';
import { AvisosVivosService } from './avisos-vivos.service';
import { SolicitudApiService } from './solicitud-api.service';
import { esperaDecisionDeBodega } from '../utils/cola-bodega.utils';

const STORAGE_PREFIX = 'bodega_admin_notifs_';
const POLL_MS = 45_000;

/**
 * Campanita del panel admin/bodeguero: solicitudes pendientes (y devoluciones
 * solicitadas) desde la cola real.
 * - Admin: todas las agencias activas.
 * - Bodeguero: solo su agencia (tenant /me o selector).
 */
@Injectable({ providedIn: 'root' })
export class AdminNotificacionesService implements OnDestroy {
  private readonly auth = inject(AuthSessionService);
  private readonly vivos = inject(AvisosVivosService);
  private readonly agenciaScope = inject(AgenciaScopeService);
  private readonly solicitudApi = inject(SolicitudApiService);

  private readonly items = signal<AdminNotificacion[]>([]);
  private readonly cargando = signal(false);
  private leidasIds = new Set<string>();
  private storageKey: string | null = null;
  private pollTimer: ReturnType<typeof setInterval> | null = null;

  /** Cómo dejar de escuchar el socket. El servicio es compartido con la otra
   *  campana, así que NO se cierra la conexión: solo se sale de la lista. */
  private dejarDeEscuchar: (() => void) | null = null;
  private loadSub: Subscription | null = null;
  private loadGen = 0;
  private ultimoScopeKey = '';

  readonly notificaciones = this.items.asReadonly();
  readonly cargandoNotifs = this.cargando.asReadonly();
  readonly noLeidas = computed(() => this.items().filter((n) => !n.leida));
  readonly contadorNoLeidas = computed(() => this.noLeidas().length);
  readonly tieneNoLeidas = computed(() => this.contadorNoLeidas() > 0);

  readonly puedeRecibir = computed(() => {
    const rol = this.auth.backendRole();
    return rol === 'admin' || rol === 'bodeguero';
  });

  constructor() {
    effect(() => {
      const puede = this.puedeRecibir();
      const userUuid = this.auth.userUuid();
      const isAdmin = this.auth.isAdmin();
      const agencias = this.agenciaScope.agencias();
      const selected =
        this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();

      const scopeKey = puede
        ? `${userUuid}|${isAdmin ? 'admin' : 'bod'}|${isAdmin ? agencias.map((a) => a.uuid).join(',') : selected ?? ''}`
        : '';

      untracked(() => {
        if (!puede || !userUuid) {
          this.detener();
          this.items.set([]);
          this.storageKey = null;
          this.ultimoScopeKey = '';
          return;
        }

        const key = STORAGE_PREFIX + userUuid;
        if (this.storageKey !== key) {
          this.storageKey = key;
          this.hidratarLeidas(key);
        }

        this.iniciarPolling();

        // El empujón en tiempo real. Su campana no lee la tabla de avisos —sale
        // de la cola de solicitudes en vivo— pero el socket va vacío: solo dice
        // «vuelve a preguntar», y eso sirve igual.
        //
        // Sin esto, bodega se enteraba de una solicitud nueva hasta 45 s
        // después, mientras que abrir la pantalla de Solicitudes se la enseñaba
        // al instante. El camino que avisa era el lento.
        this.dejarDeEscucharElSocket();
        this.dejarDeEscuchar = this.vivos.suscribir(
          () => this.cargarCola(),
          () => firstValueFrom(this.auth.refreshSession()),
        );

        if (this.ultimoScopeKey !== scopeKey) {
          this.ultimoScopeKey = scopeKey;
          this.cargarCola();
        }
      });
    });
  }

  ngOnDestroy(): void {
    this.detener();
  }

  sincronizarAhora(): void {
    if (!this.puedeRecibir()) return;
    this.cargarCola();
  }

  marcarLeida(id: string): void {
    this.leidasIds.add(id);
    this.items.update((lista) =>
      lista.map((n) => (n.id === id ? { ...n, leida: true } : n)),
    );
    this.persistirLeidas();
  }

  marcarTodasLeidas(): void {
    for (const n of this.items()) this.leidasIds.add(n.id);
    this.items.update((lista) => lista.map((n) => ({ ...n, leida: true })));
    this.persistirLeidas();
  }

  private iniciarPolling(): void {
    if (this.pollTimer) return;
    this.pollTimer = setInterval(() => this.cargarCola(), POLL_MS);
  }

  private detener(): void {
    this.dejarDeEscucharElSocket();
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
    this.loadSub?.unsubscribe();
    this.loadSub = null;
  }

  private cargarCola(): void {
    if (!this.puedeRecibir()) return;

    const gen = ++this.loadGen;
    this.cargando.set(true);
    this.loadSub?.unsubscribe();

    const requests$ = this.auth.isAdmin()
      ? this.colaAdmin$()
      : this.colaBodeguero$();

    this.loadSub = requests$.subscribe({
      next: (lineas) => {
        if (gen !== this.loadGen) return;
        this.aplicarLineas(lineas);
        this.cargando.set(false);
      },
      error: () => {
        if (gen !== this.loadGen) return;
        this.cargando.set(false);
      },
    });
  }

  private colaAdmin$() {
    const uuids = this.agenciaScope.agencias().map((a) => a.uuid);
    if (uuids.length === 0) {
      const fallback =
        this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
      if (!fallback) return of([] as LineaColaApi[]);
      return this.solicitudApi
        .listarCola({ agenciaUuid: fallback })
        .pipe(catchError(() => of([] as LineaColaApi[])));
    }

    return forkJoin(
      uuids.map((uuid) =>
        this.solicitudApi
          .listarCola({ agenciaUuid: uuid })
          .pipe(catchError(() => of([] as LineaColaApi[]))),
      ),
    ).pipe(
      map((listas) =>
        listas
          .flat()
          .sort(
            (a, b) =>
              new Date(b.fecha_solicitud).getTime() -
              new Date(a.fecha_solicitud).getTime(),
          ),
      ),
      catchError(() => of([] as LineaColaApi[])),
    );
  }

  private colaBodeguero$() {
    const uuid =
      this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
    if (!uuid) return of([] as LineaColaApi[]);
    return this.solicitudApi
      .listarCola({ agenciaUuid: uuid })
      .pipe(catchError(() => of([] as LineaColaApi[])));
  }

  private aplicarLineas(lineas: LineaColaApi[]): void {
    const notifs = lineas
      .filter((l) =>
        esperaDecisionDeBodega(l.estado_nombre),
      )
      .map((l) => this.lineaANotif(l));

    const idsActivos = new Set(notifs.map((n) => n.id));
    for (const id of [...this.leidasIds]) {
      if (!idsActivos.has(id)) this.leidasIds.delete(id);
    }
    this.persistirLeidas();
    this.items.set(notifs);
  }

  private lineaANotif(l: LineaColaApi): AdminNotificacion {
    const estado = (l.estado_nombre ?? '').toLowerCase();
    // EL ESTADO VA EN EL ID, y no es un detalle. Marcar leído se guarda por id,
    // así que si el id solo llevara la línea, una solicitud marcada leída
    // estando «pendiente» seguiría leída al pasar a «aprobada» — y el aviso de
    // «hay que entregarla», que es otra acción distinta, nacería invisible.
    // Con el estado dentro, cada cosa que hay que hacer es un aviso propio, y
    // el id viejo se poda solo en `aplicarLineas` al dejar de estar activo.
    const id = `sol-${l.linea_uuid}-${estado}`;
    const esDev = estado === 'devolucion_solicitada';
    const esProrroga = estado === 'extension_solicitada';
    const esEntrega = estado === 'aprobada';
    const equipo = `${l.articulo_codigo} — ${l.articulo_nombre}`.trim();
    const quien = l.usuario_nombre || l.usuario_correo || 'Usuario';

    // Cuatro cosas esperan decisión de bodega, no dos. La prórroga llevaba
    // tiempo en la pantalla de Movimientos —con su filtro «Prórrogas por
    // aprobar»— y no en la campana: el líder la pedía y bodega solo se
    // enteraba si entraba a mirar. Y `aprobada` faltaba también: ya está
    // decidida, pero el equipo sigue en la estantería esperando salir. Sin su
    // propio texto caía en «Nueva solicitud», que es justo lo que ya no es.
    return {
      id,
      tipo: esDev ? 'devolucion' : 'solicitud',
      titulo: esDev
        ? 'Devolución solicitada'
        : esProrroga
          ? 'Prórroga solicitada'
          : esEntrega
            ? 'Lista para entregar'
            : 'Nueva solicitud',
      mensaje: esDev
        ? `${quien} solicita devolver ${equipo}.`
        : esProrroga
          ? `${quien} pide más plazo para ${equipo}.`
          : esEntrega
            ? `${equipo} está aprobado y ${quien} lo espera.`
            : `${quien} solicitó ${equipo}.`,
      solicitudUuid: l.solicitud_uuid,
      lineaUuid: l.linea_uuid,
      agenciaUuid: l.agencia_uuid,
      leida: this.leidasIds.has(id),
      creadoEn: l.fecha_solicitud,
    };
  }

  private hidratarLeidas(key: string): void {
    try {
      const raw = localStorage.getItem(key);
      const ids = raw ? (JSON.parse(raw) as string[]) : [];
      this.leidasIds = new Set(Array.isArray(ids) ? ids : []);
    } catch {
      this.leidasIds = new Set();
    }
  }

  private persistirLeidas(): void {
    if (!this.storageKey) return;
    try {
      localStorage.setItem(
        this.storageKey,
        JSON.stringify([...this.leidasIds]),
      );
    } catch {
      /* ignore quota */
    }
  }

  private dejarDeEscucharElSocket(): void {
    this.dejarDeEscuchar?.();
    this.dejarDeEscuchar = null;
  }
}
