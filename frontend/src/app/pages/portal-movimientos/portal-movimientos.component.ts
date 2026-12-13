import { DatePipe } from '@angular/common';
import { tituloArticuloSolicitud } from '../../shared/utils/articulo-display.utils';
import { Component, OnDestroy, OnInit, computed, effect, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { firstValueFrom } from 'rxjs';
import { ActivatedRoute, Router } from '@angular/router';
import { AuthSessionService } from '../../core/services/auth-session.service';
import { AvisosVivosService } from '../../core/services/avisos-vivos.service';
import { MobileShellService } from '../../core/services/mobile-shell.service';
import { PortalNotificacionesService } from '../../core/services/portal-notificaciones.service';
import { SolicitudApiService } from '../../core/services/solicitud-api.service';
import { LineaColaApi } from '../../core/models/solicitud-api.model';
import {
  esVistaMovimientos,
  vistaDeEstado,
  type VistaMovimientos,
} from '../../core/utils/vista-movimientos.utils';
import { ESTADOS_SOLICITUD, EstadoSolicitud, Solicitud } from '../../core/models/solicitud.model';
import { StatusBadgeComponent } from '../../shared/components/status-badge/status-badge.component';
import { DevolucionFormModalComponent } from '../../shared/components/devolucion-form-modal/devolucion-form-modal.component';
import { ProrrogaFormModalComponent } from '../../shared/components/prorroga-form-modal/prorroga-form-modal.component';
import { totalAmountParts } from '../../shared/utils/inv-chart.utils';
import {
  descargarBlobComoArchivo,
  mensajeErrorDescargaBlob,
  nombreArchivoDocumentoSolicitud,
} from '../../shared/utils/download-blob.utils';



interface PortalMovEstadistica {
  id: VistaMovimientos;
  label: string;
  value: number;
  pct: number;
  css: string;
}

interface PortalMovMetrica {
  label: string;
  value: string;
}

/** Estados en los que el equipo está FUERA de bodega. Solo entonces se puede
 *  afirmar que alguien lo tiene: antes de la entrega no hay nada que afirmar. */
const ESTADOS_EN_MANO = [
  'entregada',
  'devolucion_solicitada',
  'extension_solicitada',
];

@Component({
  selector: 'app-portal-movimientos',
  standalone: true,
  imports: [DatePipe, StatusBadgeComponent, DevolucionFormModalComponent, ProrrogaFormModalComponent],
  templateUrl: './portal-movimientos.component.html',
  styleUrl: './portal-movimientos.component.scss',
  providers: [DatePipe],
})
export class PortalMovimientosComponent implements OnInit, OnDestroy {
  private readonly solicitudApi = inject(SolicitudApiService);
  private readonly notificaciones = inject(PortalNotificacionesService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly datePipe = inject(DatePipe);
  private readonly mobileShell = inject(MobileShellService);
  readonly auth = inject(AuthSessionService);
  private readonly vivos = inject(AvisosVivosService);
  /** Lo devuelve `suscribir`. Se llama al salir de la pantalla. */
  private dejarDeEscuchar: (() => void) | null = null;
  readonly totalAmountParts = totalAmountParts;

  vista = signal<VistaMovimientos>('pendientes');
  readonly expandidaId = signal<string | null>(null);
  /** Línea a la que hay que llevar al usuario, puesta por `?linea=` al pulsar
   *  un aviso de la campana. Se limpia en cuanto se atiende. */
  private readonly lineaPedida = signal<string | null>(null);
  readonly modalAbierto = signal(false);
  readonly lineaDevolucion = signal<LineaColaApi | null>(null);
  readonly enviandoDevolucion = signal(false);
  readonly modalProrrogaAbierto = signal(false);
  readonly lineaProrroga = signal<LineaColaApi | null>(null);
  readonly enviandoProrroga = signal(false);
  readonly mensajeOk = signal<string | null>(null);
  readonly mensajeError = signal<string | null>(null);
  readonly descargandoDocumentoUuid = signal<string | null>(null);

  constructor() {
    // Redirección parametrizada del drawer: la vista destino viaja en la URL
    // (?vista=pendientes|aprobadas|...).
    this.route.queryParamMap.pipe(takeUntilDestroyed()).subscribe((params) => {
      this.lineaPedida.set(params.get('linea'));
      const vista = params.get('vista');
      if (!vista) return;
      if (esVistaMovimientos(vista)) this.setVista(vista);
    });

    // Pulsar un aviso de la campana tiene que dejarte DELANTE de la tarjeta,
    // no solo en la pantalla. Antes navegaba a «/portal/movimientos» a secas:
    // estando ya ahí, el router no hacía nada y el aviso parecía roto.
    //
    // Se espera a que la línea exista en los datos: el efecto vuelve a correr
    // solo cuando `todas()` cambia, así que si el aviso llega antes que la
    // carga, se atiende al llegar sin necesidad de temporizadores.
    effect(() => {
      const uuid = this.lineaPedida();
      if (!uuid) return;
      const linea = this.todas().find((s) => s.linea_uuid === uuid);
      if (!linea) return;

      // El orden importa: `setVista` limpia `expandidaId`, así que expandir
      // antes de cambiar de pestaña no dejaría nada abierto.
      const destino = vistaDeEstado(linea.estado_nombre);
      if (destino) this.setVista(destino);
      this.expandidaId.set(uuid);
      this.lineaPedida.set(null);

      requestAnimationFrame(() => {
        document
          .getElementById(`detalle-${uuid}`)
          ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    });

    effect(() => {
      const v = this.vista();

      const titles: Record<VistaMovimientos, string> = {
        pendientes: 'Pendientes',
        aprobadas: 'Aprobadas',
        rechazadas: 'Rechazadas',
        activas: 'En préstamo',
        historial: 'Historial',
      };

      this.mobileShell.setContext({
        sectionKey: 'movimientos',
        viewTitle: titles[v],
        sectionTitle: 'Mis movimientos',
        items: [
          {
            id: 'pendientes',
            label: 'Pendientes',
            icon: 'pendientes',
            active: v === 'pendientes',
            run: () => this.setVista('pendientes'),
          },
          {
            id: 'aprobadas',
            label: 'Aprobadas',
            icon: 'aprobadas',
            active: v === 'aprobadas',
            run: () => this.setVista('aprobadas'),
          },
          {
            id: 'rechazadas',
            label: 'Rechazadas',
            icon: 'rechazadas',
            active: v === 'rechazadas',
            run: () => this.setVista('rechazadas'),
          },
          {
            id: 'activas',
            label: 'En préstamo',
            icon: 'prestamo',
            active: v === 'activas',
            run: () => this.setVista('activas'),
          },
          {
            id: 'historial',
            label: 'Historial',
            icon: 'historial',
            active: v === 'historial',
            run: () => this.setVista('historial'),
          },
        ],
      });
    });
  }

  ngOnDestroy(): void {
    this.mobileShell.clearContextIfOwner('movimientos');
    // Si eramos el ultimo suscriptor, el servicio cierra el socket solo.
    this.dejarDeEscuchar?.();
    this.dejarDeEscuchar = null;
  }
  readonly cargando = signal(false);
  readonly lineas = signal<LineaColaApi[]>([]);

  /** Adaptador mínimo para el modal de devolución (aún tipado a Solicitud mock). */
  readonly solicitudModal = computed((): Solicitud | null => {
    const l = this.lineaDevolucion();
    if (!l) return null;
    const ahora = new Date().toISOString();
    return {
      id: l.linea_uuid,
      equipoId: l.articulo_uuid,
      solicitante: l.usuario_nombre,
      correo: l.usuario_correo,
      departamento: l.departamento ?? '',
      motivo: l.motivo ?? '',
      fechaSolicitud: l.fecha_solicitud,
      fechaNecesaria: l.fecha_necesaria,
      fechaEntrega: l.fecha_entrega ?? undefined,
      fechaDevolucionPrevista: l.fecha_devolucion_prevista ?? undefined,
      fechaDevolucionReal: l.fecha_devolucion_real ?? undefined,
      estado: (l.estado_nombre as EstadoSolicitud) || 'entregada',
      observaciones: l.notas_adicionales ?? undefined,
      referencia: l.referencia,
      creadoEn: ahora,
      actualizadoEn: ahora,
    };
  });

  ngOnInit(): void {
    this.auth.refreshSession().subscribe({
      next: () => this.cargar(),
      error: () => this.cargar(),
    });

    // EN VIVO, igual que la pantalla de bodega.
    //
    // Esta pantalla enseña al líder en qué va cada solicitud suya, y hasta hoy
    // solo se actualizaba al entrar: si bodega aprobaba o entregaba algo
    // mientras la miraba, el estado se quedaba quieto y no habia forma de
    // saberlo sin recargar. Su campana sí recibía el empujón —
    // `PortalNotificacionesService` lleva suscrito desde #31— asi que las dos
    // señales iban descoordinadas: el aviso llegaba y la lista de al lado
    // seguia diciendo lo de antes.
    //
    // El socket es compartido y admite varios suscriptores: esto no abre una
    // segunda conexión, se cuelga de la que ya usa la campana.
    this.dejarDeEscuchar = this.vivos.suscribir(
      () => this.cargar(),
      () => firstValueFrom(this.auth.refreshSession()),
    );
  }

  cargar(): void {
    this.cargando.set(true);
    this.solicitudApi.listarMias().subscribe({
      next: (items) => {
        this.lineas.set(items);
        this.cargando.set(false);
        this.notificaciones.sincronizarAhora();
      },
      error: () => {
        this.lineas.set([]);
        this.cargando.set(false);
        this.mensajeError.set('No fue posible cargar tus solicitudes.');
      },
    });
  }

  private readonly todas = computed(() => this.lineas());

  private deVista(v: VistaMovimientos): LineaColaApi[] {
    return this.todas().filter((s) => vistaDeEstado(s.estado_nombre) === v);
  }

  readonly pendientes = computed(() => this.deVista('pendientes'));
  readonly aprobadas = computed(() => this.deVista('aprobadas'));
  readonly rechazadas = computed(() => this.deVista('rechazadas'));
  readonly activas = computed(() => this.deVista('activas'));
  readonly historial = computed(() => this.deVista('historial'));

  readonly listaActual = computed(() => {
    switch (this.vista()) {
      case 'pendientes':
        return this.pendientes();
      case 'aprobadas':
        return this.aprobadas();
      case 'rechazadas':
        return this.rechazadas();
      case 'activas':
        return this.activas();
      case 'historial':
        return this.historial();
    }
  });

  readonly stats = computed(() => ({
    pendientes: this.pendientes().length,
    aprobadas: this.aprobadas().length,
    rechazadas: this.rechazadas().length,
    activas: this.activas().length,
    historial: this.historial().length,
    total: this.todas().length,
  }));

  readonly estadisticasMovimiento = computed((): PortalMovEstadistica[] => {
    const s = this.stats();
    const total = s.total || 1;
    return [
      {
        id: 'pendientes',
        label: 'Pendientes',
        value: s.pendientes,
        pct: Math.round((s.pendientes / total) * 100),
        css: 'reservado',
      },
      {
        id: 'aprobadas',
        label: 'Aprobadas',
        value: s.aprobadas,
        pct: Math.round((s.aprobadas / total) * 100),
        css: 'disponibles',
      },
      {
        id: 'activas',
        label: 'En préstamo',
        value: s.activas,
        pct: Math.round((s.activas / total) * 100),
        css: 'en_uso',
      },
      {
        id: 'historial',
        label: 'Historial',
        value: s.historial,
        pct: Math.round((s.historial / total) * 100),
        css: 'mantencion',
      },
    ];
  });

  readonly tituloLista = computed(() => {
    const map: Record<VistaMovimientos, string> = {
      pendientes: 'Solicitudes pendientes',
      aprobadas: 'Solicitudes aprobadas',
      rechazadas: 'Solicitudes rechazadas',
      activas: 'Equipos en préstamo',
      historial: 'Historial de devoluciones',
    };
    return map[this.vista()];
  });

  setVista(v: VistaMovimientos): void {
    this.vista.set(v);
    this.expandidaId.set(null);
    this.mensajeOk.set(null);
    this.mensajeError.set(null);
  }

  logout(): void {
    this.auth.logoutAndRedirect(this.router);
  }

  estaExpandida(id: string): boolean {
    return this.expandidaId() === id;
  }

  toggleDetalle(linea: LineaColaApi, event?: Event): void {
    event?.stopPropagation();
    event?.preventDefault();
    this.expandidaId.update((actual) => (actual === linea.linea_uuid ? null : linea.linea_uuid));
  }

  /** Texto corto del cajón, según el estado del movimiento. */
  detalleResumen(linea: LineaColaApi): string {
    if (this.prorrogaPendiente(linea)) {
      return 'Prórroga solicitada: bodega debe aprobarla. La prevista original no cambia hasta la confirmación.';
    }
    if (this.devolucionPendiente(linea)) {
      return 'Devolución solicitada: entrega el equipo en bodega; seguirá En uso hasta la confirmación.';
    }
    if (this.estaVencida(linea)) {
      return 'Préstamo fuera de plazo. Solicita la devolución o coordina con bodega.';
    }
    switch (linea.estado_nombre) {
      case 'pendiente':
        return 'Tu solicitud está en cola de revisión por bodega.';
      case 'aprobada':
        return 'Solicitud aprobada. Pendiente de entrega física del equipo.';
      case 'rechazada':
        return 'Solicitud rechazada. Revisa el motivo o genera una nueva solicitud.';
      case 'entregada':
        if ((linea.dias_prorroga ?? 0) > 0) {
          return 'Equipo en préstamo con prórroga aprobada. Puedes solicitar la devolución cuando quieras.';
        }
        return 'Equipo en préstamo. Puedes solicitar prórroga (una vez) o la devolución.';
      case 'devuelta':
        return 'Devolución confirmada. Movimiento cerrado en el historial.';
      case 'vencida':
        return 'Préstamo vencido registrado en el historial.';
      default:
        return linea.motivo?.trim() || 'Detalle de tu solicitud y plazos asociados.';
    }
  }

  /** Métricas del cajón (mismo patrón visual que Inventario, campos de movimientos). */
  metricasLinea(linea: LineaColaApi): PortalMovMetrica[] {
    const items: PortalMovMetrica[] = [
      { label: 'Estado actual', value: this.labelEstado(linea) },
      { label: 'Modalidad', value: this.esPermanente(linea) ? 'Asignación permanente' : 'Préstamo por tiempo' },
      { label: 'Fecha de solicitud', value: this.fechaCorta(linea.fecha_solicitud) },
    ];
    // Quién lo tiene, y para quién se pidió — que después de un traspaso ya no
    // son la misma persona. Antes solo se enseñaba lo segundo, así que el
    // equipo seguía figurando a nombre del primero para siempre.
    const tiene = this.poseedor(linea);
    if (tiene && tiene !== linea.persona_nombre) {
      items.push({ label: 'Lo tiene ahora', value: tiene });
      if (linea.persona_nombre) {
        items.push({ label: 'Se pidió para', value: linea.persona_nombre });
      }
    } else if (linea.persona_nombre) {
      // Coinciden: una sola fila. Cuando el líder pide para sí mismo tampoco
      // hay integrante que nombrar, y repetir el suyo no aporta nada.
      items.push({ label: 'Asignado a', value: linea.persona_nombre });
    }
    // Una permanente no tiene «hasta cuándo»: mostrar la fila vacía haría
    // pensar que falta un dato.
    if (!this.esPermanente(linea)) {
      items.push({ label: 'Fecha necesaria', value: this.fechaCorta(linea.fecha_necesaria) });
    }
    if (linea.fecha_entrega) {
      items.push({ label: 'Fecha de entrega', value: this.fechaCorta(linea.fecha_entrega) });
    }
    if (linea.fecha_devolucion_prevista) {
      items.push({
        label: 'Devolución original',
        value: this.fechaCorta(linea.fecha_devolucion_prevista),
      });
    }
    const efectiva = this.fechaEfectiva(linea);
    if (efectiva) {
      items.push({
        label: 'Devolución vigente',
        value: this.estaVencida(linea)
          ? `${this.fechaCorta(efectiva)} · Vencida`
          : this.fechaCorta(efectiva),
      });
    }
    if ((linea.dias_prestamo ?? 0) > 0) {
      items.push({ label: 'Días de préstamo', value: String(linea.dias_prestamo) });
    }
    if ((linea.dias_prorroga ?? 0) > 0) {
      items.push({ label: 'Días de prórroga', value: String(linea.dias_prorroga) });
    }
    if (linea.fecha_extension_solicitada) {
      items.push({
        label: this.prorrogaPendiente(linea) ? 'Prórroga pedida el' : 'Prórroga del',
        value: this.fechaCorta(linea.fecha_extension_solicitada),
      });
    }
    if (linea.motivo_extension?.trim()) {
      items.push({
        label: 'Motivo de la prórroga',
        value: linea.motivo_extension.trim(),
      });
    }
    if (linea.motivo_devolucion?.trim()) {
      items.push({
        label: 'Motivo devolución',
        value: linea.motivo_devolucion.trim(),
      });
    }
    if (linea.comentarios_devolucion?.trim()) {
      items.push({
        label: 'Comentarios devolución',
        value: linea.comentarios_devolucion.trim(),
      });
    }
    if (linea.fecha_devolucion_real) {
      items.push({ label: 'Devuelto el', value: this.fechaCorta(linea.fecha_devolucion_real) });
    }
    if (linea.fecha_evaluacion) {
      items.push({ label: 'Evaluado el', value: this.fechaCorta(linea.fecha_evaluacion) });
    }
    return items.slice(0, 8);
  }

  private fechaCorta(iso: string | null | undefined): string {
    if (!iso) return '—';
    return this.datePipe.transform(iso, 'mediumDate') ?? '—';
  }

  /** Fecha vigente para vencimiento: efectiva (cálculo) o guardada. */
  fechaEfectiva(linea: LineaColaApi): string | null {
    return linea.fecha_devolucion_efectiva ?? linea.fecha_devolucion_prevista ?? null;
  }

  labelEstado(linea: LineaColaApi): string {
    if (linea.estado_nombre === 'devolucion_solicitada') return 'Devolución solicitada';
    if (linea.estado_nombre === 'extension_solicitada') return 'Prórroga solicitada';
    if (linea.estado_nombre === 'entregada' && (linea.dias_prorroga ?? 0) > 0) {
      return 'Plazo extendido';
    }
    return (
      ESTADOS_SOLICITUD.find((e) => e.value === (linea.estado_nombre as EstadoSolicitud))
        ?.label ?? linea.estado_nombre
    );
  }

  /** Ausente en líneas antiguas: se asume por tiempo. */
  esPermanente(linea: LineaColaApi): boolean {
    return linea.tipo_asignacion === 'permanente';
  }

  /** Quién tiene el equipo ahora, o null si no se puede afirmar.
   *
   *  `poseedor_nombre` viene vacío en dos casos que NO son lo mismo: el equipo
   *  lo tiene el líder, o todavía no ha salido de bodega. Solo se nombra al
   *  líder cuando la línea ya está entregada; antes de eso no hay nada que
   *  afirmar y decirlo sería inventar.
   */
  poseedor(linea: LineaColaApi): string | null {
    if (linea.poseedor_nombre) return linea.poseedor_nombre;
    return ESTADOS_EN_MANO.includes(linea.estado_nombre ?? '')
      ? 'el líder'
      : null;
  }

  /** Chip compacto: modalidad + a quién (va a la izquierda del estado). */
  chipAsignacion(linea: LineaColaApi): string | null {
    const base = this.esPermanente(linea) ? 'Asignación' : 'Préstamo';
    const quien = this.nombreAsignado(linea);
    return quien ? `${base} · ${quien}` : base;
  }

  /** Nombre de a quién está / se asignó el equipo. */
  nombreAsignado(linea: LineaColaApi): string | null {
    const poseedor = linea.poseedor_nombre?.trim();
    if (poseedor) return poseedor;
    const persona = linea.persona_nombre?.trim();
    return persona || null;
  }

  tipoBadge(linea: LineaColaApi): string {
    if (linea.estado_nombre === 'entregada' && (linea.dias_prorroga ?? 0) > 0) {
      return 'plazo_extendido';
    }
    return linea.estado_nombre;
  }

  devolucionPendiente(linea: LineaColaApi): boolean {
    return linea.estado_nombre === 'devolucion_solicitada';
  }

  prorrogaPendiente(linea: LineaColaApi): boolean {
    return linea.estado_nombre === 'extension_solicitada';
  }

  nombreEquipo(linea: LineaColaApi): string {
    return tituloArticuloSolicitud(linea.articulo_nombre, linea.articulo_numero_serie);
  }

  estaVencida(linea: LineaColaApi): boolean {
    // Una permanente no tiene plazo: no puede estar vencida aunque una fila
    // antigua traiga la bandera puesta.
    if (this.esPermanente(linea)) return false;
    if (linea.vencida) return true;
    const enPrestamo =
      linea.estado_nombre === 'entregada' ||
      linea.estado_nombre === 'devolucion_solicitada' ||
      linea.estado_nombre === 'extension_solicitada';
    const efectiva = this.fechaEfectiva(linea);
    if (!efectiva || !enPrestamo) return false;
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(efectiva);
    if (!m) return false;
    const prevista = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    const hoy = new Date();
    hoy.setHours(0, 0, 0, 0);
    return prevista < hoy;
  }

  puedeDevolver(linea: LineaColaApi): boolean {
    return linea.estado_nombre === 'entregada' && !linea.es_accesorio_kit;
  }

  puedeProrrogar(linea: LineaColaApi): boolean {
    // Prorrogar una asignación sin plazo no significa nada; el backend la
    // rechaza con 409 y ofrecer el botón solo lleva al error.
    if (this.esPermanente(linea)) return false;
    return (
      linea.estado_nombre === 'entregada' &&
      !!linea.fecha_entrega &&
      (linea.dias_prorroga ?? 0) === 0 &&
      !linea.es_accesorio_kit
    );
  }

  /** Accesorio en préstamo: acciones van con el padre del kit. */
  esAccesorioEnPrestamo(linea: LineaColaApi): boolean {
    return Boolean(linea.es_accesorio_kit) && linea.estado_nombre === 'entregada';
  }

  etiquetaEquipoPadreKit(linea: LineaColaApi): string {
    const serie = linea.kit_padre_numero_serie?.trim();
    return serie || 'principal';
  }

  abrirDevolucion(linea: LineaColaApi): void {
    this.mensajeOk.set(null);
    this.mensajeError.set(null);
    this.lineaDevolucion.set(linea);
    this.modalAbierto.set(true);
  }

  descargarDocumento(linea: LineaColaApi): void {
    if (this.descargandoDocumentoUuid()) return;
    this.mensajeOk.set(null);
    this.mensajeError.set(null);
    this.descargandoDocumentoUuid.set(linea.solicitud_uuid);
    this.solicitudApi.descargarDocumento(linea.solicitud_uuid).subscribe({
      next: (blob) => {
        descargarBlobComoArchivo(
          blob,
          nombreArchivoDocumentoSolicitud(linea.referencia || linea.solicitud_uuid)
        );
        this.descargandoDocumentoUuid.set(null);
        this.mensajeOk.set('Documento descargado. La generación quedó registrada.');
      },
      error: (err) => {
        this.descargandoDocumentoUuid.set(null);
        void mensajeErrorDescargaBlob(
          err,
          'No fue posible descargar el documento.'
        ).then((msg) => this.mensajeError.set(msg));
      },
    });
  }

  cerrarDevolucion(): void {
    this.modalAbierto.set(false);
    this.lineaDevolucion.set(null);
    this.enviandoDevolucion.set(false);
  }

  abrirProrroga(linea: LineaColaApi): void {
    this.mensajeOk.set(null);
    this.mensajeError.set(null);
    this.lineaProrroga.set(linea);
    this.modalProrrogaAbierto.set(true);
  }

  cerrarProrroga(): void {
    this.modalProrrogaAbierto.set(false);
    this.lineaProrroga.set(null);
    this.enviandoProrroga.set(false);
  }

  confirmarProrroga(payload: {
    fecha_extension_solicitada: string;
    motivo_extension: string | null;
  }): void {
    const linea = this.lineaProrroga();
    if (!linea) return;

    this.enviandoProrroga.set(true);
    this.mensajeError.set(null);

    this.solicitudApi
      .prorrogarLinea(linea.solicitud_uuid, linea.linea_uuid, {
        fecha_extension_solicitada: payload.fecha_extension_solicitada,
        motivo_extension: payload.motivo_extension,
      })
      .subscribe({
        next: () => {
          this.cerrarProrroga();
          this.vista.set('activas');
          this.mensajeOk.set(
            'Prórroga enviada. Bodega debe aprobarla; la prevista original no cambia hasta la confirmación.'
          );
          this.cargar();
        },
        error: (err) => {
          this.enviandoProrroga.set(false);
          this.mensajeError.set(
            err?.error?.detail || 'No fue posible registrar la prórroga.'
          );
        },
      });
  }

  confirmarDevolucion(payload: {
    motivoDevolucion: string;
    comentariosDevolucion: string;
    imagenesDevolucion: string[];
  }): void {
    const linea = this.lineaDevolucion();
    if (!linea) return;

    this.enviandoDevolucion.set(true);
    this.mensajeError.set(null);

    this.solicitudApi.solicitarDevolucionLinea(linea.solicitud_uuid, linea.linea_uuid, {
      imagenes: payload.imagenesDevolucion,
      motivo: payload.motivoDevolucion,
      comentarios: payload.comentariosDevolucion || null,
    }).subscribe({
      next: () => {
        this.cerrarDevolucion();
        this.vista.set('activas');
        this.mensajeOk.set(
          'Solicitud enviada. Entrega el equipo en bodega hoy: seguirá En uso hasta que un bodeguero confirme la recepción.'
        );
        this.cargar();
      },
      error: (err) => {
        this.enviandoDevolucion.set(false);
        this.mensajeError.set(
          err?.error?.detail || 'No fue posible enviar la solicitud de devolución.'
        );
      },
    });
  }
}
