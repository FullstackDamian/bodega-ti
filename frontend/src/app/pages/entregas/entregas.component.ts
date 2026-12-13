import {
  Component,
  DestroyRef,
  ElementRef,
  HostListener,
  OnDestroy,
  OnInit,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from "@angular/core";
import { takeUntilDestroyed } from "@angular/core/rxjs-interop";
import { FormsModule } from "@angular/forms";
import { ActivatedRoute, ParamMap, Router, RouterLink } from "@angular/router";
import { firstValueFrom, forkJoin, of } from "rxjs";
import { catchError } from "rxjs/operators";
import { AuthSessionService } from "../../core/services/auth-session.service";
import { AvisosVivosService } from "../../core/services/avisos-vivos.service";
import { AgenciaScopeService } from "../../core/services/agencia-scope.service";
import { SolicitudApiService } from "../../core/services/solicitud-api.service";
import { MobileShellService } from "../../core/services/mobile-shell.service";
import { StatusBadgeComponent } from "../../shared/components/status-badge/status-badge.component";
import { UiSelectComponent } from "../../shared/components/ui-select/ui-select.component";
import { UiSelectOption } from "../../shared/components/ui-select/ui-select.model";
import { Equipo } from "../../core/models/equipo.model";
import {
  ESTADOS_SOLICITUD,
  EstadoSolicitud,
  Solicitud,
} from "../../core/models/solicitud.model";
import {
  LineaColaApi,
  ResumenSolicitudesApi,
} from "../../core/models/solicitud-api.model";
import type { TipoAsignacion } from "../../core/models/persona.model";
import {
  ReasignacionApi,
  reasignacionPendiente,
} from "../../core/models/reasignacion.model";
import { ReasignacionApiService } from "../../core/services/reasignacion-api.service";
import {
  AGENCIAS,
  Agencia,
  AgenciaId,
  agenciaById,
  labelAgencia,
  logoAgenciaSiConocida,
  inicialesAgencia,
  shortLabelAgencia,
} from "../../core/models/agencia.model";
import {
  ChartSeriesView,
  buildChartSeriesGeometries,
  scaleTrendToValue,
  totalAmountParts,
} from "../../shared/utils/inv-chart.utils";
import {
  MovimientoRecienteView,
  capitalizarEstado,
  detalleMovimientoReciente,
  fechaMovimientoAbsoluta,
  formatFechaDmY,
  formatFechaHoraDmY,
  mapearMovimientoReciente,
} from "../../shared/utils/movimiento-reciente.utils";
import { MovimientoRecienteApi } from "../../core/models/movimiento-reciente.model";

import Swal from "sweetalert2";
import { tituloArticuloSolicitud } from "../../shared/utils/articulo-display.utils";
import {
  ESTADOS_PENDIENTES_DE_BODEGA,
  esperaDecisionDeBodega,
} from "../../core/utils/cola-bodega.utils";
import {
  descargarBlobComoArchivo,
  mensajeErrorDescargaBlob,
  nombreArchivoDocumentoSolicitud,
  nombreArchivoReporteMovimientos,
} from "../../shared/utils/download-blob.utils";

type VistaPanel = "dashboard" | "solicitudes" | "agencia";
type VistaTabla = "activas" | "historial";
type ResumenCard = "activas" | "por_vencer" | "vencidas" | "devueltas";
type ChartPeriod = "1year" | "6month" | "3month" | "1month";
type FiltroSolicitudEstado = "pendientes" | "todas" | EstadoSolicitud;
/** Ciclo de vida en el archivo por agencia del sidebar. */
type FiltroCicloArchivo = "todas" | "actuales" | "en_curso" | "cerradas";
type TipoSugerenciaMov = "equipo" | "movimiento" | "agencia";

interface SugerenciaBusquedaMov {
  id: string;
  tipo: TipoSugerenciaMov;
  titulo: string;
  subtitulo: string;
  lineaId?: string;
  equipoCodigo?: string;
  agenciaUuid?: string;
}

const ARCHIVO_PAGE_SIZE = 10;

interface FilaHistorial {
  solicitud: Solicitud;
  equipo: Equipo | undefined;
}

interface FilaSolicitudRecibida {
  solicitud: Solicitud;
  equipo: Equipo | undefined;
  /** Mock legacy (ids locales alta|boreal…). */
  agenciaId: AgenciaId | undefined;
  /** UUID real de agencia (API). */
  agenciaUuid?: string;
  agenciaNombre?: string;
  /** Presente cuando la fila viene de la API real. */
  solicitudUuid?: string;
  articuloCodigo?: string;
  articuloNumeroSerie?: string;
  articuloNombre?: string;
  /** Primera prevista (tabla); no cambia con la prórroga. */
  fechaDevolucionPrevistaGuardada?: string;
  /** Fecha vigente: entrega + días préstamo + días prórroga. */
  fechaDevolucionEfectiva?: string;
  /** Prórroga aprobada (hecho); no es un estado de catálogo. */
  diasProrroga?: number;
  diasPrestamo?: number;
  fechaExtensionSolicitada?: string;
  motivoExtension?: string;
  motivoDevolucion?: string;
  comentariosDevolucion?: string;
  /** 'permanente' cambia la entrega: sin fecha de devolución. */
  tipoAsignacion?: TipoAsignacion;
  /**
   * Renovación: esta línea reemplaza un equipo que ya está fuera de bodega.
   *
   * No es un estado del catálogo —la línea sigue siendo pendiente, aprobada o
   * entregada— pero cambia lo que le pasa al bodeguero al confirmar la entrega:
   * o le entra otro equipo a la cola de recepción, o ese equipo cambia de manos
   * dentro de la cuadrilla. Evaluar sin verlo es evaluar a ciegas.
   */
  esRenovacion?: boolean;
  renuevaArticuloCodigo?: string;
  renuevaArticuloNombre?: string;
  renuevaPersonaNombre?: string;
  destinoEquipoReemplazado?: 'devolver' | 'reasignar';
  reasignarAPersonaNombre?: string;
  /** Integrante destinatario; el equipo pasa por el líder pero termina ahí. */
  personaNombre?: string;
  poseedorNombre?: string;
  /** Accesorio de kit: sin botones Aprobar/Rechazar (van con el padre). */
  esAccesorioKit?: boolean;
  /** S/N del equipo padre (accesorios de kit). */
  kitPadreNumeroSerie?: string;
  /** Evidencia fotográfica real (solo URLs existentes). */
  imagenesDevolucion?: string[];
}

interface EstadisticaMovimiento {
  id: Exclude<ResumenCard, "activas">;
  label: string;
  value: number;
  pct: number;
}

interface ResumenCardData {
  id: ResumenCard;
  label: string;
  value: number;
  sub: string;
  pct: number | null;
  detalle: string;
}

interface ResumenMetrica {
  label: string;
  value: string;
}

interface AgenciaMovimientos {
  id: string;
  label: string;
  count: number;
  porVencer: number;
  pct: number;
  highlight: boolean;
}

@Component({
  selector: "app-entregas",
  standalone: true,
  imports: [FormsModule, RouterLink, StatusBadgeComponent, UiSelectComponent],
  templateUrl: "./entregas.component.html",
  styleUrl: "./entregas.component.scss",
})
export class EntregasComponent implements OnInit, OnDestroy {
  private readonly auth = inject(AuthSessionService);
  private readonly vivos = inject(AvisosVivosService);
  /** Devuelto por `suscribir`. Se llama al destruir la pantalla. */
  private dejarDeEscuchar: (() => void) | null = null;
  private readonly solicitudApi = inject(SolicitudApiService);
  private readonly reasignacionApi = inject(ReasignacionApiService);
  private readonly agenciaScope = inject(AgenciaScopeService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);
  private readonly mobileShell = inject(MobileShellService);
  readonly agencias = AGENCIAS;
  /** Agencias reales del API para el archivo del sidebar. */
  readonly railAgenciasApi = computed(() =>
    this.agenciaScope.agencias().map((ag, index) => {
      const logo = logoAgenciaSiConocida(ag.codigo);
      return {
        uuid: ag.uuid,
        label: ag.nombre,
        shortLabel: ag.codigo || ag.nombre,
        short: inicialesAgencia(ag.codigo, ag.nombre),
        logo: logo ?? "",
        hasLogo: !!logo,
        tint: index % 6,
      };
    }),
  );
  readonly filtroSolicitudEstadoOptions: UiSelectOption[] = [
    { value: "todas", label: "Todas" },
    { value: "pendientes", label: "Por gestionar" },
    { value: "pendiente", label: "Pendiente" },
    { value: "aprobada", label: "Aprobada" },
    { value: "rechazada", label: "Rechazada" },
    { value: "entregada", label: "Entregada" },
    { value: "devolucion_solicitada", label: "Devoluciones por recibir" },
    { value: "extension_solicitada", label: "Prórrogas por aprobar" },
    { value: "devuelta", label: "Devuelta" },
  ];

  readonly archivoCicloOptions: UiSelectOption[] = [
    { value: "todas", label: "Todas" },
    { value: "actuales", label: "Actuales" },
    { value: "en_curso", label: "En curso" },
    { value: "cerradas", label: "Cerradas" },
  ];

  readonly labelAgencia = labelAgencia;
  readonly shortLabelAgencia = shortLabelAgencia;
  readonly agenciaById = agenciaById;

  /** Cola real (líneas) desde API. */
  readonly lineasCola = signal<LineaColaApi[]>([]);
  readonly colaError = signal<string | null>(null);
  readonly colaCargando = signal(false);
  /** true tras el primer intento de carga API (éxito o error). Evita mostrar mock. */
  readonly colaDesdeApi = signal(false);
  /** KPIs reales del Resumen (GET /solicitudes/resumen). */
  readonly resumenApi = signal<ResumenSolicitudesApi | null>(null);
  /** true desde el inicio para no pintar mock/ceras “reales” antes del token. */
  readonly resumenCargando = signal(true);
  readonly accionLineaId = signal<string | null>(null);
  /** Clave de descarga PDF en curso (`reporte`, `reporte:uuid`, `solicitud:uuid`). */
  readonly descargaPdfKey = signal<string | null>(null);
  readonly movimientosRecientesApi = signal<MovimientoRecienteApi[]>([]);
  readonly movimientosRecientesCargando = signal(false);
  /** Línea señalada por teletransporte desde inventario. */
  readonly lineaResaltadaId = signal<string | null>(null);

  vistaPanel = signal<VistaPanel>("dashboard");
  /** UUID de agencia cuando vistaPanel === 'agencia' (archivo completo). */
  vistaAgenciaUuid = signal<string | null>(null);
  vistaTabla = signal<VistaTabla>("activas");
  busqueda = signal("");
  sugerenciasAbiertas = signal(false);
  /** 'todas' o UUID real de agencia (API). */
  filtroSolicitudAgencia = signal<"todas" | string>("todas");
  /** Por defecto todas las líneas (no solo «por gestionar»). */
  filtroSolicitudEstado = signal<FiltroSolicitudEstado>("todas");
  /** Filtro de ciclo en el archivo por agencia. */
  archivoCiclo = signal<FiltroCicloArchivo>("todas");
  archivoPagina = signal(1);
  archivoDetalleId = signal<string | null>(null);
  /** Montaje del drawer (persiste durante animación de cierre). */
  archivoDrawerMontado = signal(false);
  /** Clase is-open para translateX / fade. */
  archivoDrawerAbierto = signal(false);
  private archivoDrawerCloseTimer: ReturnType<typeof setTimeout> | null = null;
  chartPeriod = signal<ChartPeriod>("6month");
  resumenActivo = signal<ResumenCard>("activas");
  resumenDrawerAbierto = signal(false);
  chartHover = signal<ResumenCard | null>(null);
  detalleAgenciasAbierto = signal(false);
  /** Lista expandible de movimientos recientes (mismo patrón + que por agencia). */
  detalleMovimientosAbierto = signal(false);
  /** Fila expandida en Movimientos recientes (panel inferior). */
  readonly movimientoExpandidoId = signal<string | null>(null);

  private readonly movimientosRecientesCardRef = viewChild<
    ElementRef<HTMLElement>
  >("movimientosRecientesCard");
  private readonly entregasAgenciaCardRef = viewChild<ElementRef<HTMLElement>>(
    "entregasAgenciaCard",
  );
  private expandScrollRaf: number | null = null;

  private readonly resumenOrden: ResumenCard[] = [
    "activas",
    "por_vencer",
    "vencidas",
    "devueltas",
  ];
  private lineaPendienteTeleport: string | null = null;
  /** Vista llegada por URL (?vista=) pendiente de aplicar (drawer móvil). */
  private readonly vistaUrlPendiente = signal<string | null>(null);
  private clearHighlightTimer: ReturnType<typeof setTimeout> | null = null;
  private limpiandoQueryTeleport = false;
  private omitirPrimeraCargaTenant = true;
  /** Evita que una respuesta vieja (1 agencia) pise el merge de todas. */
  private colaLoadGen = 0;

  constructor() {
    effect(() => {
      const uuid =
        this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
      const nAgencias = this.agenciaScope.agencias().length;
      if (!uuid) return;
      void nAgencias;

      if (this.omitirPrimeraCargaTenant) {
        this.omitirPrimeraCargaTenant = false;
        // Siempre cargar: si aún no hay lista de agencias, el efecto se re-dispara al llegar.
        this.cargarColaApi();
        return;
      }
      this.cargarColaApi();
    });

    // Vista destino llegada por URL (?vista=, drawer móvil). Si apunta a una
    // agencia, espera a que el rail cargue: el effect re-corre al llegar.
    effect(() => {
      const view = this.vistaUrlPendiente();
      if (view == null) return;
      const agencias = this.railAgenciasApi();
      untracked(() => {
        if (view === "dashboard" || view === "solicitudes") {
          this.vistaUrlPendiente.set(null);
          this.setVistaPanel(view);
          return;
        }
        if (view === "agencias") {
          const first = agencias[0];
          if (!first) return;
          this.vistaUrlPendiente.set(null);
          this.abrirArchivoAgencia(first.uuid);
          return;
        }
        if (agencias.some((a) => a.uuid === view)) {
          this.vistaUrlPendiente.set(null);
          this.abrirArchivoAgencia(view);
        }
      });
    });

    effect(() => {
      const vista = this.vistaPanel();
      const agUuid = this.vistaAgenciaUuid();
      const agencias = this.railAgenciasApi();

      let viewTitle = "Movimientos";
      if (vista === "solicitudes") viewTitle = "Solicitudes";
      else if (vista === "agencia") {
        viewTitle =
          agencias.find((a) => a.uuid === agUuid)?.shortLabel ?? "Agencia";
      }

      this.mobileShell.setContext({
        sectionKey: "movimientos",
        viewTitle,
        sectionTitle: "Movimientos",
        items: [
          {
            id: "dashboard",
            label: "Movimientos",
            icon: "movimientos",
            active: vista === "dashboard",
            run: () => this.setVistaPanel("dashboard"),
          },
          {
            id: "solicitudes",
            label: "Solicitudes",
            icon: "solicitudes",
            active: vista === "solicitudes",
            badge: this.totalPendientes(),
            run: () => this.setVistaPanel("solicitudes"),
          },
          ...agencias.map((ag) => ({
            id: ag.uuid,
            label: ag.shortLabel,
            icon: "agencias" as const,
            active: vista === "agencia" && agUuid === ag.uuid,
            run: () => this.abrirArchivoAgencia(ag.uuid),
          })),
        ],
      });
    });
  }

  ngOnInit(): void {
    this.aplicarQueryTeleport(this.route.snapshot.queryParamMap);
    this.route.queryParamMap
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((params) => {
        if (this.limpiandoQueryTeleport) return;
        this.aplicarQueryTeleport(params);
      });

    this.auth.refreshSession().subscribe({
      next: () => {
        this.agenciaScope.init();
        this.cargarColaApi();
      },
      error: () => {
        this.agenciaScope.init();
        this.cargarColaApi();
      },
    });

    // EL CONTADOR DEL RAIL EN VIVO.
    //
    // `totalPendientes()` se deriva de `lineasCola()`, que solo cambia cuando
    // algo llama a `cargarColaApi()`. Esta pantalla no tenía temporizador ni
    // socket, así que el círculo rojo solo se movía cuando el bodeguero hacía
    // algo: si un líder levantaba una solicitud mientras él miraba la pantalla,
    // el número se quedaba quieto.
    //
    // La campana sí recibía el empujón —`AdminNotificacionesService` está
    // suscrito desde siempre—, y de ahí venía la sensación de que las dos
    // señales iban descoordinadas: eran dos fuentes distintas, una empujada y
    // la otra no.
    //
    // El socket es compartido y admite varios suscriptores, así que esto no
    // abre una segunda conexión: se cuelga de la que ya existe.
    this.dejarDeEscuchar = this.vivos.suscribir(
      () => this.cargarColaApi(),
      () => firstValueFrom(this.auth.refreshSession()),
    );
  }

  ngOnDestroy(): void {
    if (this.clearHighlightTimer) clearTimeout(this.clearHighlightTimer);
    if (this.archivoDrawerCloseTimer)
      clearTimeout(this.archivoDrawerCloseTimer);
    this.cancelExpandScroll();
    this.mobileShell.clearContextIfOwner("movimientos");
    // Si somos el último suscriptor, el servicio cierra el socket solo.
    this.dejarDeEscuchar?.();
    this.dejarDeEscuchar = null;
  }

  /** Abre solicitudes (cualquier estado) y prepara el resaltado de la línea. */
  private aplicarQueryTeleport(params: ParamMap): void {
    const vista = params.get("vista");
    const linea = params.get("linea");
    const agencia = params.get("agencia");

    if (agencia && this.auth.isAdmin()) {
      this.agenciaScope.setAgencia(agencia);
    }

    // Vistas del drawer (redirección parametrizada): dashboard, "agencias"
    // o el uuid de una agencia. "solicitudes" sigue el flujo teleport de abajo.
    if (!linea && vista && vista !== "solicitudes") {
      this.vistaUrlPendiente.set(vista);
      return;
    }

    if (!linea && vista !== "solicitudes") return;

    if (vista === "solicitudes" || linea) {
      this.vistaPanel.set("solicitudes");
      this.filtroSolicitudAgencia.set("todas");
      this.filtroSolicitudEstado.set("todas");
    }

    if (!linea) return;

    this.filtroSolicitudEstado.set("todas");
    this.busqueda.set("");
    this.lineaPendienteTeleport = linea;
    this.intentarResaltarLinea(linea);
  }

  private intentarResaltarLinea(lineaId: string): void {
    if (this.colaCargando()) return;

    const enApi = this.lineasCola().some((l) => l.linea_uuid === lineaId);
    if (this.colaDesdeApi() && !enApi) {
      this.lineaPendienteTeleport = null;
      this.limpiarQueryTeleport();
      return;
    }
    if (!enApi) return;

    this.lineaResaltadaId.set(lineaId);
    if (this.clearHighlightTimer) clearTimeout(this.clearHighlightTimer);

    queueMicrotask(() => {
      requestAnimationFrame(() => {
        const el = document.getElementById(`mov-linea-${lineaId}`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
          this.lineaPendienteTeleport = null;
          this.limpiarQueryTeleport();
        }
      });
    });

    this.clearHighlightTimer = setTimeout(() => {
      this.lineaResaltadaId.set(null);
      this.clearHighlightTimer = null;
    }, 1950);
  }

  private limpiarQueryTeleport(): void {
    if (!this.route.snapshot.queryParamMap.keys.length) return;
    this.limpiandoQueryTeleport = true;
    void this.router
      .navigate([], {
        relativeTo: this.route,
        queryParams: {},
        replaceUrl: true,
      })
      .finally(() => {
        this.limpiandoQueryTeleport = false;
      });
  }

  /**
   * Traspasos de equipo entre integrantes esperando decisión.
   *
   * Van aquí y no en su propia pantalla porque para el bodeguero son lo mismo
   * que una renovación con destino «reasignar»: un equipo cambiando de manos
   * que él tiene que autorizar. Separarlos en otra vista sería pedirle que
   * recuerde mirar en dos sitios.
   */
  readonly reasignacionesPendientes = signal<ReasignacionApi[]>([]);
  readonly reasignacionAccionUuid = signal<string | null>(null);
  readonly reasignacionError = signal<string | null>(null);

  private cargarReasignaciones(agenciaUuid: string): void {
    // Admin en «Todas» ve las de la agencia seleccionada; el backend acota el
    // resto por sesión, así que no hace falta fusionar colas aquí.
    this.reasignacionApi
      .listar({ agenciaUuid, soloPendientes: true })
      .subscribe({
        next: (items) =>
          this.reasignacionesPendientes.set(items.filter(reasignacionPendiente)),
        error: () => this.reasignacionesPendientes.set([]),
      });
  }

  async aprobarReasignacion(r: ReasignacionApi): Promise<void> {
    const ok = await Swal.fire({
      icon: "question",
      title: "¿Autorizar el traspaso?",
      html:
        `<strong>${r.articulo_codigo ?? ""}</strong> pasa de ` +
        `<strong>${r.persona_origen_nombre ?? "?"}</strong> a ` +
        `<strong>${r.persona_destino_nombre ?? "?"}</strong>.` +
        "<br><br>El equipo no vuelve a bodega: nunca salió de la cuadrilla." +
        "<br><br><em>Si forma kit, sus accesorios van con él.</em>",
      showCancelButton: true,
      confirmButtonText: "Autorizar",
      cancelButtonText: "Cancelar",
    });
    if (!ok.isConfirmed) return;
    this.resolverReasignacion(r, true, null);
  }

  async rechazarReasignacion(r: ReasignacionApi): Promise<void> {
    const res = await Swal.fire({
      icon: "warning",
      title: "¿Rechazar el traspaso?",
      html:
        `<strong>${r.articulo_codigo ?? "El equipo"}</strong> pasa a devolución ` +
        "automáticamente: la persona que lo tenía ya no está en la cuadrilla y " +
        "no va a quedarse con nadie." +
        "<br><br>Le entrará a tu cola de recepción. El líder tiene que traerlo." +
        "<br><br><em>Si forma kit, sus accesorios vuelven con él.</em>",
      input: "text",
      inputPlaceholder: "Motivo (opcional, lo verá el líder)",
      showCancelButton: true,
      confirmButtonText: "Rechazar y pedir devolución",
      cancelButtonText: "Cancelar",
    });
    if (!res.isConfirmed) return;
    this.resolverReasignacion(r, false, (res.value as string) || null);
  }

  private resolverReasignacion(
    r: ReasignacionApi,
    aprobar: boolean,
    comentario: string | null,
  ): void {
    this.reasignacionAccionUuid.set(r.uuid);
    this.reasignacionError.set(null);
    const peticion = aprobar
      ? this.reasignacionApi.aprobar(r.uuid, comentario)
      : this.reasignacionApi.rechazar(r.uuid, comentario);
    peticion.subscribe({
      next: () => {
        this.reasignacionAccionUuid.set(null);
        // Recargar la cola entera: al aprobar nace una custodia y eso cambia
        // quién figura con el equipo en el resto de la pantalla.
        this.cargarColaApi();
      },
      error: (err) => {
        this.reasignacionAccionUuid.set(null);
        this.reasignacionError.set(
          (err?.error?.detail as string) ??
            "No se pudo resolver el traspaso. Inténtalo de nuevo.",
        );
      },
    });
  }

  cargarColaApi(): void {
    const tenantUuid =
      this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
    if (!tenantUuid) {
      this.lineasCola.set([]);
      this.movimientosRecientesApi.set([]);
      this.reasignacionesPendientes.set([]);
      this.resumenApi.set(null);
      this.resumenCargando.set(false);
      this.colaDesdeApi.set(true);
      this.colaCargando.set(false);
      return;
    }

    const gen = ++this.colaLoadGen;
    this.colaCargando.set(true);
    this.colaError.set(null);
    this.cargarMovimientosRecientes(tenantUuid);
    this.cargarResumenApi();
    this.cargarReasignaciones(tenantUuid);

    const agencias = this.agenciaScope.agencias();
    // Admin: fusionar colas de todas las agencias activas (pestaña «Todas»).
    if (this.auth.isAdmin() && agencias.length > 0) {
      this.cargarColaTodasAgencias(
        agencias.map((a) => a.uuid),
        gen,
      );
      return;
    }

    this.cargarColaUnaAgencia(tenantUuid, gen);
  }

  private cargarColaUnaAgencia(agenciaUuid: string, gen: number): void {
    this.solicitudApi.listarCola({ agenciaUuid }).subscribe({
      next: (items) => {
        if (gen !== this.colaLoadGen) return;
        this.lineasCola.set(items);
        this.colaDesdeApi.set(true);
        this.colaCargando.set(false);
        if (this.lineaPendienteTeleport) {
          this.intentarResaltarLinea(this.lineaPendienteTeleport);
        }
      },
      error: (err) => {
        if (gen !== this.colaLoadGen) return;
        this.lineasCola.set([]);
        // Mantener modo API aunque falle: nunca reactivar el mock local.
        this.colaDesdeApi.set(true);
        this.colaCargando.set(false);
        this.resumenApi.set(null);
        this.resumenCargando.set(false);
        this.colaError.set(
          err?.error?.detail || "No fue posible cargar la cola de solicitudes.",
        );
      },
    });
  }

  /** Admin: fusiona la cola de cada agencia activa para poder segregarla por pestaña. */
  private cargarColaTodasAgencias(uuids: string[], gen: number): void {
    if (uuids.length === 0) {
      if (gen === this.colaLoadGen) {
        this.lineasCola.set([]);
        this.colaDesdeApi.set(true);
        this.colaCargando.set(false);
      }
      return;
    }

    forkJoin(
      uuids.map((uuid) =>
        this.solicitudApi
          .listarCola({ agenciaUuid: uuid })
          .pipe(catchError(() => of([] as LineaColaApi[]))),
      ),
    ).subscribe({
      next: (listas) => {
        if (gen !== this.colaLoadGen) return;
        const merged = listas
          .flat()
          .sort(
            (a, b) =>
              new Date(b.fecha_solicitud).getTime() -
              new Date(a.fecha_solicitud).getTime(),
          );
        this.lineasCola.set(merged);
        this.colaDesdeApi.set(true);
        this.colaCargando.set(false);
        if (this.lineaPendienteTeleport) {
          this.intentarResaltarLinea(this.lineaPendienteTeleport);
        }
      },
      error: (err) => {
        if (gen !== this.colaLoadGen) return;
        this.lineasCola.set([]);
        this.colaDesdeApi.set(true);
        this.colaCargando.set(false);
        this.colaError.set(
          err?.error?.detail || "No fue posible cargar la cola de solicitudes.",
        );
      },
    });
  }

  /** KPIs globales de Movimientos (toda la plataforma). */
  private cargarResumenApi(): void {
    // No limpiar resumenApi: evita flash a ceros al refrescar.
    this.resumenCargando.set(true);
    this.solicitudApi.listarResumen().subscribe({
      next: (resumen) => {
        this.resumenApi.set(resumen);
        this.resumenCargando.set(false);
      },
      error: (err) => {
        console.error("Error cargando resumen de movimientos:", err);
        this.resumenApi.set(null);
        this.resumenCargando.set(false);
      },
    });
  }

  private cargarMovimientosRecientes(agenciaUuid: string): void {
    this.movimientosRecientesCargando.set(true);
    this.movimientoExpandidoId.set(null);
    this.solicitudApi
      .listarMovimientosRecientes({ agenciaUuid, limit: 6 })
      .subscribe({
        next: (items) => {
          this.movimientosRecientesApi.set(items);
          this.movimientosRecientesCargando.set(false);
        },
        error: (err) => {
          console.error("Error cargando movimientos recientes:", err);
          this.movimientosRecientesApi.set([]);
          this.movimientosRecientesCargando.set(false);
        },
      });
  }

  private lineaApiAFila(l: LineaColaApi): FilaSolicitudRecibida {
    const ahora = l.fecha_solicitud;
    const solicitud: Solicitud = {
      id: l.linea_uuid,
      equipoId: l.articulo_uuid,
      solicitante: l.usuario_nombre,
      correo: l.usuario_correo,
      departamento: l.departamento ?? "",
      motivo: l.motivo ?? "",
      fechaSolicitud: l.fecha_solicitud,
      fechaNecesaria: l.fecha_necesaria,
      fechaEntrega: l.fecha_entrega ?? undefined,
      fechaDevolucionPrevista: l.fecha_devolucion_prevista ?? undefined,
      fechaDevolucionReal: l.fecha_devolucion_real ?? undefined,
      estado: (l.estado_nombre as EstadoSolicitud) || "pendiente",
      entregadoA: undefined,
      observaciones: l.notas_adicionales ?? undefined,
      referencia: l.referencia,
      creadoEn: ahora,
      actualizadoEn: ahora,
    };
    return {
      solicitud,
      equipo: undefined,
      agenciaId: undefined,
      agenciaUuid: l.agencia_uuid,
      agenciaNombre:
        this.agenciaScope.agencias().find((a) => a.uuid === l.agencia_uuid)
          ?.nombre ??
        this.agenciaScope.agencias().find((a) => a.uuid === l.agencia_uuid)
          ?.codigo ??
        "Agencia",
      solicitudUuid: l.solicitud_uuid,
      articuloCodigo: l.articulo_codigo,
      articuloNumeroSerie: l.articulo_numero_serie ?? undefined,
      articuloNombre: l.articulo_nombre,
      fechaDevolucionPrevistaGuardada: l.fecha_devolucion_prevista ?? undefined,
      fechaDevolucionEfectiva: l.fecha_devolucion_efectiva ?? undefined,
      diasProrroga: l.dias_prorroga ?? 0,
      diasPrestamo: l.dias_prestamo ?? 0,
      fechaExtensionSolicitada: l.fecha_extension_solicitada ?? undefined,
      motivoExtension: l.motivo_extension ?? undefined,
      motivoDevolucion: l.motivo_devolucion ?? undefined,
      comentariosDevolucion: l.comentarios_devolucion ?? undefined,
      tipoAsignacion: l.tipo_asignacion ?? 'por_tiempo',
      // Las dos referencias valen. La de LINEA es la canonica: una linea
      // existe siempre, la custodia solo cuando el equipo lo tiene un
      // integrante. Mirando solo la de custodia, las renovaciones del lider
      // llegaban a bodega disfrazadas de solicitud normal.
      esRenovacion: !!(l.reemplaza_linea_uuid || l.reemplaza_asignacion_uuid),
      renuevaArticuloCodigo: l.renueva_articulo_codigo?.trim() || undefined,
      renuevaArticuloNombre: l.renueva_articulo_nombre?.trim() || undefined,
      renuevaPersonaNombre: l.renueva_persona_nombre?.trim() || undefined,
      destinoEquipoReemplazado: l.destino_equipo_reemplazado ?? undefined,
      reasignarAPersonaNombre: l.reasignar_a_persona_nombre?.trim() || undefined,
      personaNombre: l.persona_nombre?.trim() || undefined,
      // Quién lo tiene HOY. Tras un traspaso deja de coincidir con
      // personaNombre —que es para quién se pidió y no cambia nunca—, y bodega
      // necesita lo primero: decide sobre el equipo que está en la calle.
      poseedorNombre: l.poseedor_nombre?.trim() || undefined,
      esAccesorioKit: Boolean(l.es_accesorio_kit),
      kitPadreNumeroSerie: l.kit_padre_numero_serie?.trim() || undefined,
      imagenesDevolucion: (l.imagenes_devolucion ?? [])
        .map((u) => (u.startsWith("/") ? u : `/${u}`))
        .filter(Boolean),
    };
  }

  private readonly trendByStat: Record<
    ResumenCard,
    Record<ChartPeriod, number[]>
  > = {
    activas: {
      "1year": [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
      "6month": [1, 1, 1, 1, 1, 1, 1],
      "3month": [1, 1, 1, 1],
      "1month": [1, 1, 1, 1],
    },
    por_vencer: {
      "1year": [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
      "6month": [1, 1, 1, 1, 1, 1, 1],
      "3month": [1, 1, 1, 1],
      "1month": [1, 1, 1, 1],
    },
    vencidas: {
      "1year": [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
      "6month": [1, 1, 1, 1, 1, 1, 1],
      "3month": [1, 1, 1, 1],
      "1month": [1, 1, 1, 1],
    },
    devueltas: {
      "1year": [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
      "6month": [1, 1, 1, 1, 1, 1, 1],
      "3month": [1, 1, 1, 1],
      "1month": [1, 1, 1, 1],
    },
  };

  /** El mismo criterio que la campana y que el filtro «pendientes». Contaba
   *  solo `pendiente`, y por eso el carril y la campana daban dos números
   *  distintos sobre lo mismo. Ver `cola-bodega.utils.ts`. */
  readonly totalPendientes = computed(
    () =>
      this.lineasCola().filter((l) => esperaDecisionDeBodega(l.estado_nombre))
        .length,
  );

  readonly solicitudesPorAgenciaResumen = computed(() => {
    const lineas = this.lineasCola();
    const agencias = this.agenciaScope.agencias();
    if (agencias.length === 0) return [];

    return agencias.map((ag, index) => {
      const deAg = lineas.filter((l) => l.agencia_uuid === ag.uuid);
      const pendientes = deAg.filter(
        (l) => l.estado_nombre === "pendiente",
      ).length;
      const aprobadas = deAg.filter(
        (l) => l.estado_nombre === "aprobada",
      ).length;
      const logo = logoAgenciaSiConocida(ag.codigo);
      return {
        uuid: ag.uuid,
        label: ag.codigo || ag.nombre,
        nombre: ag.nombre,
        short: inicialesAgencia(ag.codigo, ag.nombre),
        logo,
        hasLogo: !!logo,
        tint: index % 6,
        pendientes,
        aprobadas,
        total: deAg.length,
      };
    });
  });

  readonly solicitudesRecibidasFiltradas = computed(
    (): FilaSolicitudRecibida[] => {
      // Solo API: nunca inventario.mock (María/Demo Atraso, etc.).
      let lista: FilaSolicitudRecibida[] = this.lineasCola().map((l) =>
        this.lineaApiAFila(l),
      );

      const agencia = this.filtroSolicitudAgencia();
      if (agencia !== "todas") {
        lista = lista.filter((f) => f.agenciaUuid === agencia);
      }

      const estado = this.filtroSolicitudEstado();
      if (estado === "pendientes") {
        lista = lista.filter((f) => esperaDecisionDeBodega(f.solicitud.estado));
      } else if (estado !== "todas") {
        lista = lista.filter((f) => f.solicitud.estado === estado);
      }

      const q = this.busqueda().trim().toLowerCase();
      if (q) {
        lista = lista.filter((f) => {
          const s = f.solicitud;
          const eq = f.equipo;
          return (
            s.solicitante.toLowerCase().includes(q) ||
            s.correo.toLowerCase().includes(q) ||
            (s.referencia ?? "").toLowerCase().includes(q) ||
            (eq?.codigo ?? "").toLowerCase().includes(q) ||
            (eq?.nombre ?? "").toLowerCase().includes(q) ||
            (f.articuloCodigo ?? "").toLowerCase().includes(q) ||
            (f.articuloNumeroSerie ?? "").toLowerCase().includes(q) ||
            (f.articuloNombre ?? "").toLowerCase().includes(q) ||
            (f.agenciaNombre ?? "").toLowerCase().includes(q) ||
            s.motivo.toLowerCase().includes(q)
          );
        });
      }

      return lista;
    },
  );

  readonly statsSolicitudes = computed(() => {
    const filas = this.solicitudesRecibidasFiltradas();
    const pendientes = filas.filter(
      (f) => f.solicitud.estado === "pendiente",
    ).length;
    const aprobadas = filas.filter(
      (f) => f.solicitud.estado === "aprobada",
    ).length;
    return { total: filas.length, pendientes, aprobadas };
  });

  readonly equiposAsignados = computed(() => {
    // Vista derivada de la cola API (no del seed local de InventarioService).
    return this.lineasCola()
      .filter((l) =>
        ["entregada", "devolucion_solicitada", "extension_solicitada"].includes(
          l.estado_nombre,
        ),
      )
      .map((l) => ({
        id: l.articulo_uuid,
        codigo: l.articulo_codigo,
        nombre: l.articulo_nombre,
        categoria: "otro" as const,
        agencia: "andes" as const,
        marca: "",
        modelo: "",
        numeroSerie: "",
        estado: "no_disponible" as const,
        ubicacion: "",
        asignadoA: l.usuario_nombre,
        fechaEntrega: l.fecha_entrega ?? undefined,
        fechaDevolucionPrevista:
          l.fecha_devolucion_efectiva ??
          l.fecha_devolucion_prevista ??
          undefined,
        creadoEn: l.fecha_solicitud,
        actualizadoEn: l.fecha_solicitud,
      }));
  });

  readonly stats = computed(() => {
    const api = this.resumenApi();
    if (api) return this.statsDesdeResumenApi(api);
    return {
      activas: 0,
      porVencer: 0,
      vencidas: 0,
      devueltas: 0,
      pctPorVencer: 0,
      pctVencidas: 0,
      pctDevueltas: 0,
    };
  });

  readonly statsAgencia = computed(() => {
    const api = this.resumenApi();
    if (api) return this.statsDesdeResumenApi(api);
    // Sin fallback al mock: evita flash de números inventados antes del token/API.
    return {
      activas: 0,
      porVencer: 0,
      vencidas: 0,
      devueltas: 0,
      pctPorVencer: 0,
      pctVencidas: 0,
      pctDevueltas: 0,
    };
  });

  private statsDesdeResumenApi(r: ResumenSolicitudesApi) {
    const activas = r.activas;
    const porVencer = r.por_vencer;
    const vencidas = r.vencidas;
    const devueltas = r.devueltas;
    const pct = (n: number) => (activas ? Math.round((n / activas) * 100) : 0);
    return {
      activas,
      porVencer,
      vencidas,
      devueltas,
      pctPorVencer: pct(porVencer),
      pctVencidas: pct(vencidas),
      pctDevueltas: devueltas
        ? Math.min(
            100,
            Math.round((devueltas / Math.max(activas + devueltas, 1)) * 100),
          )
        : 0,
    };
  }

  readonly estadisticasMovimiento = computed((): EstadisticaMovimiento[] => {
    const s = this.statsAgencia();
    return [
      {
        id: "por_vencer",
        label: "Por vencer",
        value: s.porVencer,
        pct: s.pctPorVencer,
      },
      {
        id: "vencidas",
        label: "Vencidas",
        value: s.vencidas,
        pct: s.pctVencidas,
      },
      {
        id: "devueltas",
        label: "Devueltas",
        value: s.devueltas,
        pct: s.pctDevueltas,
      },
    ];
  });

  readonly resumenCards = computed((): ResumenCardData[] => {
    const s = this.statsAgencia();
    return [
      {
        id: "activas",
        label: "Entregas activas",
        value: s.activas,
        sub: "equipos en circulación",
        pct: null,
        detalle: "Préstamos vigentes en la vista actual de movimientos.",
      },
      {
        id: "por_vencer",
        label: "Por vencer",
        value: s.porVencer,
        sub: "devolución en 7 días",
        pct: s.pctPorVencer,
        detalle:
          "Equipos cuya devolución prevista vence en los próximos 7 días.",
      },
      {
        id: "vencidas",
        label: "Vencidas",
        value: s.vencidas,
        sub: "requieren gestión",
        pct: s.pctVencidas,
        detalle:
          "Préstamos fuera de plazo que requieren seguimiento de bodega.",
      },
      {
        id: "devueltas",
        label: "Devueltas",
        value: s.devueltas,
        sub: "completadas",
        pct: s.pctDevueltas,
        detalle: "Solicitudes con devolución confirmada en el historial.",
      },
    ];
  });

  /** Cifras del cajón, adaptadas al dominio de movimientos. */
  metricasResumen(card: ResumenCard): ResumenMetrica[] {
    const s = this.statsAgencia();
    switch (card) {
      case "activas":
        return [
          { label: "Por vencer", value: String(s.porVencer) },
          { label: "Vencidas", value: String(s.vencidas) },
          { label: "Devueltas", value: String(s.devueltas) },
        ];
      case "por_vencer":
        return [
          { label: "% de activas", value: `${s.pctPorVencer}%` },
          { label: "Activas", value: String(s.activas) },
          { label: "Vencidas", value: String(s.vencidas) },
        ];
      case "vencidas":
        return [
          { label: "% de activas", value: `${s.pctVencidas}%` },
          { label: "Activas", value: String(s.activas) },
          { label: "Por vencer", value: String(s.porVencer) },
        ];
      case "devueltas":
        return [
          { label: "Ratio", value: `${s.pctDevueltas}%` },
          { label: "Activas", value: String(s.activas) },
          { label: "Vencidas", value: String(s.vencidas) },
        ];
    }
  }

  labelAmbitoResumen(): string {
    const tenant = this.agenciaScope.agenciaSeleccionada()?.nombre;
    if (tenant) return tenant;
    if (this.resumenCargando()) return "Cargando…";
    return "Agencia actual";
  }

  readonly chartSeries = computed((): ChartSeriesView<ResumenCard>[] => {
    const period = this.chartPeriod();
    const s = this.statsAgencia();

    const defs = [
      {
        id: "activas" as ResumenCard,
        label: "Activas",
        value: s.activas,
        color: "#4f8bff",
        data: scaleTrendToValue(this.trendByStat.activas[period], s.activas),
        hint: "En circulación",
        strokeWidth: 2.25,
        showArea: true,
      },
      {
        id: "por_vencer" as ResumenCard,
        label: "Por vencer",
        value: s.porVencer,
        color: "#f59e0b",
        data: scaleTrendToValue(
          this.trendByStat.por_vencer[period],
          s.porVencer,
        ),
        hint: "Próximos 7 días",
        strokeWidth: 1.85,
        showArea: false,
      },
      {
        id: "vencidas" as ResumenCard,
        label: "Vencidas",
        value: s.vencidas,
        color: "#ef4444",
        data: scaleTrendToValue(this.trendByStat.vencidas[period], s.vencidas),
        hint: "Fuera de plazo",
        strokeWidth: 1.85,
        showArea: false,
      },
      {
        id: "devueltas" as ResumenCard,
        label: "Devueltas",
        value: s.devueltas,
        color: "#059669",
        data: scaleTrendToValue(
          this.trendByStat.devueltas[period],
          s.devueltas,
        ),
        hint: "Completadas",
        strokeWidth: 1.85,
        showArea: false,
      },
    ];

    return buildChartSeriesGeometries(defs, 320, 96);
  });

  readonly chartViewport = computed(() => {
    const first = this.chartSeries()[0];
    return { w: first?.w ?? 320, h: first?.h ?? 96 };
  });

  readonly chartLayers = computed(() => {
    const order: ResumenCard[] = [
      "devueltas",
      "vencidas",
      "por_vencer",
      "activas",
    ];
    const series = this.chartSeries();
    return order
      .map((id) => series.find((s) => s.id === id))
      .filter((s): s is ChartSeriesView<ResumenCard> => !!s);
  });

  readonly chartHoveredSeries = computed(() => {
    const id = this.chartHover();
    if (!id) return null;
    return this.chartSeries().find((s) => s.id === id) ?? null;
  });

  readonly porAgencia = computed((): AgenciaMovimientos[] => {
    const agencias = this.agenciaScope.agencias();
    const lineas = this.lineasCola();
    const activas = new Set([
      "entregada",
      "devolucion_solicitada",
      "extension_solicitada",
    ]);

    const counts = agencias.map((ag) => {
      const deAgencia = lineas.filter(
        (l) => l.agencia_uuid === ag.uuid && activas.has(l.estado_nombre),
      );
      let porVencer = 0;
      for (const l of deAgencia) {
        const fecha =
          l.fecha_devolucion_efectiva ?? l.fecha_devolucion_prevista ?? undefined;
        const dias = this.diasRestantes(fecha ?? undefined);
        if (dias !== null && dias >= 0 && dias <= 7) porVencer++;
      }
      return {
        id: ag.uuid,
        label: ag.codigo || ag.nombre,
        count: deAgencia.length,
        porVencer,
      };
    });

    if (counts.length === 0) return [];

    const max = Math.max(...counts.map((c) => c.count), 1);
    const maxCount = Math.max(...counts.map((c) => c.count));
    return counts.map((c) => ({
      ...c,
      pct: Math.round((c.count / max) * 100),
      highlight: c.count === maxCount && c.count > 0,
    }));
  });

  readonly resumenAgencias = computed(() => {
    const lineas = this.lineasCola().filter((l) =>
      ["entregada", "devolucion_solicitada", "extension_solicitada"].includes(
        l.estado_nombre,
      ),
    );
    return {
      total: lineas.length,
      porVencer: lineas.filter((l) => {
        const fecha =
          l.fecha_devolucion_efectiva ?? l.fecha_devolucion_prevista ?? undefined;
        const dias = this.diasRestantes(fecha ?? undefined);
        return dias !== null && dias >= 0 && dias <= 7;
      }).length,
      vencidas: lineas.filter((l) => {
        const fecha =
          l.fecha_devolucion_efectiva ?? l.fecha_devolucion_prevista ?? undefined;
        const dias = this.diasRestantes(fecha ?? undefined);
        return dias !== null && dias < 0;
      }).length,
      agenciasActivas: this.porAgencia().filter((a) => a.count > 0).length,
    };
  });

  readonly flujoActivo = computed(() => {
    const defs = [
      {
        key: "pendiente",
        label: "Pendiente",
        color: "var(--ui-status-slate)",
      },
      { key: "aprobada", label: "Aprobada", color: "var(--ui-blue-700)" },
      {
        key: "entregada",
        label: "Entregada",
        color: "var(--ui-status-success)",
      },
      {
        key: "devolucion_solicitada",
        label: "Devolución pedida",
        color: "var(--ui-status-warning, #d97706)",
      },
      {
        key: "extension_solicitada",
        label: "Prórroga pedida",
        color: "var(--ui-status-warning, #d97706)",
      },
      { key: "devuelta", label: "Devuelta", color: "var(--ui-blue-300)" },
    ] as const;

    const lineas = this.lineasCola();
    return defs.map((d) => ({
      ...d,
      count: lineas.filter((l) => l.estado_nombre === d.key).length,
    }));
  });

  readonly movimientosRecientes = computed((): MovimientoRecienteView[] =>
    this.movimientosRecientesApi().map(mapearMovimientoReciente),
  );

  /** Listado predictivo del buscador (equipos, movimientos, agencias). */
  readonly sugerenciasBusqueda = computed((): SugerenciaBusquedaMov[] => {
    const q = this.busqueda().trim().toLowerCase();
    if (q.length < 1) return [];

    const sugerencias: SugerenciaBusquedaMov[] = [];
    const lineas = this.lineasCola();
    const vistosEquipo = new Set<string>();

    for (const l of lineas) {
      if (sugerencias.filter((s) => s.tipo === "equipo").length >= 4) break;
      const codigo = (l.articulo_codigo ?? "").toLowerCase();
      const serie = (l.articulo_numero_serie ?? "").toLowerCase();
      const nombre = (l.articulo_nombre ?? "").toLowerCase();
      if (!codigo && !nombre && !serie) continue;
      if (vistosEquipo.has(codigo || l.articulo_uuid)) continue;
      const hit = codigo.includes(q) || serie.includes(q) || nombre.includes(q);
      if (!hit) continue;
      vistosEquipo.add(codigo || l.articulo_uuid);
      sugerencias.push({
        id: `eq-${l.articulo_uuid}`,
        tipo: "equipo",
        titulo: tituloArticuloSolicitud(
          l.articulo_nombre,
          l.articulo_numero_serie,
        ),
        subtitulo: `${l.usuario_nombre} · ${capitalizarEstado(l.estado_nombre)}`,
        equipoCodigo: l.articulo_codigo,
        lineaId: l.linea_uuid,
      });
    }

    for (const l of lineas) {
      if (sugerencias.filter((s) => s.tipo === "movimiento").length >= 4) break;
      const hit =
        (l.referencia ?? "").toLowerCase().includes(q) ||
        (l.articulo_codigo ?? "").toLowerCase().includes(q) ||
        (l.articulo_numero_serie ?? "").toLowerCase().includes(q) ||
        (l.articulo_nombre ?? "").toLowerCase().includes(q) ||
        (l.usuario_nombre ?? "").toLowerCase().includes(q) ||
        (l.usuario_correo ?? "").toLowerCase().includes(q) ||
        (l.estado_nombre ?? "").toLowerCase().includes(q) ||
        (l.motivo ?? "").toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `mv-${l.linea_uuid}`,
        tipo: "movimiento",
        titulo:
          l.referencia ||
          tituloArticuloSolicitud(l.articulo_nombre, l.articulo_numero_serie),
        subtitulo: `${l.usuario_nombre} · ${capitalizarEstado(l.estado_nombre)}`,
        lineaId: l.linea_uuid,
      });
    }

    for (const m of this.movimientosRecientes()) {
      if (sugerencias.filter((s) => s.tipo === "movimiento").length >= 6) break;
      if (sugerencias.some((s) => s.lineaId === m.id)) continue;
      const hit =
        m.referencia.toLowerCase().includes(q) ||
        m.articuloCodigo.toLowerCase().includes(q) ||
        m.articuloNumeroSerie.toLowerCase().includes(q) ||
        m.articuloNombre.toLowerCase().includes(q) ||
        m.usuarioNombre.toLowerCase().includes(q) ||
        m.estadoNombre.toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `mr-${m.id}`,
        tipo: "movimiento",
        titulo: m.referencia || m.titulo,
        subtitulo: `${m.articuloNumeroSerie} · ${m.usuarioNombre} · ${capitalizarEstado(m.estadoNombre)}`,
        lineaId: m.id,
      });
    }

    for (const ag of this.railAgenciasApi()) {
      if (sugerencias.filter((s) => s.tipo === "agencia").length >= 2) break;
      const hit =
        ag.label.toLowerCase().includes(q) ||
        (ag.shortLabel ?? "").toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `ag-${ag.uuid}`,
        tipo: "agencia",
        titulo: ag.label,
        subtitulo: ag.shortLabel?.trim() || "Archivo de agencia",
        agenciaUuid: ag.uuid,
      });
    }

    return sugerencias.slice(0, 8);
  });

  onBusquedaInput(value: string): void {
    this.busqueda.set(value);
    this.sugerenciasAbiertas.set(value.trim().length > 0);
  }

  onBusquedaFocus(): void {
    if (this.busqueda().trim().length > 0) {
      this.sugerenciasAbiertas.set(true);
    }
  }

  @HostListener("document:click", ["$event"])
  onDocumentClickBusqueda(event: MouseEvent): void {
    const target = event.target as HTMLElement | null;
    if (!target?.closest(".inv-toolbar__search")) {
      this.sugerenciasAbiertas.set(false);
    }
  }

  labelTipoSugerencia(tipo: TipoSugerenciaMov): string {
    if (tipo === "equipo") return "Equipo";
    if (tipo === "movimiento") return "Movimiento";
    return "Agencia";
  }

  seleccionarSugerencia(s: SugerenciaBusquedaMov): void {
    this.sugerenciasAbiertas.set(false);

    if (s.tipo === "agencia" && s.agenciaUuid) {
      this.abrirArchivoAgencia(s.agenciaUuid);
      return;
    }

    if (s.tipo === "equipo") {
      this.vistaPanel.set("solicitudes");
      this.vistaAgenciaUuid.set(null);
      this.filtroSolicitudAgencia.set("todas");
      this.filtroSolicitudEstado.set("todas");
      this.busqueda.set(s.equipoCodigo ?? "");
      if (s.lineaId) {
        this.lineaPendienteTeleport = s.lineaId;
        this.intentarResaltarLinea(s.lineaId);
      }
      return;
    }

    if (s.tipo === "movimiento" && s.lineaId) {
      this.vistaPanel.set("solicitudes");
      this.vistaAgenciaUuid.set(null);
      this.filtroSolicitudAgencia.set("todas");
      this.filtroSolicitudEstado.set("todas");
      this.busqueda.set("");
      this.lineaPendienteTeleport = s.lineaId;
      this.intentarResaltarLinea(s.lineaId);
    }
  }

  /** Vista previa cuando la card está cerrada (como las barras de agencia). */
  readonly movimientosPeek = computed(() =>
    this.movimientosRecientes().slice(0, 2),
  );

  estaMovimientoExpandido(id: string): boolean {
    return this.movimientoExpandidoId() === id;
  }

  toggleMovimientoDetalle(id: string, event?: Event): void {
    event?.stopPropagation();
    event?.preventDefault();
    const abrir = this.movimientoExpandidoId() !== id;
    this.movimientoExpandidoId.set(abrir ? id : null);
    if (abrir) {
      queueMicrotask(() => {
        requestAnimationFrame(() => {
          document.getElementById(`mov-reciente-item-${id}`)?.scrollIntoView({
            block: "nearest",
            inline: "nearest",
            behavior: "smooth",
          });
        });
      });
    }
  }

  detalleMovimiento(m: MovimientoRecienteView): string {
    return detalleMovimientoReciente(m);
  }

  labelEstadoMovimiento(estado: string): string {
    if (estado === "devolucion_solicitada") return "Devolución solicitada";
    if (estado === "extension_solicitada") return "Prórroga solicitada";
    return this.labelEstadoSolicitud(estado) || capitalizarEstado(estado);
  }

  fechaMovimientoCorta(iso: string | null | undefined): string {
    return fechaMovimientoAbsoluta(iso);
  }

  /** Fecha+hora de archivo/detalle (dd/MM/yyyy HH:mm local). */
  fechaArchivoHora(iso: string | null | undefined): string {
    return formatFechaHoraDmY(iso);
  }

  /** Solo fecha de archivo/detalle (dd/MM/yyyy). */
  fechaArchivo(iso: string | null | undefined): string {
    return formatFechaDmY(iso);
  }

  /**
   * Evidencia fotográfica de devolución (solo URLs que el backend confirmó en disco).
   */
  urlsEvidenciaDevolucion(fila: FilaSolicitudRecibida | null | undefined): string[] {
    return fila?.imagenesDevolucion ?? [];
  }

  onEvidenciaError(event: Event): void {
    const el = event.target as HTMLImageElement | null;
    if (!el) return;
    el.style.display = "none";
    const wrap = el.closest("a");
    if (wrap instanceof HTMLElement) wrap.style.display = "none";
  }

  /** Abre Solicitudes y señala la línea del movimiento. */
  irAMovimientoReciente(m: MovimientoRecienteView, event?: Event): void {
    event?.stopPropagation();
    this.vistaPanel.set("solicitudes");
    this.filtroSolicitudEstado.set("todas");
    this.busqueda.set("");
    this.lineaPendienteTeleport = m.id;
    this.intentarResaltarLinea(m.id);
  }

  readonly agenciaActiva = computed(() => this.agenciaArchivoActiva());

  readonly tituloVistaLista = computed(() => {
    const panel = this.vistaPanel();
    if (panel === "dashboard") return "Movimientos";
    if (panel === "solicitudes") return "Solicitudes recibidas";
    const ag = this.agenciaArchivoActiva();
    return ag ? `Archivo · ${ag.label}` : "Archivo por agencia";
  });

  readonly equiposActivosFiltrados = computed(() => {
    let lista = [...this.equiposAsignados()].sort((a, b) =>
      (a.fechaDevolucionPrevista ?? "").localeCompare(
        b.fechaDevolucionPrevista ?? "",
      ),
    );

    const q = this.busqueda().trim().toLowerCase();

    if (q) {
      lista = lista.filter(
        (e) =>
          e.codigo.toLowerCase().includes(q) ||
          e.nombre.toLowerCase().includes(q) ||
          (e.asignadoA ?? "").toLowerCase().includes(q) ||
          e.marca.toLowerCase().includes(q) ||
          e.modelo.toLowerCase().includes(q),
      );
    }

    return lista;
  });

  readonly historialFiltrado = computed(() => {
    let lista: FilaHistorial[] = this.lineasCola()
      .filter(
        (l) =>
          l.estado_nombre === "devuelta" ||
          l.estado_nombre === "rechazada" ||
          (!!l.fecha_entrega && l.estado_nombre !== "entregada"),
      )
      .map((l) => {
        const fila = this.lineaApiAFila(l);
        return { solicitud: fila.solicitud, equipo: fila.equipo };
      })
      .sort((a, b) =>
        (b.solicitud.fechaEntrega ?? "").localeCompare(
          a.solicitud.fechaEntrega ?? "",
        ),
      );

    const q = this.busqueda().trim().toLowerCase();

    if (q) {
      lista = lista.filter((f) => {
        const eq = f.equipo;
        return (
          f.solicitud.solicitante.toLowerCase().includes(q) ||
          (f.solicitud.entregadoA ?? "").toLowerCase().includes(q) ||
          (eq?.codigo ?? "").toLowerCase().includes(q) ||
          (eq?.nombre ?? "").toLowerCase().includes(q)
        );
      });
    }

    return lista;
  });

  readonly totalAmountParts = totalAmountParts;

  setVistaPanel(vista: VistaPanel): void {
    this.vistaPanel.set(vista);
    if (vista === "solicitudes") {
      this.vistaAgenciaUuid.set(null);
      this.filtroSolicitudAgencia.set("todas");
      this.filtroSolicitudEstado.set("todas");
    }
    if (vista === "dashboard") {
      this.vistaAgenciaUuid.set(null);
      this.cerrarArchivoDetalle();
    }
  }

  /** Abre el archivo completo de una agencia (sidebar). */
  abrirArchivoAgencia(agenciaUuid: string): void {
    this.vistaPanel.set("agencia");
    this.vistaAgenciaUuid.set(agenciaUuid);
    this.archivoCiclo.set("todas");
    this.archivoPagina.set(1);
    this.cerrarArchivoDetalle();
    this.busqueda.set("");
  }

  setArchivoCiclo(ciclo: FiltroCicloArchivo): void {
    this.archivoCiclo.set(ciclo);
    this.archivoPagina.set(1);
    this.cerrarArchivoDetalle();
  }

  setArchivoPagina(pagina: number): void {
    const total = this.archivoTotalPaginas();
    const p = Math.max(1, Math.min(pagina, total));
    this.archivoPagina.set(p);
    this.cerrarArchivoDetalle();
  }

  toggleArchivoDetalle(lineaId: string): void {
    if (this.archivoDetalleId() === lineaId && this.archivoDrawerAbierto()) {
      this.cerrarArchivoDetalle();
      return;
    }
    this.archivoDetalleId.set(lineaId);
    this.abrirArchivoDrawer();
  }

  cerrarArchivoDetalle(): void {
    if (!this.archivoDrawerMontado() && !this.archivoDetalleId()) return;
    this.archivoDrawerAbierto.set(false);
    if (this.archivoDrawerCloseTimer)
      clearTimeout(this.archivoDrawerCloseTimer);
    this.archivoDrawerCloseTimer = setTimeout(() => {
      this.archivoDetalleId.set(null);
      this.archivoDrawerMontado.set(false);
      this.archivoDrawerCloseTimer = null;
    }, 380);
  }

  private abrirArchivoDrawer(): void {
    if (this.archivoDrawerCloseTimer) {
      clearTimeout(this.archivoDrawerCloseTimer);
      this.archivoDrawerCloseTimer = null;
    }
    this.archivoDrawerMontado.set(true);
    requestAnimationFrame(() => {
      requestAnimationFrame(() => this.archivoDrawerAbierto.set(true));
    });
  }

  cicloDeEstado(estado: string): FiltroCicloArchivo {
    if (estado === "pendiente" || estado === "aprobada") return "actuales";
    if (
      estado === "entregada" ||
      estado === "devolucion_solicitada" ||
      estado === "extension_solicitada"
    )
      return "en_curso";
    if (estado === "devuelta" || estado === "rechazada") return "cerradas";
    return "todas";
  }

  readonly agenciaArchivoActiva = computed(() => {
    const uuid = this.vistaAgenciaUuid();
    if (!uuid) return null;
    return this.railAgenciasApi().find((a) => a.uuid === uuid) ?? null;
  });

  readonly archivoFilas = computed((): FilaSolicitudRecibida[] => {
    const uuid = this.vistaAgenciaUuid();
    if (!uuid) return [];

    let lista = this.colaDesdeApi()
      ? this.lineasCola()
          .filter((l) => l.agencia_uuid === uuid)
          .map((l) => this.lineaApiAFila(l))
      : [];

    const ciclo = this.archivoCiclo();
    if (ciclo !== "todas") {
      lista = lista.filter(
        (f) => this.cicloDeEstado(f.solicitud.estado) === ciclo,
      );
    }

    const q = this.busqueda().trim().toLowerCase();
    if (q) {
      lista = lista.filter((f) => {
        const s = f.solicitud;
        return (
          s.solicitante.toLowerCase().includes(q) ||
          s.correo.toLowerCase().includes(q) ||
          (s.referencia ?? "").toLowerCase().includes(q) ||
          (f.articuloCodigo ?? "").toLowerCase().includes(q) ||
          (f.articuloNumeroSerie ?? "").toLowerCase().includes(q) ||
          (f.articuloNombre ?? "").toLowerCase().includes(q) ||
          s.motivo.toLowerCase().includes(q) ||
          s.estado.toLowerCase().includes(q)
        );
      });
    }

    return lista.sort(
      (a, b) =>
        new Date(b.solicitud.fechaSolicitud).getTime() -
        new Date(a.solicitud.fechaSolicitud).getTime(),
    );
  });

  readonly archivoResumen = computed(() => {
    const uuid = this.vistaAgenciaUuid();
    const base = this.colaDesdeApi()
      ? this.lineasCola().filter((l) => l.agencia_uuid === uuid)
      : [];
    return {
      total: base.length,
      actuales: base.filter(
        (l) => this.cicloDeEstado(l.estado_nombre) === "actuales",
      ).length,
      enCurso: base.filter(
        (l) => this.cicloDeEstado(l.estado_nombre) === "en_curso",
      ).length,
      cerradas: base.filter(
        (l) => this.cicloDeEstado(l.estado_nombre) === "cerradas",
      ).length,
    };
  });

  readonly archivoTotalPaginas = computed(() =>
    Math.max(1, Math.ceil(this.archivoFilas().length / ARCHIVO_PAGE_SIZE)),
  );

  readonly archivoFilasPagina = computed(() => {
    const page = this.archivoPagina();
    const start = (page - 1) * ARCHIVO_PAGE_SIZE;
    return this.archivoFilas().slice(start, start + ARCHIVO_PAGE_SIZE);
  });

  readonly archivoDetalleFila = computed(() => {
    const id = this.archivoDetalleId();
    if (!id) return null;
    return this.archivoFilas().find((f) => f.solicitud.id === id) ?? null;
  });

  setFiltroSolicitudAgencia(agencia: "todas" | string): void {
    this.filtroSolicitudAgencia.set(agencia);
  }

  setFiltroSolicitudEstado(estado: FiltroSolicitudEstado): void {
    this.filtroSolicitudEstado.set(estado);
  }

  referenciaSolicitud(s: Solicitud): string {
    return s.referencia ?? `#${s.id}`;
  }

  aprobarSolicitud(id: string): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (fila?.solicitudUuid) {
      this.accionLineaId.set(id);
      this.solicitudApi.aprobarLinea(fila.solicitudUuid, id).subscribe({
        next: () => {
          this.accionLineaId.set(null);
          this.cargarColaApi();
        },
        error: (err) => {
          this.accionLineaId.set(null);
          this.colaError.set(
            err?.error?.detail || "No se pudo aprobar la línea.",
          );
        },
      });
      return;
    }
    this.colaError.set("No se encontró el UUID de solicitud para aprobar.");
  }

  rechazarSolicitud(id: string): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (fila?.solicitudUuid) {
      this.accionLineaId.set(id);
      this.solicitudApi.rechazarLinea(fila.solicitudUuid, id).subscribe({
        next: () => {
          this.accionLineaId.set(null);
          this.cargarColaApi();
        },
        error: (err) => {
          this.accionLineaId.set(null);
          this.colaError.set(
            err?.error?.detail ||
              "No se pudo rechazar. ¿Existe el estado «No disponible» en el catálogo?",
          );
        },
      });
      return;
    }
    this.colaError.set("No se encontró el UUID de solicitud para rechazar.");
  }

  entregarSolicitudApi(id: string, fechaDevolucionPrevista: string | null): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (!fila?.solicitudUuid) return;
    this.accionLineaId.set(id);
    this.solicitudApi
      .entregarLinea(fila.solicitudUuid, id, {
        fecha_devolucion_prevista: fechaDevolucionPrevista,
      })
      .subscribe({
        next: () => {
          this.accionLineaId.set(null);
          this.cargarColaApi();
        },
        error: (err) => {
          this.accionLineaId.set(null);
          this.colaError.set(
            err?.error?.detail || "No se pudo registrar la entrega.",
          );
        },
      });
  }

  /** Bodega confirma la recepción física: cierra el préstamo y libera el artículo. */
  confirmarDevolucion(id: string): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (!fila?.solicitudUuid) return;
    this.accionLineaId.set(id);
    this.solicitudApi
      .confirmarDevolucionLinea(fila.solicitudUuid, id)
      .subscribe({
        next: () => {
          this.accionLineaId.set(null);
          this.cargarColaApi();
        },
        error: (err) => {
          this.accionLineaId.set(null);
          this.colaError.set(
            err?.error?.detail || "No se pudo confirmar la recepción.",
          );
        },
      });
  }

  /** Bodega rechaza la devolución (no llegó): la línea vuelve a entregada / En uso. */
  rechazarDevolucion(id: string): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (!fila?.solicitudUuid) return;
    this.accionLineaId.set(id);
    this.solicitudApi
      .rechazarDevolucionLinea(fila.solicitudUuid, id)
      .subscribe({
        next: () => {
          this.accionLineaId.set(null);
          this.cargarColaApi();
        },
        error: (err) => {
          this.accionLineaId.set(null);
          this.colaError.set(
            err?.error?.detail || "No se pudo rechazar la devolución.",
          );
        },
      });
  }

  confirmarProrroga(id: string): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (!fila?.solicitudUuid) return;
    this.accionLineaId.set(id);
    this.solicitudApi.confirmarProrrogaLinea(fila.solicitudUuid, id).subscribe({
      next: () => {
        this.accionLineaId.set(null);
        this.cargarColaApi();
      },
      error: (err) => {
        this.accionLineaId.set(null);
        this.colaError.set(
          err?.error?.detail || "No se pudo aprobar la prórroga.",
        );
      },
    });
  }

  rechazarProrroga(id: string): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (!fila?.solicitudUuid) return;
    this.accionLineaId.set(id);
    this.solicitudApi.rechazarProrrogaLinea(fila.solicitudUuid, id).subscribe({
      next: () => {
        this.accionLineaId.set(null);
        this.cargarColaApi();
      },
      error: (err) => {
        this.accionLineaId.set(null);
        this.colaError.set(
          err?.error?.detail || "No se pudo rechazar la prórroga.",
        );
      },
    });
  }

  /**
   * Entrega física al líder.
   *
   * Por tiempo: usa fecha_necesaria como devolución prevista.
   * Permanente: va sin fecha — el backend rechaza la entrega si se manda una,
   * porque una asignación sin plazo con fecha calcularía un vencimiento falso.
   */
  entregarConFechaDefault(id: string): void {
    const fila = this.solicitudesRecibidasFiltradas().find(
      (f) => f.solicitud.id === id,
    );
    if (fila?.tipoAsignacion === "permanente") {
      this.entregarSolicitudApi(id, null);
      return;
    }
    const fecha =
      fila?.solicitud.fechaNecesaria?.slice(0, 10) ||
      new Date().toISOString().slice(0, 10);
    this.entregarSolicitudApi(id, fecha);
  }

  private estadosFiltroReporte(): string[] | null {
    const estado = this.filtroSolicitudEstado();
    if (estado === "todas") return null;
    // La MISMA lista que pinta la pantalla: si se separan, el PDF dice algo
    // distinto de la vista de la que salió.
    if (estado === "pendientes") return [...ESTADOS_PENDIENTES_DE_BODEGA];
    return [estado];
  }

  descargandoPdf(key?: string | null): boolean {
    const actual = this.descargaPdfKey();
    if (!actual) return false;
    return key ? actual === key : true;
  }

  private notificarDescargaOk(mensaje: string): void {
    void Swal.fire({
      toast: true,
      icon: "success",
      title: mensaje,
      position: "top-end",
      timer: 2600,
      showConfirmButton: false,
      timerProgressBar: true,
    });
  }

  private notificarDescargaError(mensaje: string): void {
    void Swal.fire({
      toast: true,
      icon: "error",
      title: mensaje,
      position: "top-end",
      timer: 3600,
      showConfirmButton: false,
      timerProgressBar: true,
    });
  }

  private descargarReporteApi(opts: {
    agenciaUuid?: string | null;
    scopeLabel: string;
    key: string;
  }): void {
    if (this.descargaPdfKey()) return;
    this.descargaPdfKey.set(opts.key);
    this.solicitudApi
      .descargarReporte({
        agenciaUuid: opts.agenciaUuid,
        estados: this.estadosFiltroReporte(),
      })
      .subscribe({
        next: (blob) => {
          descargarBlobComoArchivo(
            blob,
            nombreArchivoReporteMovimientos(opts.scopeLabel),
          );
          this.descargaPdfKey.set(null);
          this.notificarDescargaOk("Reporte descargado.");
        },
        error: (err) => {
          this.descargaPdfKey.set(null);
          void mensajeErrorDescargaBlob(
            err,
            "No fue posible descargar el reporte.",
          ).then((msg) => this.notificarDescargaError(msg));
        },
      });
  }

  descargarDocumentoSolicitudes(): void {
    const agencia = this.filtroSolicitudAgencia();
    if (agencia === "todas") {
      this.descargarReporteApi({
        scopeLabel: "todas",
        key: "reporte",
      });
      return;
    }
    const label =
      this.solicitudesPorAgenciaResumen().find((a) => a.uuid === agencia)
        ?.label ?? agencia;
    this.descargarReporteApi({
      agenciaUuid: agencia,
      scopeLabel: label,
      key: `reporte:${agencia}`,
    });
  }

  descargarDocumentoAgencia(agenciaUuid: string): void {
    const label =
      this.solicitudesPorAgenciaResumen().find((a) => a.uuid === agenciaUuid)
        ?.label ?? agenciaUuid;
    this.descargarReporteApi({
      agenciaUuid,
      scopeLabel: label,
      key: `reporte:${agenciaUuid}`,
    });
  }

  descargarDocumentoSolicitud(fila: FilaSolicitudRecibida): void {
    const uuid = fila.solicitudUuid?.trim();
    if (!uuid) {
      this.notificarDescargaError(
        "No se puede generar el documento: falta el UUID de la solicitud.",
      );
      return;
    }
    if (this.descargaPdfKey()) return;

    const key = `solicitud:${uuid}`;
    this.descargaPdfKey.set(key);
    this.solicitudApi.descargarDocumento(uuid).subscribe({
      next: (blob) => {
        descargarBlobComoArchivo(
          blob,
          nombreArchivoDocumentoSolicitud(fila.solicitud.referencia ?? uuid),
        );
        this.descargaPdfKey.set(null);
        this.notificarDescargaOk("Documento descargado.");
      },
      error: (err) => {
        this.descargaPdfKey.set(null);
        void mensajeErrorDescargaBlob(
          err,
          "No fue posible descargar el documento.",
        ).then((msg) => this.notificarDescargaError(msg));
      },
    });
  }

  setVistaTabla(v: VistaTabla): void {
    this.vistaTabla.set(v);
  }

  setChartPeriod(period: ChartPeriod): void {
    this.chartPeriod.set(period);
  }

  setChartHover(id: ResumenCard): void {
    this.chartHover.set(id);
  }

  clearChartHover(): void {
    this.chartHover.set(null);
  }

  toggleDetalleAgencias(): void {
    const abrir = !this.detalleAgenciasAbierto();
    this.detalleAgenciasAbierto.set(abrir);
    if (abrir) {
      this.seguirScrollAlExpandir(
        () => this.entregasAgenciaCardRef()?.nativeElement ?? null,
      );
    } else {
      this.cancelExpandScroll();
    }
  }

  toggleDetalleMovimientos(): void {
    const abrir = !this.detalleMovimientosAbierto();
    this.detalleMovimientosAbierto.set(abrir);
    if (!abrir) {
      this.movimientoExpandidoId.set(null);
      this.cancelExpandScroll();
      return;
    }
    this.seguirScrollAlExpandir(
      () => this.movimientosRecientesCardRef()?.nativeElement ?? null,
    );
  }

  /** Sigue el crecimiento del cajón en `.inv-shell__main` (como Inventario). */
  private seguirScrollAlExpandir(getCard: () => HTMLElement | null): void {
    this.cancelExpandScroll();
    const card = getCard();
    if (!card) return;

    const scroller =
      (card.closest(".inv-shell__main") as HTMLElement | null) ??
      this.findScrollParent(card);
    if (!scroller) return;

    const padding = 24;
    const started = performance.now();
    const durationMs = 480;

    const tick = (now: number) => {
      const el = getCard();
      if (!el) {
        this.expandScrollRaf = null;
        return;
      }

      const overflowBottom =
        el.getBoundingClientRect().bottom -
        (scroller.getBoundingClientRect().bottom - padding);

      if (overflowBottom > 0.5) {
        scroller.scrollTop += overflowBottom;
      }

      if (now - started < durationMs) {
        this.expandScrollRaf = requestAnimationFrame(tick);
      } else {
        this.expandScrollRaf = null;
      }
    };

    this.expandScrollRaf = requestAnimationFrame(tick);
  }

  private cancelExpandScroll(): void {
    if (this.expandScrollRaf != null) {
      cancelAnimationFrame(this.expandScrollRaf);
      this.expandScrollRaf = null;
    }
  }

  private findScrollParent(el: HTMLElement): HTMLElement | null {
    let node: HTMLElement | null = el.parentElement;
    while (node && node !== document.body) {
      const { overflowY } = getComputedStyle(node);
      if (
        (overflowY === "auto" ||
          overflowY === "scroll" ||
          overflowY === "overlay") &&
        node.scrollHeight > node.clientHeight + 1
      ) {
        return node;
      }
      node = node.parentElement;
    }
    return null;
  }

  /** Resumen corto del encabezado (como entregas por agencia). */
  readonly resumenMovimientosRecientes = computed(() => {
    const items = this.movimientosRecientes();
    return {
      total: items.length,
      ultimo: items[0]?.tiempo ?? "—",
    };
  });

  stackIndex(card: ResumenCard): number {
    const active = this.resumenOrden.indexOf(this.resumenActivo());
    const current = this.resumenOrden.indexOf(card);
    return (
      (current - active + this.resumenOrden.length) % this.resumenOrden.length
    );
  }

  alClickearResumen(card: ResumenCard): void {
    if (this.resumenActivo() === card) {
      const idx = this.resumenOrden.indexOf(card);
      this.resumenActivo.set(
        this.resumenOrden[(idx + 1) % this.resumenOrden.length],
      );
    } else {
      this.resumenActivo.set(card);
    }
    this.resumenDrawerAbierto.set(false);
  }

  toggleResumenDrawer(event: Event, card: ResumenCard): void {
    event.stopPropagation();
    event.preventDefault();
    if (this.resumenActivo() !== card) {
      this.resumenActivo.set(card);
      this.resumenDrawerAbierto.set(true);
      return;
    }
    this.resumenDrawerAbierto.update((v) => !v);
  }

  resumenDrawerVisible(card: ResumenCard): boolean {
    return this.resumenActivo() === card && this.resumenDrawerAbierto();
  }

  chartTooltipLeftPct(series: ChartSeriesView<ResumenCard>): number {
    return (series.last.x / series.w) * 100;
  }

  chartTooltipTopPct(series: ChartSeriesView<ResumenCard>): number {
    const top = (series.last.y / series.h) * 100;
    return Math.min(84, Math.max(16, top));
  }

  chartTooltipSide(series: ChartSeriesView<ResumenCard>): "left" | "right" {
    return this.chartTooltipLeftPct(series) > 62 ? "left" : "right";
  }

  chartDotTopPct(series: ChartSeriesView<ResumenCard>): number {
    return (series.last.y / series.h) * 100;
  }

  railAgenciaActiva(agenciaUuid: string): boolean {
    return (
      this.vistaPanel() === "agencia" && this.vistaAgenciaUuid() === agenciaUuid
    );
  }

  labelEstadoSolicitud(estado: string, diasProrroga = 0): string {
    if (estado === "devolucion_solicitada") return "Devolución solicitada";
    if (estado === "extension_solicitada") return "Prórroga solicitada";
    if (estado === "entregada" && diasProrroga > 0) return "Plazo extendido";
    return ESTADOS_SOLICITUD.find((e) => e.value === estado)?.label ?? estado;
  }

  /** Clase visual del badge: plazo extendido reusa estilo propio sin estado BD. */
  tipoBadgeSolicitud(estado: string, diasProrroga = 0): string {
    if (estado === "entregada" && diasProrroga > 0) return "plazo_extendido";
    return estado;
  }

  /** Nombre corto de a quién está / se asignó el equipo (chip junto al estado). */
  nombreAsignadoFila(fila: FilaSolicitudRecibida): string | null {
    const poseedor = fila.poseedorNombre?.trim();
    if (poseedor) return poseedor;
    const persona = fila.personaNombre?.trim();
    return persona || null;
  }

  labelCicloArchivo(ciclo: FiltroCicloArchivo): string {
    if (ciclo === "actuales") return "Actuales";
    if (ciclo === "en_curso") return "En curso";
    if (ciclo === "cerradas") return "Cerradas";
    return "Todas";
  }

  badgeEquipo(equipo: Equipo): { tipo: string; label: string } {
    if (equipo.estado === "reservado") {
      return { tipo: "reservado", label: "Reservado" };
    }
    if (equipo.estado === "en_mantenimiento") {
      return { tipo: "en_mantenimiento", label: "Mantención" };
    }
    return { tipo: "en_uso", label: "En uso" };
  }

  tituloArticulo(fila: FilaSolicitudRecibida): string {
    if (fila.articuloNombre) {
      return tituloArticuloSolicitud(
        fila.articuloNombre,
        fila.articuloNumeroSerie,
      );
    }
    if (fila.equipo) {
      return this.nombreEquipoCompleto(fila.equipo);
    }
    return "Equipo no encontrado";
  }

  /** Fecha que cuenta para vencimiento (con prórroga si hubo). */
  fechaVigenteDevolucion(fila: FilaSolicitudRecibida): string | undefined {
    return (
      fila.fechaDevolucionEfectiva ??
      fila.fechaDevolucionPrevistaGuardada ??
      fila.solicitud.fechaDevolucionPrevista ??
      undefined
    );
  }

  muestraDosFechasDevolucion(fila: FilaSolicitudRecibida): boolean {
    const original =
      fila.fechaDevolucionPrevistaGuardada ??
      fila.solicitud.fechaDevolucionPrevista;
    const vigente = this.fechaVigenteDevolucion(fila);
    return !!original && !!vigente && original !== vigente;
  }

  nombreEquipoCompleto(equipo: Equipo): string {
    return `${equipo.marca} ${equipo.modelo}`.trim() || equipo.nombre;
  }

  /** Iniciales para avatar de solicitante en cards. */
  inicialesPersona(nombre: string | undefined): string {
    const parts = (nombre ?? "")
      .trim()
      .split(/\s+/)
      .filter(Boolean);
    if (parts.length === 0) return "?";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }

  diasRestantes(fecha?: string): number | null {
    if (!fecha) return null;
    const diff =
      new Date(fecha + "T00:00:00").getTime() - new Date().setHours(0, 0, 0, 0);
    return Math.ceil(diff / (1000 * 60 * 60 * 24));
  }

  etiquetaDevolucion(fecha?: string): { text: string; danger: boolean } | null {
    const dias = this.diasRestantes(fecha);
    if (dias === null) return null;
    if (dias < 0) return { text: "Vencida", danger: true };
    if (dias === 0) return { text: "Hoy", danger: false };
    return { text: `${dias} días`, danger: dias <= 7 };
  }

  filaAlerta(fecha?: string): boolean {
    const dias = this.diasRestantes(fecha);
    return dias !== null && dias <= 7;
  }

  cerrarSesion(): void {
    this.auth.logoutAndRedirect(this.router);
  }
}
