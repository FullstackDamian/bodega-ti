import {
  Component,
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
import { FormsModule } from "@angular/forms";
import { takeUntilDestroyed } from "@angular/core/rxjs-interop";
import { ActivatedRoute, Router, RouterLink } from "@angular/router";
import { forkJoin, of } from "rxjs";
import { catchError, map } from "rxjs/operators";
import Swal from "sweetalert2";
import { InventarioService } from "../../core/services/inventario.service";
import { AuthSessionService } from "../../core/services/auth-session.service";
import { AgenciaScopeService } from "../../core/services/agencia-scope.service";
import { CategoriaApiService } from "../../core/services/categoria-api.service";
import { ArticuloApiService } from "../../core/services/articulo-api.service";
import { EstadoCatalogoService } from "../../core/services/estado-catalogo.service";
import { SolicitudApiService } from "../../core/services/solicitud-api.service";
import {
  MobileNavIcon,
  MobileShellService,
} from "../../core/services/mobile-shell.service";
import { EstadoSolicitud } from "../../core/models/solicitud.model";
import { StatusBadgeComponent } from "../../shared/components/status-badge/status-badge.component";
import {
  logoAgencia,
  normalizarAgenciaId,
} from "../../core/models/agencia.model";
import { AgenciaApi } from "../../core/models/usuario-admin.model";
import { Articulo, articuloDesdeBusqueda } from "../../core/models/articulo.model";
import { ArticuloFormContext } from "../../core/models/articulo-form-context.model";
import { Bodega } from "../../core/models/bodega.model";
import { BodegaApiService } from "../../core/services/bodega-api.service";
import { ArticuloFormModalComponent } from "../../shared/components/articulo-form-modal/articulo-form-modal.component";
import { ArticuloDetalleDrawerComponent } from "../../shared/components/articulo-detalle-drawer/articulo-detalle-drawer.component";
import { UiSelectComponent } from "../../shared/components/ui-select/ui-select.component";
import {
  descargarBlobComoArchivo,
  mensajeErrorDescargaBlob,
  nombreArchivoInventarioAgencia,
} from "../../shared/utils/download-blob.utils";
import { UiSelectOption } from "../../shared/components/ui-select/ui-select.model";
import { Categoria, Subcategoria } from "../../core/models/categoria.model";
import { Estado } from "../../core/models/estado.model";
import { codigoDeEstado } from "../../core/utils/catalogo.utils";
import { BadgeEstadoView } from "../../core/utils/estado-colores.utils";
import { MovimientoRecienteApi } from "../../core/models/movimiento-reciente.model";
import { formatFechaDmY } from "../../shared/utils/movimiento-reciente.utils";

type ChartPeriod = "1year" | "6month" | "3month" | "1month";
type VistaPanel = "dashboard" | "lista" | string;
type TipoSugerencia = "equipo" | "movimiento" | "agencia";

interface SugerenciaBusqueda {
  id: string;
  tipo: TipoSugerencia;
  titulo: string;
  subtitulo: string;
  articulo?: Articulo;
  movimiento?: MovimientoReciente;
  agenciaUuid?: string;
}

interface RailCategoria {
  /** Slug solo para iconos del template (@switch); label viene de la API sin modificar. */
  id: string;
  categoriaUuid: string;
  label: string;
  ariaLabel: string;
}

interface CategoriaContexto {
  uuid: string;
  nombre: string;
}
type ResumenCard =
  | "total"
  | "disponibles"
  | "reservado"
  | "en_uso"
  | "mantencion"
  | "chatarra"
  | "no_disponible";

interface ResumenCardData {
  id: ResumenCard;
  label: string;
  value: number;
  sub: string;
  pct: number | null;
  /** Texto corto para el cajón móvil (archivador). */
  detalle: string;
}

interface ResumenMetrica {
  label: string;
  value: string;
}

interface EstadisticaEstado {
  id: string;
  label: string;
  value: number;
  pct: number;
}

interface BadgeEquipo extends BadgeEstadoView {}

interface MovimientoReciente {
  id: string;
  solicitudUuid: string;
  referencia: string;
  articuloCodigo: string;
  articuloNombre: string;
  usuarioNombre: string;
  estadoNombre: string;
  fechaMovimiento: string;
  titulo: string;
  subtitulo: string;
  tiempo: string;
  monto: string;
  positivo: boolean;
  icono: "entrega" | "devolucion" | "solicitud";
}

interface ConteoAgencia {
  count: number;
  disponibles: number;
  reservado: number;
  enUso: number;
  mantencion: number;
  chatarra: number;
  noDisponible: number;
}

interface AgenciaExistencias {
  id: string;
  label: string;
  count: number;
  disponibles: number;
  pct: number;
  highlight: boolean;
  selected: boolean;
}

interface ChartPoint {
  x: number;
  y: number;
  v: number;
}

interface ChartSeriesView {
  id: ResumenCard;
  label: string;
  value: number;
  color: string;
  hint: string;
  strokeWidth: number;
  showArea: boolean;
  line: string;
  area: string;
  points: ChartPoint[];
  last: ChartPoint;
  w: number;
  h: number;
}

@Component({
  selector: "app-inventario",
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    StatusBadgeComponent,
    ArticuloFormModalComponent,
    ArticuloDetalleDrawerComponent,
    UiSelectComponent,
  ],
  templateUrl: "./inventario.component.html",
  styleUrl: "./inventario.component.scss",
})
export class InventarioComponent implements OnInit, OnDestroy {
  private readonly inventario = inject(InventarioService);
  private readonly auth = inject(AuthSessionService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly categoriaApi = inject(CategoriaApiService);
  private readonly agenciaScope = inject(AgenciaScopeService);
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly bodegaApi = inject(BodegaApiService);
  private readonly solicitudApi = inject(SolicitudApiService);
  private readonly mobileShell = inject(MobileShellService);
  private readonly estadoCatalogo = inject(EstadoCatalogoService);

  private static readonly FILTRO_DRAWER_MS = 380;

  filtroEstadoUuid = signal<string | "todos">("todos");
  filtroSubcategoriaUuid = signal<string>("todas");
  /** Filtros aplicados (vista v_articulo_busqueda). */
  filtroMarca = signal("");
  filtroBodegaUuid = signal("");
  filtroCategoriaBusquedaUuid = signal("");
  filtroSubcategoriaBusquedaUuid = signal("");
  filtroEstadoBusquedaUuid = signal("");

  /** Borrador del drawer de filtros (antes de Aplicar). */
  draftFiltroMarca = signal("");
  draftFiltroBodegaUuid = signal("");
  draftFiltroCategoriaUuid = signal("");
  draftFiltroSubcategoriaUuid = signal("");
  draftFiltroEstadoUuid = signal("");

  mostrarFiltroDrawer = signal(false);
  filtroDrawerVisible = false;
  filtroDrawerOpen = false;
  private filtroDrawerClosing = false;
  private filtroDrawerTimer: ReturnType<typeof setTimeout> | null = null;

  readonly bodegasAgencia = signal<Bodega[]>([]);
  busqueda = signal("");
  sugerenciasAbiertas = signal(false);
  articuloResaltadoId = signal<string | null>(null);
  chartPeriod = signal<ChartPeriod>("6month");
  vistaPanel = signal<VistaPanel>("dashboard");
  resumenActivo = signal<ResumenCard>("total");
  /** Cajón del archivador móvil: una card a la vez. */
  resumenDrawerAbierto = signal(false);
  mostrarFormularioArticulo = signal(false);
  detalleAgenciasAbierto = signal(false);
  chartHover = signal<ResumenCard | null>(null);

  /** Refs del mosaic inferior (solo dashboard). */
  private readonly agenciasCardRef =
    viewChild<ElementRef<HTMLElement>>("agenciasCard");
  private readonly existenciasCardRef =
    viewChild<ElementRef<HTMLElement>>("existenciasCard");
  /** Alto border-box de la card de agencias → Existencias cerrada lo copia (sin tocar la promo). */
  readonly existenciasAlturaCerradaPx = signal<number | null>(null);
  /** Alto del gráfico al abrir, para no saltar al pasar de flex a altura fija. */
  readonly existenciasBarsHPx = signal<number | null>(null);

  /** Altura aplicada solo mientras el detalle está cerrado. */
  readonly existenciasAlturaStylePx = computed(() =>
    this.detalleAgenciasAbierto() ? null : this.existenciasAlturaCerradaPx(),
  );

  private clearHighlightTimer: ReturnType<typeof setTimeout> | null = null;
  private scrollExistenciasRaf: number | null = null;

  readonly railCategorias = signal<RailCategoria[]>([]);
  readonly categoriasAgencia = signal<Categoria[]>([]);
  readonly categoriaContexto = signal<CategoriaContexto | null>(null);
  readonly subcategoriasAgencia = signal<Subcategoria[]>([]);
  readonly articulos = signal<Articulo[]>([]);
  /** Fila de accesorio cuyo kit está desplegado. */
  readonly kitExpandidoUuid = signal<string | null>(null);
  private readonly padresKitCache = signal<Record<string, Articulo>>({});
  readonly estadosDisponibles = signal<Estado[]>([]);
  readonly articuloEditando = signal<Articulo | null>(null);
  readonly mostrarDetalleArticulo = signal(false);
  readonly articuloDetalle = signal<Articulo | null>(null);
  readonly articuloMenu = signal<Articulo | null>(null);
  readonly menuFilaPos = signal({ top: 0, left: 0 });
  /** Conteos por agencia (uuid) para barras del dashboard; fuente única de verdad. */
  readonly conteosPorAgencia = signal<ReadonlyMap<string, ConteoAgencia>>(
    new Map(),
  );
  readonly movimientosRecientesApi = signal<MovimientoRecienteApi[]>([]);
  /** True mientras se cargan artículos (stats chart + mis resúmenes + barras). */
  readonly existenciasCargando = signal(true);

  private agenciaUuidAlAbrirModal: string | null = null;
  private ultimaAgenciaDashboard: string | null = null;
  /** Deep-link desde QR / ficha: `?articulo=` (+ opcional `?agencia=`). */
  private articuloDeepLinkPendiente: string | null = null;

  constructor() {
    // Solo reacciona al tenant / listado de agencias. Las escrituras van en
    // untracked para no re-disparar el effect (evita el bucle de requests).
    effect(() => {
      const agenciaUuid =
        this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
      const agencias = this.agenciaScope.agencias();
      if (!agenciaUuid) {
        // Sesión lista pero sin agencia: no dejar el UI atenuado para siempre.
        if (this.auth.session()) {
          untracked(() => this.existenciasCargando.set(false));
        }
        return;
      }

      untracked(() =>
        this.sincronizarDashboardPorAgencia(agenciaUuid, agencias),
      );
    });

    // Iguala Existencias (cerrada) al alto de agencias sin modificar esa card.
    effect((onCleanup) => {
      const agenciasEl = this.agenciasCardRef()?.nativeElement;
      if (!agenciasEl || typeof ResizeObserver === "undefined") {
        this.existenciasAlturaCerradaPx.set(null);
        return;
      }

      const sync = () => {
        const h = Math.round(agenciasEl.getBoundingClientRect().height);
        if (h > 0) this.existenciasAlturaCerradaPx.set(h);
      };

      const ro = new ResizeObserver(() => sync());
      ro.observe(agenciasEl);
      sync();
      onCleanup(() => ro.disconnect());
    });

    // Redirección parametrizada del drawer: la vista destino viaja en la URL
    // (?vista=dashboard|equipos|...). El nonce `nav` garantiza re-emisión.
    // También atiende deep-link de equipo (?articulo=&agencia=) desde la ficha QR.
    this.route.queryParamMap
      .pipe(takeUntilDestroyed())
      .subscribe((params) => {
        const articuloUuid = params.get("articulo")?.trim() ?? "";
        const agenciaUuid = params.get("agencia")?.trim() ?? "";
        if (articuloUuid) {
          this.programarDeepLinkArticulo(articuloUuid, agenciaUuid || null);
        }

        const vista = params.get("vista");
        if (!vista) return;
        if (vista === "dashboard") {
          this.vistaPanel.set("dashboard");
          this.categoriaContexto.set(null);
          this.filtroSubcategoriaUuid.set("todas");
          return;
        }
        this.setVistaPanel(vista);
      });

    effect(() => {
      const vista = this.vistaPanel();
      const cats = this.railCategorias();

      const viewTitle =
        vista === "dashboard"
          ? "Panel"
          : (cats.find((c) => c.id === vista)?.label ?? "Inventario");

      this.mobileShell.setContext({
        sectionKey: "inventario",
        viewTitle,
        sectionTitle: "Inventario",
        items: [
          {
            id: "dashboard",
            label: "Panel",
            icon: "panel",
            active: vista === "dashboard",
            run: () => {
              this.vistaPanel.set("dashboard");
              this.categoriaContexto.set(null);
              this.filtroSubcategoriaUuid.set("todas");
            },
          },
          ...cats.map((cat) => ({
            id: cat.id,
            label: cat.label,
            icon: railSlugToMobileIcon(cat.id),
            active: vista === cat.id,
            run: () => this.setVistaPanel(cat.id),
          })),
        ],
        fab: this.canCrearArticulo()
          ? {
              ariaLabel: "Nuevo artículo",
              run: () => this.abrirNuevoArticulo(),
            }
          : null,
      });
    });
  }

  private sincronizarDashboardPorAgencia(
    agenciaUuid: string,
    agencias: AgenciaApi[],
  ): void {
    const cambioTenant = this.ultimaAgenciaDashboard !== agenciaUuid;

    if (cambioTenant) {
      this.ultimaAgenciaDashboard = agenciaUuid;
      this.articulos.set([]);
      this.existenciasCargando.set(true);
      this.cargarCatalogosPorAgencia(agenciaUuid);
      this.cargarArticulos(agenciaUuid);
      this.cargarEstados();
      this.cargarMovimientosRecientes(agenciaUuid);

      if (
        this.mostrarFormularioArticulo() &&
        this.agenciaUuidAlAbrirModal !== null &&
        agenciaUuid !== this.agenciaUuidAlAbrirModal
      ) {
        this.cerrarFormularioArticulo();
      }
    }

    // Conteos de otras agencias: solo pide las que faltan en caché.
    if (agencias.length > 1) {
      this.cargarConteosOtrasAgencias(agenciaUuid, agencias);
    }
  }

  readonly contextoFormularioArticulo = computed(
    (): ArticuloFormContext | null => {
      const agenciaUuid = this.agenciaScope.selectedAgenciaUuid();
      const agencia = this.agenciaScope.agenciaSeleccionada();
      if (!agenciaUuid || !agencia) return null;

      const ctx: ArticuloFormContext = {
        agenciaUuid,
        agenciaNombre: agencia.nombre,
      };

      if (this.articuloEditando()) {
        ctx.categoriasDisponibles = this.categoriasAgencia();
        return ctx;
      }

      const catCtx = this.categoriaContexto();
      if (catCtx) {
        ctx.categoriaUuid = catCtx.uuid;
        ctx.categoriaNombre = catCtx.nombre;
      } else {
        ctx.categoriasDisponibles = this.categoriasAgencia();
      }

      return ctx;
    },
  );

  readonly canCrearArticulo = computed(() => {
    const role = this.auth.backendRole();
    return role === "admin" || role === "bodeguero";
  });

  readonly generandoReporteInventario = signal(false);

  readonly nombreAgenciaTabla = computed(
    () => this.agenciaScope.agenciaSeleccionada()?.nombre ?? "—",
  );

  private readonly trendByStat: Record<
    ResumenCard,
    Record<ChartPeriod, number[]>
  > = {
    total: {
      "1year": [28, 30, 33, 35, 38, 40, 42, 44, 43, 45, 46, 47],
      "6month": [35, 38, 40, 42, 44, 45, 47],
      "3month": [42, 44, 45, 47],
      "1month": [45, 46, 46, 47],
    },
    disponibles: {
      "1year": [11, 12, 13, 14, 15, 16, 16, 17, 16, 17, 18, 18],
      "6month": [12, 13, 15, 16, 17, 17, 18],
      "3month": [15, 16, 17, 18],
      "1month": [17, 17, 18, 18],
    },
    reservado: {
      "1year": [1, 1, 2, 2, 2, 3, 3, 3, 2, 3, 3, 3],
      "6month": [2, 2, 2, 3, 3, 3, 3],
      "3month": [2, 3, 3, 3],
      "1month": [3, 3, 3, 3],
    },
    en_uso: {
      "1year": [8, 9, 10, 11, 12, 13, 13, 14, 14, 13, 14, 15],
      "6month": [9, 10, 11, 12, 13, 14, 15],
      "3month": [11, 12, 13, 14],
      "1month": [13, 13, 14, 15],
    },
    mantencion: {
      "1year": [1, 2, 2, 3, 3, 3, 4, 4, 3, 4, 4, 4],
      "6month": [2, 2, 3, 3, 3, 4, 4],
      "3month": [2, 3, 3, 4],
      "1month": [3, 3, 4, 4],
    },
    chatarra: {
      "1year": [0, 0, 1, 1, 1, 1, 1, 2, 1, 2, 2, 2],
      "6month": [1, 1, 1, 1, 2, 2, 2],
      "3month": [1, 1, 2, 2],
      "1month": [2, 2, 2, 2],
    },
    no_disponible: {
      "1year": [0, 1, 1, 1, 1, 1, 2, 2, 1, 2, 2, 2],
      "6month": [1, 1, 1, 2, 2, 2, 2],
      "3month": [1, 2, 2, 2],
      "1month": [2, 2, 2, 2],
    },
  };

  readonly tituloVistaLista = computed(() => {
    const vista = this.vistaPanel();
    if (vista === "dashboard") return "Inventario";
    if (vista === "lista") return "Resultados de búsqueda";
    const cat = this.railCategorias().find((c) => c.id === vista);
    return cat?.label ?? "Inventario";
  });

  readonly stats = computed(() => {
    const {
      total,
      disponibles,
      reservado,
      enUso,
      mantencion,
      chatarra,
      noDisponible,
    } = contarPorBucket(this.articulos());
    const pct = (n: number) => (total ? Math.round((n / total) * 100) : 0);
    return {
      total,
      disponibles,
      reservado,
      enUso,
      mantencion,
      chatarra,
      noDisponible,
      agencias: this.agenciaScope.agencias().length,
      pctDisponibles: pct(disponibles),
      pctReservado: pct(reservado),
      pctEnUso: pct(enUso),
      pctMantencion: pct(mantencion),
      pctChatarra: pct(chatarra),
      pctNoDisponible: pct(noDisponible),
    };
  });

  readonly estadisticasEstado = computed((): EstadisticaEstado[] => {
    const s = this.stats();
    return [
      {
        id: "disponibles",
        label: "Disponibles",
        value: s.disponibles,
        pct: s.pctDisponibles,
      },
      {
        id: "reservado",
        label: "Reservado",
        value: s.reservado,
        pct: s.pctReservado,
      },
      { id: "en_uso", label: "En uso", value: s.enUso, pct: s.pctEnUso },
      {
        id: "mantencion",
        label: "Mantención",
        value: s.mantencion,
        pct: s.pctMantencion,
      },
      {
        id: "chatarra",
        label: "Chatarra",
        value: s.chatarra,
        pct: s.pctChatarra,
      },
      {
        id: "no_disponible",
        label: "No disponible",
        value: s.noDisponible,
        pct: s.pctNoDisponible,
      },
    ];
  });

  readonly resumenCards = computed((): ResumenCardData[] => {
    const s = this.stats();
    return [
      {
        id: "total",
        label: "Inventario TI",
        value: s.total,
        sub: "equipos registrados",
        pct: null,
        detalle: "Vista general del inventario TI en la agencia seleccionada.",
      },
      {
        id: "disponibles",
        label: "Disponibles",
        value: s.disponibles,
        sub: "listos para entrega",
        pct: s.pctDisponibles,
        detalle: "Equipos listos para asignar en esta bodega.",
      },
      {
        id: "reservado",
        label: "Reservado",
        value: s.reservado,
        sub: "apartados en solicitud",
        pct: s.pctReservado,
        detalle: "Equipos reservados por una solicitud en curso.",
      },
      {
        id: "en_uso",
        label: "En uso",
        value: s.enUso,
        sub: "asignados a colaboradores",
        pct: s.pctEnUso,
        detalle: "Equipos entregados y en posesión del colaborador.",
      },
      {
        id: "mantencion",
        label: "Mantención",
        value: s.mantencion,
        sub: "en revisión o reparación",
        pct: s.pctMantencion,
        detalle: "Equipos en revisión o reparación temporal.",
      },
      {
        id: "chatarra",
        label: "Chatarra",
        value: s.chatarra,
        sub: "fuera de circulación",
        pct: s.pctChatarra,
        detalle: "Equipos dados de baja o sin valor de operación.",
      },
      {
        id: "no_disponible",
        label: "No disponible",
        value: s.noDisponible,
        sub: "temporalmente bloqueados",
        pct: s.pctNoDisponible,
        detalle: "Equipos no disponibles de forma temporal en la bodega.",
      },
    ];
  });

  /** Cifras clave del estado para el cajón (total incluye todos los estados). */
  metricasResumen(card: ResumenCard): ResumenMetrica[] {
    const s = this.stats();
    switch (card) {
      case "total":
        return [
          { label: "Disponibles", value: String(s.disponibles) },
          { label: "Reservado", value: String(s.reservado) },
          { label: "En uso", value: String(s.enUso) },
          { label: "Mantención", value: String(s.mantencion) },
          { label: "Chatarra", value: String(s.chatarra) },
          { label: "No disp.", value: String(s.noDisponible) },
        ];
      case "disponibles":
        return [
          { label: "Del total", value: `${s.pctDisponibles}%` },
          { label: "Reservado", value: String(s.reservado) },
          { label: "En uso", value: String(s.enUso) },
        ];
      case "reservado":
        return [
          { label: "Del total", value: `${s.pctReservado}%` },
          { label: "Disponibles", value: String(s.disponibles) },
          { label: "En uso", value: String(s.enUso) },
        ];
      case "en_uso":
        return [
          { label: "Del total", value: `${s.pctEnUso}%` },
          { label: "Disponibles", value: String(s.disponibles) },
          { label: "Reservado", value: String(s.reservado) },
        ];
      case "mantencion":
        return [
          { label: "Del total", value: `${s.pctMantencion}%` },
          { label: "Disponibles", value: String(s.disponibles) },
          { label: "En uso", value: String(s.enUso) },
        ];
      case "chatarra":
        return [
          { label: "Del total", value: `${s.pctChatarra}%` },
          { label: "No disp.", value: String(s.noDisponible) },
          { label: "Mantención", value: String(s.mantencion) },
        ];
      case "no_disponible":
        return [
          { label: "Del total", value: `${s.pctNoDisponible}%` },
          { label: "Chatarra", value: String(s.chatarra) },
          { label: "Mantención", value: String(s.mantencion) },
        ];
    }
  }

  readonly chartSeries = computed((): ChartSeriesView[] => {
    const period = this.chartPeriod();
    const s = this.stats();

    const defs = [
      {
        id: "total" as ResumenCard,
        label: "Total equipos",
        value: s.total,
        color: "#4f8bff",
        data: scaleTrendToValue(this.trendByStat.total[period], s.total),
        hint: "Este mes",
        strokeWidth: 2.25,
        showArea: true,
      },
      {
        id: "disponibles" as ResumenCard,
        label: "Disponibles",
        value: s.disponibles,
        color: "#059669",
        data: scaleTrendToValue(
          this.trendByStat.disponibles[period],
          s.disponibles,
        ),
        hint: "Listos para entrega",
        strokeWidth: 1.85,
        showArea: false,
      },
      {
        id: "reservado" as ResumenCard,
        label: "Reservado",
        value: s.reservado,
        color: "#f59e0b",
        data: scaleTrendToValue(
          this.trendByStat.reservado[period],
          s.reservado,
        ),
        hint: "Apartados en solicitud",
        strokeWidth: 1.85,
        showArea: false,
      },
      {
        id: "en_uso" as ResumenCard,
        label: "En uso",
        value: s.enUso,
        color: "#ef4444",
        data: scaleTrendToValue(this.trendByStat.en_uso[period], s.enUso),
        hint: "Asignados a colaboradores",
        strokeWidth: 1.85,
        showArea: false,
      },
      {
        id: "mantencion" as ResumenCard,
        label: "Mantención",
        value: s.mantencion,
        color: "#c9892a",
        data: scaleTrendToValue(
          this.trendByStat.mantencion[period],
          s.mantencion,
        ),
        hint: "En revisión o reparación",
        strokeWidth: 1.85,
        showArea: false,
      },
      {
        id: "chatarra" as ResumenCard,
        label: "Chatarra",
        value: s.chatarra,
        color: "#c026d3",
        data: scaleTrendToValue(this.trendByStat.chatarra[period], s.chatarra),
        hint: "Fuera de circulación",
        strokeWidth: 1.85,
        showArea: false,
      },
      {
        id: "no_disponible" as ResumenCard,
        label: "No disponible",
        value: s.noDisponible,
        color: "#6366f1",
        data: scaleTrendToValue(
          this.trendByStat.no_disponible[period],
          s.noDisponible,
        ),
        hint: "Temporalmente bloqueados",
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
      "no_disponible",
      "chatarra",
      "mantencion",
      "en_uso",
      "reservado",
      "disponibles",
      "total",
    ];
    const series = this.chartSeries();
    return order
      .map((id) => series.find((s) => s.id === id))
      .filter((s): s is ChartSeriesView => !!s);
  });

  readonly chartHoveredSeries = computed(() => {
    const id = this.chartHover();
    if (!id) return null;
    return this.chartSeries().find((s) => s.id === id) ?? null;
  });

  readonly flujoActivo = computed(() => {
    const solicitudes = this.inventario.solicitudes();
    const count = (estado: EstadoSolicitud) =>
      solicitudes.filter((s) => s.estado === estado).length;
    return [
      {
        key: "pendiente",
        label: "Pendiente",
        count: count("pendiente"),
        color: "var(--ui-status-slate)",
      },
      {
        key: "aprobada",
        label: "Aprobada",
        count: count("aprobada"),
        color: "var(--ui-blue-700)",
      },
      {
        key: "entregada",
        label: "Entregada",
        count: count("entregada"),
        color: "var(--ui-status-success)",
      },
      {
        key: "devuelta",
        label: "Devuelta",
        count: count("devuelta"),
        color: "var(--ui-blue-300)",
      },
    ];
  });

  readonly porAgencia = computed((): AgenciaExistencias[] => {
    const agencias = this.agenciaScope.agencias();
    const selected = this.agenciaScope.selectedAgenciaUuid();
    const conteos = this.conteosPorAgencia();

    const counts = agencias.map((ag) => {
      const c = conteos.get(ag.uuid) ?? conteoVacio();
      return {
        id: ag.uuid,
        label: labelAgenciaBarra(ag),
        count: c.count,
        disponibles: c.disponibles,
        selected: ag.uuid === selected,
      };
    });

    const max = Math.max(...counts.map((c) => c.count), 1);
    const maxCount = Math.max(...counts.map((c) => c.count));

    return counts.map((c) => {
      // Escala lineal pura respecto al máximo; 0 queda vacío; mínimo visual leve si hay stock.
      const pct =
        c.count <= 0 ? 0 : Math.max(5, Math.round((c.count / max) * 100));
      return {
        ...c,
        pct,
        highlight: c.count === maxCount && c.count > 0,
      };
    });
  });

  readonly resumenExistencias = computed(() => {
    const porAg = this.porAgencia();
    const agencias = this.agenciaScope.agencias();
    const conteos = this.conteosPorAgencia();

    let total = 0;
    let disponibles = 0;
    let reservado = 0;
    let enUso = 0;
    let mantencion = 0;
    let chatarra = 0;
    let noDisponible = 0;
    for (const ag of agencias) {
      const c = conteos.get(ag.uuid) ?? conteoVacio();
      total += c.count;
      disponibles += c.disponibles;
      reservado += c.reservado;
      enUso += c.enUso;
      mantencion += c.mantencion;
      chatarra += c.chatarra;
      noDisponible += c.noDisponible;
    }

    return {
      total,
      disponibles,
      reservado,
      enUso,
      mantencion,
      chatarra,
      noDisponible,
      agenciasActivas: porAg.filter((a) => a.count > 0).length,
      agenciasTotal: agencias.length,
    };
  });

  /** Agencias activas del catálogo API, con logo para la card de compromiso. */
  readonly agenciasActivasLista = computed(() =>
    this.agenciaScope.agencias().map((ag) => {
      const id = normalizarAgenciaId(
        ag.codigo?.toLowerCase() || ag.nombre.toLowerCase(),
      );
      return {
        uuid: ag.uuid,
        label: ag.nombre,
        logo: logoAgencia(id),
        selected: ag.uuid === this.agenciaScope.selectedAgenciaUuid(),
      };
    }),
  );

  readonly movimientosRecientes = computed((): MovimientoReciente[] =>
    this.movimientosRecientesApi().map(mapearMovimientoReciente),
  );

  readonly articulosFiltrados = computed(() => {
    let lista = [...this.articulos()];
    const filtroUuid = this.filtroEstadoUuid();
    const q = this.busqueda().trim().toLowerCase();

    if (filtroUuid !== "todos") {
      lista = lista.filter((a) => a.uuid_estado === filtroUuid);
    }

    const catCtx = this.categoriaContexto();
    if (
      catCtx &&
      this.vistaPanel() !== "dashboard" &&
      this.vistaPanel() !== "lista"
    ) {
      const subUuids = new Set(
        this.subcategoriasAgencia()
          .filter((s) => s.categoria_uuid === catCtx.uuid)
          .map((s) => s.uuid),
      );
      lista = lista.filter((a) => subUuids.has(a.subcategoria_uuid));

      const subFiltro = this.filtroSubcategoriaUuid();
      if (subFiltro !== "todas") {
        lista = lista.filter((a) => a.subcategoria_uuid === subFiltro);
      }
    }

    if (q) {
      lista = lista.filter(
        (a) =>
          a.codigo.toLowerCase().includes(q) ||
          a.nombre.toLowerCase().includes(q) ||
          (a.numero_serie ?? "").toLowerCase().includes(q) ||
          a.estado_nombre.toLowerCase().includes(q) ||
          (a.subcategoria_nombre ?? "").toLowerCase().includes(q) ||
          (a.asignado_a ?? "").toLowerCase().includes(q) ||
          // También por el líder: desde que «asignado_a» es el portador real,
          // buscar al líder ya no encontraría los equipos que él prestó a su
          // cuadrilla, y ésa es una búsqueda que bodega hace a diario.
          (a.lider_nombre ?? "").toLowerCase().includes(q) ||
          (a.marca ?? "").toLowerCase().includes(q) ||
          (a.modelo ?? "").toLowerCase().includes(q) ||
          (a.color ?? "").toLowerCase().includes(q) ||
          (a.kit_padre_nombre ?? "").toLowerCase().includes(q),
      );
    }

    return lista;
  });

  readonly filtroSubcategoriaOptions = computed((): UiSelectOption[] => {
    const cat = this.categoriaContexto();
    if (!cat) {
      return [{ value: "todas", label: "Todas" }];
    }
    const subs = this.subcategoriasAgencia().filter(
      (s) => s.categoria_uuid === cat.uuid,
    );
    return [
      { value: "todas", label: "Todas" },
      ...subs.map((s) => ({ value: s.uuid, label: s.nombre })),
    ];
  });

  readonly mostrarFiltroSubcategoria = computed(() => {
    const panel = this.vistaPanel();
    return (
      !!this.categoriaContexto() && panel !== "dashboard" && panel !== "lista"
    );
  });

  /** Categoría Bodega/Stands: columnas y ficha distintas al resto. */
  readonly esVistaBodega = computed(() => {
    const nombre = this.categoriaContexto()?.nombre ?? "";
    return categoriaNombreARailIconSlug(nombre) === "stands";
  });

  /** Listado predictivo del buscador (equipos, movimientos, agencias). */
  readonly sugerenciasBusqueda = computed((): SugerenciaBusqueda[] => {
    const q = this.busqueda().trim().toLowerCase();
    if (q.length < 1) return [];

    const sugerencias: SugerenciaBusqueda[] = [];

    for (const a of this.articulos()) {
      if (sugerencias.filter((s) => s.tipo === "equipo").length >= 4) break;
      const hit =
        a.codigo.toLowerCase().includes(q) ||
        a.nombre.toLowerCase().includes(q) ||
        (a.numero_serie ?? "").toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `eq-${a.uuid}`,
        tipo: "equipo",
        titulo: `${a.numero_serie || a.codigo} — ${a.nombre}`,
        subtitulo: a.estado_nombre,
        articulo: a,
      });
    }

    for (const m of this.movimientosRecientes()) {
      if (sugerencias.filter((s) => s.tipo === "movimiento").length >= 3) break;
      const hit =
        m.referencia.toLowerCase().includes(q) ||
        m.articuloCodigo.toLowerCase().includes(q) ||
        m.articuloNombre.toLowerCase().includes(q) ||
        m.usuarioNombre.toLowerCase().includes(q) ||
        m.estadoNombre.toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `mv-${m.id}`,
        tipo: "movimiento",
        titulo: m.referencia || m.titulo,
        subtitulo: `${m.articuloCodigo} · ${m.usuarioNombre} · ${capitalizarEstado(m.estadoNombre)}`,
        movimiento: m,
      });
    }

    if (this.puedeCambiarTenant()) {
      for (const ag of this.agenciaScope.agencias()) {
        if (sugerencias.filter((s) => s.tipo === "agencia").length >= 2) break;
        const hit =
          ag.nombre.toLowerCase().includes(q) ||
          (ag.codigo ?? "").toLowerCase().includes(q);
        if (!hit) continue;
        sugerencias.push({
          id: `ag-${ag.uuid}`,
          tipo: "agencia",
          titulo: ag.nombre,
          subtitulo: ag.codigo?.trim() || "Agencia",
          agenciaUuid: ag.uuid,
        });
      }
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
  onDocumentClick(event: MouseEvent): void {
    const target = event.target as HTMLElement | null;
    if (!target?.closest(".inv-toolbar__search")) {
      this.sugerenciasAbiertas.set(false);
    }
    if (!target?.closest(".inv-row-menu") && !target?.closest(".inv-table-menu--opts")) {
      this.cerrarMenuFila();
    }
  }

  @HostListener("window:scroll")
  @HostListener("window:resize")
  onViewportChange(): void {
    this.cerrarMenuFila();
  }

  seleccionarSugerencia(s: SugerenciaBusqueda): void {
    this.sugerenciasAbiertas.set(false);
    if (s.tipo === "movimiento" && s.movimiento) {
      this.irAMovimiento(s.movimiento);
      return;
    }
    if (s.tipo === "agencia" && s.agenciaUuid) {
      this.seleccionarTenant(s.agenciaUuid);
      this.busqueda.set("");
      return;
    }
    if (s.tipo === "equipo" && s.articulo) {
      this.irAEquipo(s.articulo);
    }
  }

  /** Abre listado de inventario, filtra y señala la fila con fade. */
  irAEquipo(art: Articulo): void {
    this.filtroEstadoUuid.set("todos");
    this.categoriaContexto.set(null);
    this.vistaPanel.set("lista");
    this.busqueda.set(art.numero_serie || art.codigo);
    this.resaltarArticulo(art.uuid);
  }

  private programarDeepLinkArticulo(
    articuloUuid: string,
    agenciaUuid: string | null,
  ): void {
    this.articuloDeepLinkPendiente = articuloUuid;
    if (
      agenciaUuid &&
      this.agenciaScope.selectedAgenciaUuid() !== agenciaUuid &&
      this.agenciaScope.mostrarSelector()
    ) {
      this.agenciaScope.setAgencia(agenciaUuid);
    }
    this.intentarAbrirArticuloDeepLink();
  }

  private intentarAbrirArticuloDeepLink(): void {
    const uuid = this.articuloDeepLinkPendiente;
    if (!uuid) return;

    const art = this.articulos().find((a) => a.uuid === uuid);
    if (!art) {
      // Catálogo aún no cargado o agencia distinta: pedir ficha y reintentar.
      if (this.existenciasCargando()) return;
      this.articuloApi.obtener(uuid).subscribe({
        next: (remoto) => {
          if (this.articuloDeepLinkPendiente !== uuid) return;
          if (
            this.agenciaScope.selectedAgenciaUuid() !== remoto.agencia_uuid &&
            (this.agenciaScope.mostrarSelector() ||
              this.auth.agenciaUuid() === remoto.agencia_uuid)
          ) {
            this.agenciaScope.setAgencia(remoto.agencia_uuid);
            // Esperar al listado de esa agencia.
            return;
          }
          this.articuloDeepLinkPendiente = null;
          this.limpiarQueryDeepLinkArticulo();
          this.irAEquipo(remoto);
        },
        error: () => {
          if (this.articuloDeepLinkPendiente === uuid) {
            this.articuloDeepLinkPendiente = null;
            this.limpiarQueryDeepLinkArticulo();
          }
        },
      });
      return;
    }

    this.articuloDeepLinkPendiente = null;
    this.limpiarQueryDeepLinkArticulo();
    this.irAEquipo(art);
  }

  private limpiarQueryDeepLinkArticulo(): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { articulo: null, agencia: null },
      queryParamsHandling: "merge",
      replaceUrl: true,
    });
  }

  private resaltarArticulo(articuloUuid: string): void {
    this.articuloResaltadoId.set(articuloUuid);
    if (this.clearHighlightTimer) clearTimeout(this.clearHighlightTimer);

    queueMicrotask(() => {
      requestAnimationFrame(() => {
        const el = document.getElementById(`inv-art-${articuloUuid}`);
        el?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });

    this.clearHighlightTimer = setTimeout(() => {
      this.articuloResaltadoId.set(null);
      this.clearHighlightTimer = null;
    }, 1950);
  }

  labelTipoSugerencia(tipo: TipoSugerencia): string {
    if (tipo === "equipo") return "Equipo";
    if (tipo === "movimiento") return "Movimiento";
    return "Agencia";
  }

  ngOnDestroy(): void {
    if (this.clearHighlightTimer) clearTimeout(this.clearHighlightTimer);
    if (this.filtroDrawerTimer) clearTimeout(this.filtroDrawerTimer);
    this.cancelScrollExistencias();
    this.mobileShell.clearContextIfOwner("inventario");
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

  /** Cualquier estado del resumen rota el mazo y destaca en el gráfico. */
  activarEstadistica(id: string): void {
    const card = id as ResumenCard;
    if (this.resumenOrden.includes(card)) {
      this.alClickearResumen(card);
    }
  }

  esEstadisticaActiva(id: string): boolean {
    return this.resumenActivo() === id;
  }

  setChartHoverEstadistica(id: string): void {
    if (this.resumenOrden.includes(id as ResumenCard)) {
      this.chartHover.set(id as ResumenCard);
    } else {
      this.chartHover.set(null);
    }
  }

  chartTooltipLeftPct(series: ChartSeriesView): number {
    return (series.last.x / series.w) * 100;
  }

  chartTooltipTopPct(series: ChartSeriesView): number {
    const top = (series.last.y / series.h) * 100;
    return Math.min(84, Math.max(16, top));
  }

  chartTooltipSide(series: ChartSeriesView): "left" | "right" {
    return this.chartTooltipLeftPct(series) > 62 ? "left" : "right";
  }

  chartDotTopPct(series: ChartSeriesView): number {
    return (series.last.y / series.h) * 100;
  }

  setVistaPanel(vista: VistaPanel): void {
    this.vistaPanel.set(vista);
    this.filtroSubcategoriaUuid.set("todas");
    if (vista === "dashboard") {
      this.categoriaContexto.set(null);
      return;
    }
    const cat = this.railCategorias().find((c) => c.id === vista);
    if (cat) {
      this.categoriaContexto.set({
        uuid: cat.categoriaUuid,
        nombre: cat.label,
      });
    }
  }

  activarResumen(card: ResumenCard): void {
    this.resumenActivo.set(card);
  }

  private readonly resumenOrden: ResumenCard[] = [
    "total",
    "disponibles",
    "reservado",
    "en_uso",
    "mantencion",
    "chatarra",
    "no_disponible",
  ];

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

  /** Flecha de la card frontal: abre/cierra el resumen estadístico. */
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

  /** Parte principal + último dígito (acento azul BodegaTI en el gráfico). */
  totalAmountParts(total: number): { prefix: string; accent: string } {
    const value = String(total);
    if (value.length <= 1) {
      return { prefix: "", accent: value };
    }
    return { prefix: value.slice(0, -1), accent: value.slice(-1) };
  }

  badgeArticulo(articulo: Articulo): BadgeEquipo {
    return this.estadoCatalogo.badgeInventario({
      estado_nombre: articulo.estado_nombre,
      estado_codigo: articulo.estado_codigo,
      uuid_estado: articulo.uuid_estado,
      estado_color: articulo.estado_color,
      estado_texto_color: articulo.estado_texto_color,
    });
  }

  badgeInicial(articulo: Articulo): BadgeEquipo | null {
    return this.estadoCatalogo.badgeInicial({
      estado_inicial_nombre: articulo.estado_inicial_nombre,
      uuid_estado_inicial_articulo: articulo.uuid_estado_inicial_articulo,
      estado_inicial_color: articulo.estado_inicial_color,
      estado_inicial_texto_color: articulo.estado_inicial_texto_color,
    });
  }

  esAccesorioKit(articulo: Articulo): boolean {
    return Boolean(articulo.kit_padre_uuid);
  }

  kitFilaAbierta(articulo: Articulo): boolean {
    return this.kitExpandidoUuid() === articulo.uuid;
  }

  toggleKitFila(articulo: Articulo, event: Event): void {
    event.stopPropagation();
    if (!articulo.kit_padre_uuid) return;
    if (this.kitExpandidoUuid() === articulo.uuid) {
      this.kitExpandidoUuid.set(null);
      return;
    }
    this.kitExpandidoUuid.set(articulo.uuid);
    this.asegurarPadreKit(articulo.kit_padre_uuid);
  }

  padreDelKit(articulo: Articulo): Articulo | null {
    const uuid = articulo.kit_padre_uuid;
    if (!uuid) return null;
    return (
      this.articulos().find((a) => a.uuid === uuid) ??
      this.padresKitCache()[uuid] ??
      null
    );
  }

  textoFichaVista(value: string | null | undefined): string {
    const text = (value ?? "").trim();
    if (!text || text.toLowerCase() === "no aplica") return "—";
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  private asegurarPadreKit(padreUuid: string): void {
    if (this.articulos().some((a) => a.uuid === padreUuid)) return;
    if (this.padresKitCache()[padreUuid]) return;
    this.articuloApi.obtener(padreUuid).subscribe({
      next: (padre) => {
        this.padresKitCache.update((m) => ({ ...m, [padreUuid]: padre }));
      },
      error: (err) => console.error("Error cargando equipo padre del kit:", err),
    });
  }

  nombreSubcategoria(articulo: Articulo): string {
    if (articulo.subcategoria_nombre?.trim()) {
      return articulo.subcategoria_nombre;
    }
    return (
      this.subcategoriasAgencia().find(
        (s) => s.uuid === articulo.subcategoria_uuid,
      )?.nombre ?? "—"
    );
  }

  nombreAsignado(articulo: Articulo): string {
    return articulo.asignado_a?.trim() || "—";
  }

  nombreAprobadoPor(articulo: Articulo): string {
    return articulo.aprobado_por?.trim() || "—";
  }

  fechaDevolucionArticulo(articulo: Articulo): string {
    // Un permanente no vence: su fecha es null a propósito. Mostrar «—» aquí
    // haría pensar que falta el dato, que es justo lo que ya se resolvió en
    // portal-equipo con este mismo texto.
    if (articulo.tipo_asignacion === "permanente") return "Sin plazo";
    return formatFechaDmY(articulo.fecha_devolucion_prevista);
  }

  setFiltroEstado(uuid: string | "todos"): void {
    this.filtroEstadoUuid.set(uuid);
  }

  toggleDetalleAgencias(): void {
    const abrir = !this.detalleAgenciasAbierto();

    if (abrir) {
      const bars = this.existenciasCardRef()?.nativeElement.querySelector(
        ".inv-bars",
      ) as HTMLElement | null;
      if (bars) {
        const h = Math.round(bars.getBoundingClientRect().height);
        if (h > 0) this.existenciasBarsHPx.set(h);
      }
      this.detalleAgenciasAbierto.set(true);
      this.scrollExistenciasAlDesplegar();
      return;
    }

    this.cancelScrollExistencias();
    this.detalleAgenciasAbierto.set(false);
  }

  /**
   * Sigue el crecimiento del cajón scrolleando `.inv-shell__main`
   * (scrollIntoView falla/compite con ese contenedor).
   */
  private scrollExistenciasAlDesplegar(): void {
    this.cancelScrollExistencias();

    const card = this.existenciasCardRef()?.nativeElement;
    if (!card) return;

    const scroller =
      (card.closest(".inv-shell__main") as HTMLElement | null) ??
      this.findScrollParent(card);
    if (!scroller) return;

    const padding = 24;
    const started = performance.now();
    const durationMs = 480;

    const tick = (now: number) => {
      if (!this.detalleAgenciasAbierto()) {
        this.scrollExistenciasRaf = null;
        return;
      }

      const overflowBottom =
        card.getBoundingClientRect().bottom -
        (scroller.getBoundingClientRect().bottom - padding);

      if (overflowBottom > 0.5) {
        scroller.scrollTop += overflowBottom;
      }

      if (now - started < durationMs) {
        this.scrollExistenciasRaf = requestAnimationFrame(tick);
      } else {
        this.scrollExistenciasRaf = null;
      }
    };

    this.scrollExistenciasRaf = requestAnimationFrame(tick);
  }

  private cancelScrollExistencias(): void {
    if (this.scrollExistenciasRaf != null) {
      cancelAnimationFrame(this.scrollExistenciasRaf);
      this.scrollExistenciasRaf = null;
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

  /** Solo admin puede cambiar tenant (mismo criterio que el selector del topbar). */
  puedeCambiarTenant(): boolean {
    return this.agenciaScope.mostrarSelector();
  }

  seleccionarTenant(agenciaUuid: string): void {
    if (!this.puedeCambiarTenant()) return;
    if (this.agenciaScope.selectedAgenciaUuid() === agenciaUuid) return;
    this.agenciaScope.setAgencia(agenciaUuid);
  }

  descargarReporteInventarioAgencia(): void {
    if (this.generandoReporteInventario()) return;
    if (!this.canCrearArticulo()) {
      void Swal.fire({
        toast: true,
        icon: "error",
        title: "No tienes permiso para descargar el inventario.",
        position: "top-end",
        timer: 3200,
        showConfirmButton: false,
      });
      return;
    }

    const agenciaUuid =
      this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
    if (!agenciaUuid) {
      void Swal.fire({
        toast: true,
        icon: "error",
        title: "Selecciona una agencia para generar el PDF.",
        position: "top-end",
        timer: 3200,
        showConfirmButton: false,
      });
      return;
    }

    const ag = this.agenciaScope.agenciaSeleccionada();
    const scopeLabel = ag?.codigo || ag?.nombre || "agencia";

    this.generandoReporteInventario.set(true);
    this.articuloApi.descargarReporteInventario(agenciaUuid).subscribe({
      next: (blob) => {
        descargarBlobComoArchivo(
          blob,
          nombreArchivoInventarioAgencia(scopeLabel),
        );
        this.generandoReporteInventario.set(false);
        void Swal.fire({
          toast: true,
          icon: "success",
          title: "Inventario descargado.",
          position: "top-end",
          timer: 2600,
          showConfirmButton: false,
          timerProgressBar: true,
        });
      },
      error: (err) => {
        this.generandoReporteInventario.set(false);
        void mensajeErrorDescargaBlob(
          err,
          "No fue posible descargar el inventario.",
        ).then((msg) =>
          Swal.fire({
            toast: true,
            icon: "error",
            title: msg,
            position: "top-end",
            timer: 3600,
            showConfirmButton: false,
            timerProgressBar: true,
          }),
        );
      },
    });
  }

  /** Teletransporta a Movimientos y señala la línea con efecto fade. */
  irAMovimiento(m: MovimientoReciente): void {
    const agenciaUuid = this.agenciaScope.selectedAgenciaUuid() ?? undefined;
    void this.router.navigate(["/admin/entregas"], {
      queryParams: {
        vista: "solicitudes",
        linea: m.id,
        ...(agenciaUuid ? { agencia: agenciaUuid } : {}),
      },
    });
  }

  labelEstadoMovimiento(estado: string): string {
    return capitalizarEstado(estado);
  }

  fechaMovimientoCorta(iso: string): string {
    const fecha = new Date(iso);
    if (Number.isNaN(fecha.getTime())) return "—";
    return fecha.toLocaleString("es-CL", {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  abrirNuevoArticulo(): void {
    this.articuloEditando.set(null);
    this.agenciaUuidAlAbrirModal = this.agenciaScope.selectedAgenciaUuid();
    this.mostrarFormularioArticulo.set(true);
  }

  abrirDetalleArticulo(articulo: Articulo): void {
    this.cerrarMenuFila();
    this.articuloDetalle.set(articulo);
    this.mostrarDetalleArticulo.set(true);
  }

  cerrarDetalleArticulo(): void {
    this.mostrarDetalleArticulo.set(false);
    this.articuloDetalle.set(null);
  }

  toggleMenuFila(event: MouseEvent, articulo: Articulo): void {
    event.stopPropagation();
    if (this.articuloMenu()?.uuid === articulo.uuid) {
      this.cerrarMenuFila();
      return;
    }
    const btn = event.currentTarget as HTMLElement;
    const rect = btn.getBoundingClientRect();
    const menuW = 11.25 * 16;
    this.menuFilaPos.set({
      top: rect.bottom + 6,
      left: Math.max(12, Math.min(rect.right - menuW, window.innerWidth - menuW - 12)),
    });
    this.articuloMenu.set(articulo);
  }

  cerrarMenuFila(): void {
    this.articuloMenu.set(null);
  }

  abrirEditarArticulo(articulo: Articulo): void {
    this.cerrarMenuFila();
    this.agenciaUuidAlAbrirModal = this.agenciaScope.selectedAgenciaUuid();
    this.articuloApi.obtener(articulo.uuid).subscribe({
      next: (full) => {
        this.articuloEditando.set(full);
        this.mostrarFormularioArticulo.set(true);
      },
      error: () => {
        this.articuloEditando.set(articulo);
        this.mostrarFormularioArticulo.set(true);
      },
    });
  }

  readonly hayFiltrosEnriquecidos = computed(() =>
    Boolean(
      this.filtroMarca().trim() ||
        this.filtroBodegaUuid() ||
        this.filtroCategoriaBusquedaUuid() ||
        this.filtroSubcategoriaBusquedaUuid() ||
        this.filtroEstadoBusquedaUuid(),
    ),
  );

  readonly filtroDrawerCategoriaOptions = computed((): UiSelectOption[] => [
    { value: "", label: "Todas" },
    ...this.categoriasAgencia().map((c) => ({ value: c.uuid, label: c.nombre })),
  ]);

  readonly filtroDrawerSubcategoriaOptions = computed((): UiSelectOption[] => {
    const cat = this.draftFiltroCategoriaUuid();
    const subs = cat
      ? this.subcategoriasAgencia().filter((s) => s.categoria_uuid === cat)
      : this.subcategoriasAgencia();
    return [
      { value: "", label: "Todas" },
      ...subs.map((s) => ({ value: s.uuid, label: s.nombre })),
    ];
  });

  readonly filtroDrawerBodegaOptions = computed((): UiSelectOption[] => [
    { value: "", label: "Todas" },
    ...this.bodegasAgencia().map((b) => ({ value: b.uuid, label: b.nombre })),
  ]);

  readonly filtroDrawerEstadoOptions = computed((): UiSelectOption[] => [
    { value: "", label: "Todos" },
    ...this.estadosDisponibles().map((e) => ({
      value: e.uuid,
      label: e.estado,
    })),
  ]);

  abrirFiltroDrawer(): void {
    this.draftFiltroMarca.set(this.filtroMarca());
    this.draftFiltroBodegaUuid.set(this.filtroBodegaUuid());
    this.draftFiltroCategoriaUuid.set(this.filtroCategoriaBusquedaUuid());
    this.draftFiltroSubcategoriaUuid.set(this.filtroSubcategoriaBusquedaUuid());
    this.draftFiltroEstadoUuid.set(this.filtroEstadoBusquedaUuid());
    this.filtroDrawerClosing = false;
    if (this.filtroDrawerTimer) {
      clearTimeout(this.filtroDrawerTimer);
      this.filtroDrawerTimer = null;
    }
    this.mostrarFiltroDrawer.set(true);
    this.filtroDrawerVisible = true;
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        this.filtroDrawerOpen = true;
      });
    });
  }

  cerrarFiltroDrawer(): void {
    if (this.filtroDrawerClosing) return;
    this.filtroDrawerClosing = true;
    this.filtroDrawerOpen = false;
    if (this.filtroDrawerTimer) clearTimeout(this.filtroDrawerTimer);
    this.filtroDrawerTimer = setTimeout(() => {
      this.filtroDrawerVisible = false;
      this.filtroDrawerClosing = false;
      this.filtroDrawerTimer = null;
      this.mostrarFiltroDrawer.set(false);
    }, InventarioComponent.FILTRO_DRAWER_MS);
  }

  onDraftCategoriaFiltroChange(value: string): void {
    this.draftFiltroCategoriaUuid.set(value);
    this.draftFiltroSubcategoriaUuid.set("");
  }

  aplicarFiltrosDrawer(): void {
    this.filtroMarca.set(this.draftFiltroMarca().trim());
    this.filtroBodegaUuid.set(this.draftFiltroBodegaUuid());
    this.filtroCategoriaBusquedaUuid.set(this.draftFiltroCategoriaUuid());
    this.filtroSubcategoriaBusquedaUuid.set(this.draftFiltroSubcategoriaUuid());
    this.filtroEstadoBusquedaUuid.set(this.draftFiltroEstadoUuid());
    const agenciaUuid =
      this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
    if (agenciaUuid) this.cargarArticulos(agenciaUuid);
    this.cerrarFiltroDrawer();
  }

  limpiarFiltrosDrawer(): void {
    this.draftFiltroMarca.set("");
    this.draftFiltroBodegaUuid.set("");
    this.draftFiltroCategoriaUuid.set("");
    this.draftFiltroSubcategoriaUuid.set("");
    this.draftFiltroEstadoUuid.set("");
    this.filtroMarca.set("");
    this.filtroBodegaUuid.set("");
    this.filtroCategoriaBusquedaUuid.set("");
    this.filtroSubcategoriaBusquedaUuid.set("");
    this.filtroEstadoBusquedaUuid.set("");
    const agenciaUuid =
      this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
    if (agenciaUuid) this.cargarArticulos(agenciaUuid);
    this.cerrarFiltroDrawer();
  }

  cerrarFormularioArticulo(): void {
    this.mostrarFormularioArticulo.set(false);
    this.articuloEditando.set(null);
    this.agenciaUuidAlAbrirModal = null;
  }

  onArticuloCreado(_articulo: Articulo): void {
    this.cerrarFormularioArticulo();
    this.recargarArticulos();
  }

  onArticuloActualizado(_articulo: Articulo): void {
    this.cerrarFormularioArticulo();
    this.recargarArticulos();
  }

  private recargarArticulos(): void {
    const agenciaUuid =
      this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
    if (agenciaUuid) this.cargarArticulos(agenciaUuid);
  }

  cerrarSesion(): void {
    this.auth.logoutAndRedirect(this.router);
  }

  ngOnInit(): void {
    // /me primero → agencia de sesión → luego catálogo/tenant (evita esperar elección manual).
    this.auth.refreshSession().subscribe({
      next: () => this.agenciaScope.init(),
      error: () => this.agenciaScope.init(),
    });
  }

  private cargarCatalogosPorAgencia(agenciaUuid: string): void {
    this.categoriaApi.listarCategorias({ agenciaUuid }).subscribe({
      next: (categorias) => {
        this.categoriasAgencia.set(categorias);
        const rail = this.buildRailCategorias(categorias);
        this.railCategorias.set(rail);

        const vista = this.vistaPanel();
        if (vista !== "dashboard") {
          const cat = rail.find((c) => c.id === vista);
          if (cat) {
            this.categoriaContexto.set({
              uuid: cat.categoriaUuid,
              nombre: cat.label,
            });
          } else {
            this.vistaPanel.set("dashboard");
            this.categoriaContexto.set(null);
          }
        }
      },
      error: (err) => console.error("Error cargando categorías:", err),
    });

    this.categoriaApi.listarSubcategorias({ agenciaUuid }).subscribe({
      next: (subcategorias) => {
        this.subcategoriasAgencia.set(subcategorias);
      },
      error: (err) => console.error("Error cargando subcategorías:", err),
    });

    this.bodegaApi.listar().subscribe({
      next: (bodegas) => {
        this.bodegasAgencia.set(
          bodegas.filter((b) => b.agencia_uuid === agenciaUuid && b.activa),
        );
      },
      error: (err) => console.error("Error cargando bodegas:", err),
    });
  }

  private cargarArticulos(agenciaUuid: string): void {
    this.existenciasCargando.set(true);
    const marca = this.filtroMarca().trim();
    const bodegaUuid = this.filtroBodegaUuid() || undefined;
    const categoriaUuid = this.filtroCategoriaBusquedaUuid() || undefined;
    const subcategoriaUuid = this.filtroSubcategoriaBusquedaUuid() || undefined;
    const uuidEstado = this.filtroEstadoBusquedaUuid() || undefined;
    const filtrosActivos = Boolean(
      marca || bodegaUuid || categoriaUuid || subcategoriaUuid || uuidEstado,
    );
    this.articuloApi
      .buscar({
        agenciaUuid,
        marca: marca || undefined,
        bodegaUuid,
        categoriaUuid,
        subcategoriaUuid,
        uuidEstado,
      })
      .subscribe({
        next: (rows) => {
          // Descarta respuestas tardías si el tenant ya cambió.
          const vigente =
            this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
          if (vigente !== agenciaUuid) return;
          const items = rows.map(articuloDesdeBusqueda);
          this.articulos.set(items);
          // Conteos de agencia: solo con inventario completo del tenant.
          if (!filtrosActivos) {
            this.actualizarConteoAgencia(agenciaUuid, items);
          }
          this.existenciasCargando.set(false);
          this.intentarAbrirArticuloDeepLink();
        },
        error: (err) => {
          console.error("Error cargando artículos:", err);
          const vigente =
            this.agenciaScope.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
          if (vigente !== agenciaUuid) return;
          this.articulos.set([]);
          if (!filtrosActivos) this.actualizarConteoAgencia(agenciaUuid, []);
          this.existenciasCargando.set(false);
          this.intentarAbrirArticuloDeepLink();
        },
      });
  }

  private actualizarConteoAgencia(
    agenciaUuid: string,
    items: Articulo[],
  ): void {
    const map = new Map(this.conteosPorAgencia());
    map.set(agenciaUuid, conteoAgenciaDesdeArticulos(items));
    this.conteosPorAgencia.set(map);
  }

  /** Solo pide agencias que aún no están en caché (evita N listados en cada cambio de tenant). */
  private cargarConteosOtrasAgencias(
    selectedUuid: string,
    agencias: AgenciaApi[],
  ): void {
    const cache = this.conteosPorAgencia();
    const faltantes = agencias.filter(
      (a) => a.uuid !== selectedUuid && !cache.has(a.uuid),
    );
    if (faltantes.length === 0) return;

    forkJoin(
      faltantes.map((a) =>
        this.articuloApi.listar({ agenciaUuid: a.uuid }).pipe(
          catchError(() => of([] as Articulo[])),
          map((items) => ({ uuid: a.uuid, items })),
        ),
      ),
    ).subscribe({
      next: (results) => {
        const map = new Map(this.conteosPorAgencia());
        for (const { uuid, items } of results) {
          map.set(uuid, conteoAgenciaDesdeArticulos(items));
        }
        this.conteosPorAgencia.set(map);
      },
      error: (err) => console.error("Error cargando conteos por agencia:", err),
    });
  }

  private cargarMovimientosRecientes(agenciaUuid: string): void {
    this.solicitudApi
      .listarMovimientosRecientes({ agenciaUuid, limit: 6 })
      .subscribe({
        next: (items) => this.movimientosRecientesApi.set(items),
        error: (err) => {
          console.error("Error cargando movimientos recientes:", err);
          this.movimientosRecientesApi.set([]);
        },
      });
  }

  private cargarEstados(): void {
    this.estadoCatalogo.cargar().subscribe(() => {
      this.estadosDisponibles.set(
        ordenarEstadosTabs([...this.estadoCatalogo.estados()]),
      );
    });
  }

  private buildRailCategorias(categorias: Categoria[]): RailCategoria[] {
    const items = categorias.map((cat) => ({
      id: categoriaNombreARailIconSlug(cat.nombre),
      categoriaUuid: cat.uuid,
      label: labelCategoriaRail(cat.nombre),
      ariaLabel: labelCategoriaRail(cat.nombre),
    }));

    return items.sort((a, b) => {
      const ia = RAIL_CATEGORIA_ICON_ORDER.indexOf(a.id);
      const ib = RAIL_CATEGORIA_ICON_ORDER.indexOf(b.id);
      return (
        (ia === -1 ? RAIL_CATEGORIA_ICON_ORDER.length : ia) -
        (ib === -1 ? RAIL_CATEGORIA_ICON_ORDER.length : ib)
      );
    });
  }
}

type BucketEstadistico =
  | "disponibles"
  | "reservado"
  | "en_uso"
  | "mantencion"
  | "chatarra"
  | "no_disponible";

/** Agrupa estados reales de BD en buckets de resumen. */
function bucketEstadistico(estadoNombre: string, estadoCodigo?: string): BucketEstadistico | null {
  const c = codigoDeEstado({ estado_nombre: estadoNombre, estado_codigo: estadoCodigo });
  if (c === "disponibles") return "disponibles";
  if (c === "reservado") return "reservado";
  if (c === "en_uso") return "en_uso";
  if (c === "en_mantencion") return "mantencion";
  if (c === "chatarra") return "chatarra";
  if (c === "no_disponible") return "no_disponible";
  return null;
}

function contarPorBucket(items: Articulo[]): {
  total: number;
  disponibles: number;
  reservado: number;
  enUso: number;
  mantencion: number;
  chatarra: number;
  noDisponible: number;
} {
  let disponibles = 0;
  let reservado = 0;
  let enUso = 0;
  let mantencion = 0;
  let chatarra = 0;
  let noDisponible = 0;
  for (const a of items) {
    const bucket = bucketEstadistico(a.estado_nombre, a.estado_codigo);
    if (bucket === "disponibles") disponibles++;
    else if (bucket === "reservado") reservado++;
    else if (bucket === "en_uso") enUso++;
    else if (bucket === "mantencion") mantencion++;
    else if (bucket === "chatarra") chatarra++;
    else if (bucket === "no_disponible") noDisponible++;
  }
  return {
    total: items.length,
    disponibles,
    reservado,
    enUso,
    mantencion,
    chatarra,
    noDisponible,
  };
}

function conteoAgenciaDesdeArticulos(items: Articulo[]): ConteoAgencia {
  const {
    total,
    disponibles,
    reservado,
    enUso,
    mantencion,
    chatarra,
    noDisponible,
  } = contarPorBucket(items);
  return {
    count: total,
    disponibles,
    reservado,
    enUso,
    mantencion,
    chatarra,
    noDisponible,
  };
}

function conteoVacio(): ConteoAgencia {
  return {
    count: 0,
    disponibles: 0,
    reservado: 0,
    enUso: 0,
    mantencion: 0,
    chatarra: 0,
    noDisponible: 0,
  };
}

function labelAgenciaBarra(ag: AgenciaApi): string {
  const codigo = ag.codigo?.trim();
  if (codigo) return codigo;
  const nombre = ag.nombre.trim();
  return nombre.length > 8 ? `${nombre.slice(0, 7)}…` : nombre;
}

function mapearMovimientoReciente(
  m: MovimientoRecienteApi,
): MovimientoReciente {
  const estado = m.estado_nombre.trim().toLowerCase();
  const titulo =
    m.articulo_codigo?.trim() || m.articulo_nombre?.trim() || "Equipo";
  const tiempo = tiempoRelativo(m.fecha_movimiento);
  const base = {
    id: m.uuid,
    solicitudUuid: m.solicitud_uuid,
    referencia: m.referencia,
    articuloCodigo: m.articulo_codigo,
    articuloNombre: m.articulo_nombre,
    usuarioNombre: m.usuario_nombre,
    estadoNombre: m.estado_nombre,
    fechaMovimiento: m.fecha_movimiento,
    titulo,
    tiempo,
  };

  if (estado === "entregada") {
    return {
      ...base,
      subtitulo: `Entrega · ${m.usuario_nombre}`,
      monto: "En uso",
      positivo: false,
      icono: "entrega" as const,
    };
  }
  if (estado === "devuelta") {
    return {
      ...base,
      subtitulo: `Devolución · ${m.usuario_nombre}`,
      monto: "+ Devuelto",
      positivo: true,
      icono: "devolucion" as const,
    };
  }
  if (estado === "aprobada") {
    return {
      ...base,
      subtitulo: `${m.usuario_nombre} · ${m.referencia}`,
      monto: "Aprobada",
      positivo: true,
      icono: "solicitud" as const,
    };
  }
  return {
    ...base,
    subtitulo: `${m.usuario_nombre} · ${m.referencia}`,
    monto:
      estado === "pendiente" ? "Pendiente" : capitalizarEstado(m.estado_nombre),
    positivo: false,
    icono: "solicitud" as const,
  };
}

function capitalizarEstado(estado: string): string {
  const t = estado.trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : estado;
}

function tiempoRelativo(iso: string): string {
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) return "—";
  const diffMs = Date.now() - fecha.getTime();
  const min = Math.floor(diffMs / 60_000);
  if (min < 1) return "Hace un momento";
  if (min < 60) return min === 1 ? "Hace 1 min" : `Hace ${min} min`;
  const horas = Math.floor(min / 60);
  if (horas < 24) return horas === 1 ? "Hace 1 h" : `Hace ${horas} h`;
  const dias = Math.floor(horas / 24);
  if (dias === 1) return "Ayer";
  if (dias < 7) return `Hace ${dias} días`;
  return fecha.toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}

// Orden visual de tabs (después de "Todos"): Disponibles → Reservado → En uso → Mantención → Chatarra → No disponible.
const ORDEN_ESTADOS_TABS: Readonly<Record<string, number>> = {
  disponibles: 0,
  reservado: 1,
  en_uso: 2,
  en_mantencion: 3,
  chatarra: 4,
  no_disponible: 5,
};

function ordenarEstadosTabs(estados: Estado[]): Estado[] {
  const fallback = Object.keys(ORDEN_ESTADOS_TABS).length;
  return [...estados].sort((a, b) => {
    const ca = codigoDeEstado(a);
    const cb = codigoDeEstado(b);
    return (ORDEN_ESTADOS_TABS[ca] ?? fallback) - (ORDEN_ESTADOS_TABS[cb] ?? fallback);
  });
}

// TODO-TEMPORAL: solo para elegir icono del rail (@switch). No altera nombres de API.
const RAIL_ICON_SLUG_BY_CATEGORIA_NOMBRE: Readonly<Record<string, string>> = {
  Equipos: "equipos",
  Periféricos: "perifericos",
  Audio: "audio",
  Filmación: "filmacion",
  Bodega: "stands",
  Stands: "stands",
  "Stands publicitarios": "stands",
};

/** Orden visual original del rail (independiente del ORDER BY nombre de la API). */
const RAIL_CATEGORIA_ICON_ORDER: readonly string[] = [
  "equipos",
  "perifericos",
  "audio",
  "filmacion",
  "stands",
];

function labelCategoriaRail(nombreReal: string): string {
  const trimmed = nombreReal.trim();
  if (
    trimmed === "Stands" ||
    trimmed === "Stands publicitarios" ||
    trimmed === "Bodega"
  ) {
    return "Bodega";
  }
  return trimmed;
}

function categoriaNombreARailIconSlug(nombreReal: string): string {
  const trimmed = nombreReal.trim();
  const exact = RAIL_ICON_SLUG_BY_CATEGORIA_NOMBRE[trimmed];
  if (exact) return exact;

  const n = trimmed.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  if (n.startsWith("equipo")) return "equipos";
  if (n.startsWith("perifer")) return "perifericos";
  if (n.startsWith("audio")) return "audio";
  if (n.startsWith("film")) return "filmacion";
  if (n.startsWith("stand")) return "stands";
  return "otro";
}

function railSlugToMobileIcon(slug: string): MobileNavIcon {
  switch (slug) {
    case "equipos":
      return "equipos";
    case "perifericos":
      return "perifericos";
    case "audio":
      return "audio";
    case "filmacion":
      return "filmacion";
    case "stands":
      return "bodega";
    default:
      return "default";
  }
}

function scaleTrendToValue(trend: number[], currentValue: number): number[] {
  const anchor = trend[trend.length - 1] || 1;
  if (currentValue === 0) {
    return trend.map(() => 0);
  }
  const factor = currentValue / anchor;
  return trend.map((v) => Math.max(0, Math.round(v * factor)));
}

interface ChartSeriesDef {
  id: ResumenCard;
  label: string;
  value: number;
  color: string;
  data: number[];
  hint: string;
  strokeWidth: number;
  showArea: boolean;
}

function buildChartSeriesGeometries(
  series: ChartSeriesDef[],
  w: number,
  h: number,
): ChartSeriesView[] {
  const padX = 10;
  const padY = 10;
  const allValues = series.flatMap((s) => s.data);
  const max = Math.max(...allValues, 1);
  const min = 0;
  const range = max - min || 1;

  const toPoints = (data: number[]): ChartPoint[] =>
    data.map((v, i) => ({
      x: padX + (i / Math.max(data.length - 1, 1)) * (w - padX * 2),
      y: padY + (1 - (v - min) / range) * (h - padY * 2),
      v,
    }));

  return series.map((s) => {
    const points = toPoints(s.data);
    const line = points.map((p) => `${p.x},${p.y}`).join(" ");
    const area = s.showArea
      ? `${points[0].x},${h - 2} ${line} ${points[points.length - 1].x},${h - 2}`
      : "";

    return {
      id: s.id,
      label: s.label,
      value: s.value,
      color: s.color,
      hint: s.hint,
      strokeWidth: s.strokeWidth,
      showArea: s.showArea,
      line,
      area,
      points,
      last: points[points.length - 1],
      w,
      h,
    };
  });
}
