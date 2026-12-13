import { Injectable, NgZone, OnDestroy, inject, signal } from '@angular/core';

/**
 * El socket que dice «ve a mirar». No trae datos.
 *
 * Recibe `{"tipo": "..."}` y lo único que hace es llamar al callback que le
 * pasen — que en la práctica es «vuelve a consultar por REST». El contenido
 * viaja siempre por la API, que es donde se aplican los permisos.
 *
 * Esto hace que **perder un empujón no cueste nada**: el aviso ya está escrito
 * en la base, así que el sondeo lo recoge. El peor caso del tiempo real nunca
 * es «no te enteras», es «te enteras un poco más tarde».
 *
 * SOBRE LA RENOVACIÓN. Un socket no se puede renovar por dentro: nació con una
 * llave y el navegador no puede mandarle otra. Cuando la sesión caduca, el
 * servidor cierra con 4001 y aquí se renueva y se reabre. Cuatro veces por
 * hora, sin que el usuario vea nada. Y no es trabajo extra: la reconexión hay
 * que escribirla igual para el wifi y para el portátil que se duerme.
 */

/** El servidor cierra así cuando la sesión ya no vale. Se renueva y se reabre. */
const CIERRE_SIN_SESION = 4001;
/** «No hay cola a la que suscribirte» — hoy solo un admin sin agencia. No se
 *  reintenta: insistir no va a darle una agencia. */
const CIERRE_SIN_PERMISO = 4003;

/** Retroceso al reconectar. Sin esto, un backend caído recibe una reconexión
 *  por segundo de cada pestaña abierta: la caída se convierte en una tormenta
 *  que impide que se levante. */
const ESPERAS_MS = [1_000, 2_000, 5_000, 10_000, 30_000];

@Injectable({ providedIn: 'root' })
export class AvisosVivosService implements OnDestroy {
  private readonly zone = inject(NgZone);

  private socket: WebSocket | null = null;
  private intento = 0;
  private reintento: ReturnType<typeof setTimeout> | null = null;
  private renovarSesion: (() => Promise<unknown>) | null = null;
  private queremosEstarConectados = false;

  /** VARIOS suscriptores, no uno.
   *
   *  El servicio es único para toda la app y hay DOS campanas que lo usan: la
   *  del portal y la de bodega. Con un solo callback se pisaban —la segunda en
   *  registrarse borraba a la primera— y, peor, cuando una decidía que no le
   *  tocaba escuchar llamaba a `desconectar()` y **le cerraba el socket a la
   *  otra**. Para un líder eso significaba quedarse sin tiempo real en
   *  silencio, porque la campana de bodega se apagaba justo después.
   *
   *  Ahora el socket se abre con el primero que se suscribe y se cierra con el
   *  último que se va. Ninguna campana puede apagar la de otra. */
  private readonly suscriptores = new Set<() => void>();

  private readonly conectado = signal(false);
  /** La campana lo usa para bajar el sondeo cuando el socket está vivo. */
  readonly enVivo = this.conectado.asReadonly();

  ngOnDestroy(): void {
    this.suscriptores.clear();
    this.cerrarDelTodo();
  }

  /**
   * Escucha los empujones. Devuelve cómo dejar de escuchar.
   *
   * @param alRecibir     qué hacer cuando llega uno — consultar por REST.
   * @param renovarSesion cómo renovar la llave cuando el servidor cierre con 4001.
   */
  suscribir(alRecibir: () => void, renovarSesion: () => Promise<unknown>): () => void {
    this.renovarSesion = renovarSesion;
    this.suscriptores.add(alRecibir);
    this.queremosEstarConectados = true;
    this.abrir();
    return () => this.desuscribir(alRecibir);
  }

  /** Se va un suscriptor. El socket solo se cierra si era el último. */
  desuscribir(alRecibir: () => void): void {
    this.suscriptores.delete(alRecibir);
    if (this.suscriptores.size === 0) this.cerrarDelTodo();
  }

  private cerrarDelTodo(): void {
    this.queremosEstarConectados = false;
    this.cancelarReintento();
    const s = this.socket;
    this.socket = null;
    this.conectado.set(false);
    // 1000 = cierre limpio: le dice al servidor que nos vamos a propósito.
    if (s && (s.readyState === WebSocket.OPEN || s.readyState === WebSocket.CONNECTING)) {
      try {
        s.close(1000, 'salida');
      } catch {
        /* ya estaba cerrándose */
      }
    }
  }

  private url(): string {
    // Mismo origen que la app, cambiando el esquema. Con https tiene que ser
    // wss: un ws:// desde una página https lo bloquea el navegador.
    const esquema = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${esquema}//${window.location.host}/ws/notificaciones`;
  }

  private abrir(): void {
    if (!this.queremosEstarConectados) return;
    if (this.socket && this.socket.readyState !== WebSocket.CLOSED) return;

    let s: WebSocket;
    try {
      s = new WebSocket(this.url());
    } catch {
      this.programarReintento();
      return;
    }
    this.socket = s;

    // Los eventos de un socket llegan tarde: el cierre del anterior puede
    // aparecer con el nuevo ya abierto. Si se atendiera, se daría por caído el
    // nuevo y se abriría otro más, que ya nadie cerraría al salir. Por eso cada
    // socket solo habla mientras siga siendo el vigente.
    const vigente = () => this.socket === s;

    s.onopen = () => {
      if (!vigente()) return;
      this.intento = 0;
      this.zone.run(() => this.conectado.set(true));
      // Al abrir se consulta una vez: entre que se cayó y volvió pudo pasar
      // algo, y ese empujón se perdió. Es el momento en que la red de abajo
      // deja de hacer falta y hay que ponerse al día de golpe.
      this.avisarATodos();
    };

    s.onmessage = () => {
      if (!vigente()) return;
      // Da igual qué diga: el mensaje no lleva datos, solo avisa de que hay
      // algo nuevo. Quien sabe qué pedir es cada campana.
      this.zone.run(() => this.avisarATodos());
    };

    s.onerror = () => {
      // No se hace nada aquí: `onclose` viene siempre detrás y es donde está
      // la lógica. Actuar en los dos sitios duplicaría las reconexiones.
    };

    s.onclose = (evento) => {
      if (!vigente()) return;
      this.socket = null;
      this.zone.run(() => this.conectado.set(false));
      if (!this.queremosEstarConectados) return;

      if (evento.code === CIERRE_SIN_PERMISO) {
        // No hay cola a la que suscribir a este usuario. Reintentar sería
        // martillear al servidor para que repita la misma respuesta.
        this.queremosEstarConectados = false;
        return;
      }

      if (evento.code === CIERRE_SIN_SESION) {
        // Caducó la llave. Se renueva —el mismo mecanismo que ya usa la app—
        // y se reabre. Si la renovación falla, la sesión terminó de verdad:
        // dejamos de insistir y el sondeo dará el 401 que corresponde.
        void this.renovarSesion?.()
          .then(() => this.abrir())
          .catch(() => {
            this.queremosEstarConectados = false;
          });
        return;
      }

      this.programarReintento();
    };
  }

  private avisarATodos(): void {
    // Copia de la lista: un suscriptor podría desuscribirse dentro de su
    // propio callback y dejar el recorrido a medias.
    for (const escuchar of [...this.suscriptores]) {
      try {
        escuchar();
      } catch {
        // Que una campana falle no puede dejar sin avisar a la otra.
      }
    }
  }

  private programarReintento(): void {
    if (!this.queremosEstarConectados || this.reintento) return;
    const espera = ESPERAS_MS[Math.min(this.intento, ESPERAS_MS.length - 1)];
    this.intento++;
    this.reintento = setTimeout(() => {
      this.reintento = null;
      this.abrir();
    }, espera);
  }

  private cancelarReintento(): void {
    if (this.reintento) {
      clearTimeout(this.reintento);
      this.reintento = null;
    }
    this.intento = 0;
  }
}
