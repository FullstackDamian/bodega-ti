import { Injectable, OnDestroy, computed, effect, inject, signal } from '@angular/core';
import { Subscription, firstValueFrom } from 'rxjs';
import { AuthSessionService } from './auth-session.service';
import { AvisosVivosService } from './avisos-vivos.service';
import { NotificacionApi, NotificacionApiService } from './notificacion-api.service';
import { PortalNotificacion } from '../models/portal-notificacion.model';

/**
 * La campana del portal, contra el servidor.
 *
 * ANTES esto se alimentaba de `InventarioService` —una maqueta en
 * `localStorage` vacía a propósito—, así que un líder **nunca se enteraba de
 * que le habían aprobado un equipo**.
 *
 * El «leída» viaja al servidor, así que sobrevive a cambiar de navegador —cosa
 * que la campana de bodega todavía no hace—.
 *
 * SOBRE LA LATENCIA. El sondeo de 45 s es el techo de diseño mientras no haya
 * WebSocket, pero por sí solo NO explica lo que se ve al probar: el navegador
 * estrangula `setInterval` en pestañas ocultas —hasta un tic por minuto, peor
 * tras unos minutos escondida—, y probar esto es justamente tener dos pestañas
 * y saltar de una a otra. Por eso se despierta al recuperar el foco y al
 * volver la conexión, y en ese momento se reinicia el intervalo para que el
 * siguiente tic cuente desde ahora y no desde un reloj estrangulado.
 *
 * Cuando entre el WebSocket, el sondeo no se quita: baja de frecuencia y se
 * queda debajo como red.
 */

/** Sin socket: el sondeo es lo único que hay. */
const POLL_MS = 45_000;
/** Con el socket vivo el sondeo pasa a ser red de seguridad, no el mecanismo.
 *  No se quita: cubre el empujón que se pierde mientras el socket reconecta, y
 *  el caso en que el servidor empuja a una conexión que ya murió sin avisar. */
const POLL_EN_VIVO_MS = 180_000;

/** El texto se compone AQUÍ, no viene de la base.
 *
 *  Guardar la redacción en la tabla congelaría el vocabulario del día en que
 *  se escribió cada fila. Este proyecto ya renombró «cuadrilla» a «equipo» una
 *  vez: las filas viejas seguirían diciéndolo para siempre.
 *
 *  La rama por defecto NO es decorativa. El backend puede empezar a escribir
 *  un tipo nuevo antes de que esta pantalla lo conozca; sin ella, un `switch`
 *  sin coincidencia devolvía `undefined` y al desestructurar `{titulo, mensaje}`
 *  reventaba la campana **entera**, no solo ese aviso. */
function redactar(n: NotificacionApi): { titulo: string; mensaje: string } {
  const equipo = n.articulo_codigo
    ? `${n.articulo_codigo}${n.articulo_nombre ? ` — ${n.articulo_nombre}` : ''}`
    : 'Tu artículo';
  const ref = n.referencia ? ` (${n.referencia})` : '';

  switch (n.tipo) {
    case 'aprobacion':
      return {
        titulo: 'Solicitud aprobada',
        // No promete un segundo aviso: la entrega la registra bodega con el
        // líder delante, en el mostrador, así que no hay nada que avisar.
        mensaje: `Bodega aprobó ${equipo}${ref}. Ya puedes pasar a retirarlo.`,
      };
    case 'rechazo':
      return {
        titulo: 'Solicitud rechazada',
        mensaje: `Bodega rechazó ${equipo}${ref}.`,
      };
    case 'prorroga_aprobada':
      return {
        titulo: 'Prórroga concedida',
        mensaje: `Bodega amplió el plazo de ${equipo}${ref}. Revisa la nueva fecha en Movimientos.`,
      };
    case 'prorroga_rechazada':
      return {
        titulo: 'Prórroga rechazada',
        // Lo importante es la segunda frase: al rechazar, el sistema borra el
        // rastro de la petición, así que sin esto el líder no tendría forma de
        // saber que sigue con la fecha original.
        mensaje: `Bodega no amplió el plazo de ${equipo}${ref}. Sigue vigente la fecha de devolución original.`,
      };
    case 'devolucion_rechazada':
      return {
        titulo: 'La devolución no se pudo confirmar',
        mensaje: `Bodega no recibió ${equipo}${ref}. Sigue a tu nombre y el plazo continúa corriendo.`,
      };
    case 'devolucion_confirmada':
      return {
        titulo: 'Devolución cerrada',
        // El acuse de recibo. Sin él, el líder que pidió la devolución hace
        // días no sabe si el silencio es «todo bien» o «no lo han mirado».
        mensaje: `Bodega recibió ${equipo}${ref}. Ya no está a tu nombre.`,
      };
    case 'traspaso_aprobado':
      return {
        titulo: 'Traspaso autorizado',
        mensaje: `Bodega autorizó el cambio de manos de ${equipo}${ref}.`,
      };
    case 'traspaso_rechazado':
      return {
        titulo: 'Traspaso rechazado',
        // Lo que importa es dónde quedó el equipo: si no se lo dicen, el líder
        // sigue creyendo que ya cambió de manos.
        mensaje: `Bodega no autorizó el traspaso de ${equipo}${ref}. Se queda contigo.`,
      };
    case 'recordatorio_devolucion':
      return {
        titulo: 'Devolución próxima',
        mensaje: `Se acerca la fecha de devolución de ${equipo}${ref}.`,
      };
    case 'vencimiento':
      return {
        titulo: 'Devolución vencida',
        mensaje: `${equipo}${ref} pasó su fecha de devolución.`,
      };
    default:
      return {
        titulo: 'Novedad en tu solicitud',
        mensaje: `Hay un cambio en ${equipo}${ref}. Ábrela en Movimientos para verlo.`,
      };
  }
}

function aVistaDePantalla(n: NotificacionApi): PortalNotificacion {
  const { titulo, mensaje } = redactar(n);
  const tipo =
    n.tipo === 'vencimiento' ||
    n.tipo === 'devolucion_rechazada' ||
    n.tipo === 'traspaso_rechazado'
      ? 'atraso'
      : n.tipo === 'recordatorio_devolucion'
        ? 'devolucion'
        : 'info';
  return {
    id: n.uuid,
    tipo,
    titulo,
    mensaje,
    solicitudId: n.solicitud_uuid,
    lineaId: n.solicitud_detalle_uuid,
    leida: n.fecha_leida !== null,
    // El correo todavía no existe. La columna `canal` está preparada para él,
    // pero la campana solo muestra el canal `plataforma`.
    correoEnviado: false,
    creadoEn: n.fecha_envio,
  };
}

@Injectable({ providedIn: 'root' })
export class PortalNotificacionesService implements OnDestroy {
  private readonly auth = inject(AuthSessionService);
  private readonly api = inject(NotificacionApiService);
  private readonly vivos = inject(AvisosVivosService);

  private readonly items = signal<PortalNotificacion[]>([]);
  private readonly cargando = signal(false);
  private readonly degradada = signal(false);

  private pollTimer: ReturnType<typeof setTimeout> | null = null;
  private cargaSub: Subscription | null = null;

  /** Sello de generación. Cada mutación local lo incrementa; una respuesta con
   *  sello viejo se descarta.
   *
   *  Sin esto, marcar un aviso como leído y que llegara justo después una
   *  respuesta de sondeo lanzada ANTES del clic lo resucitaba sin leer: el
   *  usuario veía la burbuja volver a subir sola. */
  private generacion = 0;

  /** Cómo dejar de escuchar el socket. El servicio es compartido con la otra
   *  campana, así que NO se cierra la conexión: solo se sale de la lista. */
  private dejarDeEscuchar: (() => void) | null = null;

  readonly notificaciones = this.items.asReadonly();
  readonly cargandoNotifs = this.cargando.asReadonly();
  /** True cuando la última consulta falló. La campana puede avisar de que lo
   *  que muestra puede estar viejo, en vez de mentir en silencio. */
  readonly desactualizada = this.degradada.asReadonly();
  readonly noLeidas = computed(() => this.items().filter((n) => !n.leida));
  readonly contadorNoLeidas = computed(() => this.noLeidas().length);
  readonly tieneNoLeidas = computed(() => this.contadorNoLeidas() > 0);

  private readonly alVolverAlFrente = () => {
    if (document.visibilityState !== 'visible') return;
    if (!this.auth.email().trim()) return;
    // Se reinicia el intervalo además de consultar: el tic pendiente puede
    // venir de un reloj estrangulado y estar a un minuto de distancia.
    this.detenerSondeo();
    this.cargar();
    this.iniciarSondeo();
  };

  constructor() {
    effect(() => {
      const correo = this.auth.email().trim().toLowerCase();
      if (!correo) {
        // Cerrar sesión limpia la campana: los avisos son de quien entró, y
        // dejarlos en pantalla se los enseñaría al siguiente.
        this.detener();
        this.items.set([]);
        this.degradada.set(false);
        return;
      }
      this.cargar();
      this.iniciarSondeo();
      this.escucharElFoco();

      // El socket solo para quien recibe algo por él. Bodega y administración
      // tienen su propia campana, que deriva de la cola: sin esta condición
      // cada sesión suya abriría una conexión para no oír nunca una palabra.
      if (this.auth.esLider()) {
        this.dejarDeEscucharElSocket();
        this.dejarDeEscuchar = this.vivos.suscribir(
          () => this.cargar(),
          () => firstValueFrom(this.auth.refreshSession()),
        );
      }
    });
  }

  ngOnDestroy(): void {
    this.detener();
  }

  /** Fuerza una consulta ahora. La usan el panel al abrirse y el arranque del
   *  portal, y será también lo que dispare el empujón del WebSocket. */
  sincronizarAhora(): void {
    if (!this.auth.email().trim()) return;
    this.cargar();
  }

  /** Optimista: se pinta leída al momento y se avisa al servidor.
   *
   *  Marcar como leído no es una decisión reversible que haya que confirmar,
   *  así que esperar la respuesta haría la campana perezosa a cambio de nada.
   *  Si el POST falla, se recarga y manda la verdad del servidor. */
  marcarLeida(id: string): void {
    if (!this.items().some((n) => n.id === id && !n.leida)) return;
    this.generacion++;
    this.cargaSub?.unsubscribe();
    this.cargaSub = null;
    this.items.update((lista) =>
      lista.map((n) => (n.id === id ? { ...n, leida: true } : n)),
    );
    this.api.marcarLeida(id).subscribe({ error: () => this.cargar() });
  }

  marcarTodasLeidas(): void {
    if (!this.tieneNoLeidas()) return;
    this.generacion++;
    this.cargaSub?.unsubscribe();
    this.cargaSub = null;
    this.items.update((lista) => lista.map((n) => ({ ...n, leida: true })));
    this.api.marcarTodasLeidas().subscribe({ error: () => this.cargar() });
  }

  private cargar(): void {
    const gen = this.generacion;
    this.cargaSub?.unsubscribe();
    this.cargando.set(true);
    this.cargaSub = this.api.listar({ limite: 50 }).subscribe({
      next: (r) => {
        this.cargando.set(false);
        this.degradada.set(false);
        // Llegó tarde: entre que salió y volvió, el usuario marcó algo. Su
        // versión es más nueva que esta.
        if (gen !== this.generacion) return;
        this.items.set(r.items.map(aVistaDePantalla));
      },
      error: (err) => {
        this.cargando.set(false);
        this.degradada.set(true);
        // Deja rastro. Antes era `() => undefined`: la campana se quedaba
        // congelada y el fallo no existía para nadie, ni en consola.
        console.warn(
          '[campana] no se pudieron cargar las notificaciones',
          err?.status ?? err,
        );
      },
    });
  }

  private escucharElFoco(): void {
    document.removeEventListener('visibilitychange', this.alVolverAlFrente);
    window.removeEventListener('focus', this.alVolverAlFrente);
    window.removeEventListener('online', this.alVolverAlFrente);
    document.addEventListener('visibilitychange', this.alVolverAlFrente);
    window.addEventListener('focus', this.alVolverAlFrente);
    window.addEventListener('online', this.alVolverAlFrente);
  }

  private iniciarSondeo(): void {
    if (this.pollTimer) return;
    // El intervalo se decide en cada tic, no al arrancar: el socket puede
    // caerse en cualquier momento y entonces el sondeo vuelve a ser el
    // mecanismo principal, no la red.
    const tic = () => {
      this.cargar();
      this.pollTimer = setTimeout(tic, this.vivos.enVivo() ? POLL_EN_VIVO_MS : POLL_MS);
    };
    this.pollTimer = setTimeout(tic, this.vivos.enVivo() ? POLL_EN_VIVO_MS : POLL_MS);
  }

  private detenerSondeo(): void {
    if (this.pollTimer) {
      clearTimeout(this.pollTimer);
      this.pollTimer = null;
    }
  }

  private detener(): void {
    this.dejarDeEscucharElSocket();
    this.detenerSondeo();
    this.cargaSub?.unsubscribe();
    this.cargaSub = null;
    this.cargando.set(false);
    document.removeEventListener('visibilitychange', this.alVolverAlFrente);
    window.removeEventListener('focus', this.alVolverAlFrente);
    window.removeEventListener('online', this.alVolverAlFrente);
  }

  private dejarDeEscucharElSocket(): void {
    this.dejarDeEscuchar?.();
    this.dejarDeEscuchar = null;
  }
}
