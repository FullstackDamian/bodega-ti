import { Component, OnDestroy, OnInit, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Articulo } from '../../core/models/articulo.model';
import { Categoria, Subcategoria } from '../../core/models/categoria.model';
import { AgenciaApi } from '../../core/models/usuario-admin.model';
import { AgenciaApiService } from '../../core/services/agencia-api.service';
import { ArticuloApiService } from '../../core/services/articulo-api.service';
import { AuthSessionService } from '../../core/services/auth-session.service';
import { CategoriaApiService } from '../../core/services/categoria-api.service';
import { MobileNavIcon, MobileShellService } from '../../core/services/mobile-shell.service';
import { StatusBadgeComponent } from '../../shared/components/status-badge/status-badge.component';
import { ArticuloDetalleDrawerComponent } from '../../shared/components/articulo-detalle-drawer/articulo-detalle-drawer.component';
import { UiSelectComponent } from '../../shared/components/ui-select/ui-select.component';
import { UiSelectOption } from '../../shared/components/ui-select/ui-select.model';
import {
  articulosVisiblesEnPortal,
  esAccesorioKit as articuloEsAccesorioKit,
  padreDelKit as articuloPadreDelKit,
  textoFichaVista as formatearTextoFicha,
} from '../../core/utils/portal-articulo.utils';
import { codigoDeEstado } from '../../core/utils/catalogo.utils';
import { EstadoCatalogoService } from '../../core/services/estado-catalogo.service';
import { BadgeEstadoView } from '../../core/utils/estado-colores.utils';
import { totalAmountParts } from '../../shared/utils/inv-chart.utils';

type FiltroEstado = 'todos' | 'disponibles' | 'en_uso' | 'mantencion';
type VistaPanel = 'dashboard' | string;
type MetricaId = 'total' | 'disponibles' | 'en_uso' | 'mantencion';

interface RailCategoria {
  /** Slug solo para iconos del template (@switch). */
  id: string;
  categoriaUuid: string;
  label: string;
  ariaLabel: string;
}

interface CategoriaContexto {
  uuid: string;
  nombre: string;
}

interface PortalEstadistica {
  id: MetricaId;
  label: string;
  value: number;
  pct: number;
}

interface PortalBarCategoria {
  id: string;
  label: string;
  count: number;
  pct: number;
  highlight: boolean;
}

@Component({
  selector: 'app-portal-bodega',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    StatusBadgeComponent,
    ArticuloDetalleDrawerComponent,
    UiSelectComponent,
  ],
  templateUrl: './portal-bodega.component.html',
  styleUrl: './portal-bodega.component.scss',
})
export class PortalBodegaComponent implements OnInit, OnDestroy {
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly categoriaApi = inject(CategoriaApiService);
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly mobileShell = inject(MobileShellService);
  private readonly estadoCatalogo = inject(EstadoCatalogoService);

  /** Vista llegada por URL (?vista=) pendiente de aplicar (drawer móvil). */
  private readonly vistaUrlPendiente = signal<string | null>(null);
  readonly auth = inject(AuthSessionService);
  readonly totalAmountParts = totalAmountParts;

  busqueda = signal('');
  filtroEstado = signal<FiltroEstado>('todos');
  filtroSubcategoriaUuid = signal<string>('todas');
  vistaPanel = signal<VistaPanel>('dashboard');
  categoriaContexto = signal<CategoriaContexto | null>(null);
  readonly mostrarDetalleArticulo = signal(false);
  readonly articuloDetalle = signal<Articulo | null>(null);
  metricaActiva = signal<MetricaId>('total');
  /** Métrica con lista desplegada en el panel (null = cerrado). */
  metricaDesplegada = signal<MetricaId | null>(null);

  readonly railCategorias = signal<RailCategoria[]>([]);
  readonly subcategoriasAgencia = signal<Subcategoria[]>([]);
  readonly articulos = signal<Articulo[]>([]);
  readonly kitExpandidoUuid = signal<string | null>(null);
  readonly agenciaActual = signal<AgenciaApi | null>(null);
  readonly cargando = signal(false);
  readonly error = signal<string | null>(null);

  private subcategoriasByUuid = computed(() => {
    const map = new Map<string, Subcategoria>();
    for (const s of this.subcategoriasAgencia()) {
      map.set(s.uuid, s);
    }
    return map;
  });

  private categoriasByUuid = computed(() => {
    const map = new Map<string, string>();
    for (const c of this.railCategorias()) {
      map.set(c.categoriaUuid, c.label);
    }
    return map;
  });

  constructor() {
    effect(() => {
      const agenciaUuid = this.auth.agenciaUuid();
      if (!agenciaUuid) {
        this.articulos.set([]);
        this.railCategorias.set([]);
        this.subcategoriasAgencia.set([]);
        this.agenciaActual.set(null);
        return;
      }
      this.cargarDatosAgencia(agenciaUuid);
    });

    // Redirección parametrizada del drawer: la vista destino viaja en la URL
    // (?vista=dashboard|equipos|<uuid>). Si es una categoría y el catálogo
    // aún no cargó, el effect re-corre cuando llegue.
    this.route.queryParamMap.pipe(takeUntilDestroyed()).subscribe((params) => {
      const vista = params.get('vista');
      if (vista) this.vistaUrlPendiente.set(vista);
    });

    effect(() => {
      const view = this.vistaUrlPendiente();
      if (view == null) return;
      const cats = this.railCategorias();
      untracked(() => {
        if (view === 'dashboard') {
          this.vistaUrlPendiente.set(null);
          this.vistaPanel.set('dashboard');
          this.categoriaContexto.set(null);
          return;
        }
        const cat = cats.find((c) => c.categoriaUuid === view || c.id === view);
        if (!cat) return;
        this.vistaUrlPendiente.set(null);
        this.setVistaPanel(cat.categoriaUuid);
      });
    });

    effect(() => {
      const vista = this.vistaPanel();
      const cats = this.railCategorias();

      const viewTitle =
        vista === 'dashboard'
          ? 'Panel'
          : (cats.find((c) => c.categoriaUuid === vista)?.label ?? 'Existencias');

      this.mobileShell.setContext({
        sectionKey: 'existencias',
        viewTitle,
        sectionTitle: 'Existencias',
        items: [
          {
            id: 'dashboard',
            label: 'Panel',
            icon: 'panel',
            active: vista === 'dashboard',
            run: () => this.vistaPanel.set('dashboard'),
          },
          ...cats.map((cat) => ({
            id: cat.categoriaUuid,
            label: cat.label,
            icon: portalRailIcon(cat.id),
            active: vista === cat.categoriaUuid,
            run: () => this.setVistaPanel(cat.categoriaUuid),
          })),
        ],
      });
    });
  }

  ngOnDestroy(): void {
    this.mobileShell.clearContextIfOwner('existencias');
  }

  ngOnInit(): void {
    this.estadoCatalogo.cargar().subscribe();
    this.auth.refreshSession().subscribe();
  }

  readonly tituloVista = computed(() => {
    const vista = this.vistaPanel();
    if (vista === 'dashboard') {
      const ag = this.agenciaActual();
      return ag ? `Bodega · ${ag.nombre}` : 'Bodega';
    }
    const cat = this.railCategorias().find((c) => c.categoriaUuid === vista);
    return cat?.label ?? 'Existencias';
  });

  readonly labelAgenciaChip = computed(() => {
    const ag = this.agenciaActual();
    if (ag) return ag.codigo?.trim() || ag.nombre;
    return this.auth.agenciaLabel() || 'Sin agencia';
  });

  readonly stats = computed(() => {
    const lista = this.articulos();
    return {
      total: lista.length,
      disponibles: lista.filter((a) => bucketEstado(a.estado_nombre, a.estado_codigo) === 'disponibles').length,
      enUso: lista.filter((a) => bucketEstado(a.estado_nombre, a.estado_codigo) === 'en_uso').length,
      mantencion: lista.filter((a) => bucketEstado(a.estado_nombre, a.estado_codigo) === 'mantencion').length,
    };
  });

  readonly estadisticasEstado = computed((): PortalEstadistica[] => {
    const s = this.stats();
    const total = s.total || 1;
    return [
      {
        id: 'disponibles',
        label: 'Disponibles',
        value: s.disponibles,
        pct: Math.round((s.disponibles / total) * 100),
      },
      {
        id: 'en_uso',
        label: 'En uso',
        value: s.enUso,
        pct: Math.round((s.enUso / total) * 100),
      },
      {
        id: 'mantencion',
        label: 'Mantención',
        value: s.mantencion,
        pct: Math.round((s.mantencion / total) * 100),
      },
    ];
  });

  readonly porCategoria = computed((): PortalBarCategoria[] => {
    const subByUuid = this.subcategoriasByUuid();
    const cats = this.railCategorias();
    const counts = new Map<string, number>();
    for (const cat of cats) counts.set(cat.categoriaUuid, 0);

    for (const a of this.articulos()) {
      const sub = subByUuid.get(a.subcategoria_uuid);
      if (!sub) continue;
      counts.set(sub.categoria_uuid, (counts.get(sub.categoria_uuid) ?? 0) + 1);
    }

    const max = Math.max(1, ...counts.values());
    return cats.map((cat) => {
      const count = counts.get(cat.categoriaUuid) ?? 0;
      return {
        id: cat.categoriaUuid,
        label: cat.label,
        count,
        pct: Math.round((count / max) * 100),
        highlight: count === max && count > 0,
      };
    });
  });

  readonly articulosFiltrados = computed(() => {
    let lista = [...this.articulos()];
    const estado = this.filtroEstado();
    const q = this.busqueda().trim().toLowerCase();
    const catCtx = this.categoriaContexto();
    const subByUuid = this.subcategoriasByUuid();

    if (catCtx && this.vistaPanel() !== 'dashboard') {
      const subUuids = new Set(
        this.subcategoriasAgencia()
          .filter((s) => s.categoria_uuid === catCtx.uuid)
          .map((s) => s.uuid)
      );
      lista = lista.filter((a) => subUuids.has(a.subcategoria_uuid));

      const subFiltro = this.filtroSubcategoriaUuid();
      if (subFiltro !== 'todas') {
        lista = lista.filter((a) => a.subcategoria_uuid === subFiltro);
      }
    }

    if (estado !== 'todos') {
      lista = lista.filter((a) => bucketEstado(a.estado_nombre, a.estado_codigo) === estado);
    }

    if (q) {
      lista = lista.filter((a) => {
        const sub = subByUuid.get(a.subcategoria_uuid);
        const catNombre = sub
          ? this.categoriasByUuid().get(sub.categoria_uuid) ?? ''
          : '';
        const subNombre = sub?.nombre ?? '';
        return (
          a.codigo.toLowerCase().includes(q) ||
          (a.numero_serie ?? '').toLowerCase().includes(q) ||
          a.nombre.toLowerCase().includes(q) ||
          catNombre.toLowerCase().includes(q) ||
          subNombre.toLowerCase().includes(q)
        );
      });
    }

    return lista;
  });

  readonly filtroSubcategoriaOptions = computed((): UiSelectOption[] => {
    const cat = this.categoriaContexto();
    if (!cat) {
      return [{ value: 'todas', label: 'Todas' }];
    }
    const subs = this.subcategoriasAgencia().filter((s) => s.categoria_uuid === cat.uuid);
    return [
      { value: 'todas', label: 'Todas' },
      ...subs.map((s) => ({ value: s.uuid, label: s.nombre })),
    ];
  });

  readonly mostrarFiltroSubcategoria = computed(
    () => !!this.categoriaContexto() && this.vistaPanel() !== 'dashboard'
  );

  readonly articulosMetricaDesplegada = computed((): Articulo[] => {
    const mid = this.metricaDesplegada();
    if (!mid) return [];
    const lista = this.articulos();
    if (mid === 'total') return [...lista];
    return lista.filter((a) => bucketEstado(a.estado_nombre, a.estado_codigo) === mid);
  });

  readonly tituloMetricaDesplegada = computed(() => {
    switch (this.metricaDesplegada()) {
      case 'disponibles':
        return 'Equipos disponibles';
      case 'en_uso':
        return 'Equipos en uso / reservados';
      case 'mantencion':
        return 'Equipos en mantención';
      case 'total':
        return 'Todos los equipos';
      default:
        return '';
    }
  });

  setVistaPanel(vista: VistaPanel): void {
    this.vistaPanel.set(vista);
    this.filtroEstado.set('todos');
    this.filtroSubcategoriaUuid.set('todas');
    this.metricaDesplegada.set(null);
    if (vista === 'dashboard') {
      this.categoriaContexto.set(null);
      return;
    }
    const cat = this.railCategorias().find((c) => c.categoriaUuid === vista);
    if (cat) {
      this.categoriaContexto.set({ uuid: cat.categoriaUuid, nombre: cat.label });
    }
  }

  setFiltro(filtro: FiltroEstado): void {
    this.filtroEstado.set(filtro);
  }

  activarMetrica(id: MetricaId): void {
    this.metricaActiva.set(id);
    if (id === 'total') {
      this.filtroEstado.set('todos');
    } else {
      this.filtroEstado.set(id);
    }
    this.metricaDesplegada.update((actual) => (actual === id ? null : id));
  }

  esMetricaDesplegada(id: MetricaId): boolean {
    return this.metricaDesplegada() === id;
  }

  esMetricaActiva(id: MetricaId): boolean {
    return this.metricaActiva() === id;
  }

  abrirCategoria(categoriaUuid: string): void {
    this.setVistaPanel(categoriaUuid);
  }

  logout(): void {
    this.auth.logoutAndRedirect(this.router);
  }

  labelSubcategoriaArticulo(articulo: Articulo): string {
    const sub = this.subcategoriasByUuid().get(articulo.subcategoria_uuid);
    return sub?.nombre ?? '—';
  }

  esAccesorioKit(articulo: Articulo): boolean {
    return articuloEsAccesorioKit(articulo);
  }

  kitFilaAbierta(articulo: Articulo): boolean {
    return this.kitExpandidoUuid() === articulo.uuid;
  }

  toggleKitFila(articulo: Articulo, event: Event): void {
    event.stopPropagation();
    if (!articuloEsAccesorioKit(articulo)) return;
    this.kitExpandidoUuid.update((actual) => (actual === articulo.uuid ? null : articulo.uuid));
  }

  padreDelKit(articulo: Articulo): Articulo | null {
    return articuloPadreDelKit(articulo, this.articulos());
  }

  textoFichaVista(value: string | null | undefined): string {
    return formatearTextoFicha(value);
  }

  badgeArticulo(articulo: Articulo): BadgeEstadoView {
    return this.estadoCatalogo.badgeInventario({
      estado_nombre: articulo.estado_nombre,
      estado_codigo: articulo.estado_codigo,
      uuid_estado: articulo.uuid_estado,
      estado_color: articulo.estado_color,
      estado_texto_color: articulo.estado_texto_color,
    });
  }

  badgeInicial(articulo: Articulo): BadgeEstadoView | null {
    return this.estadoCatalogo.badgeInicial({
      estado_inicial_nombre: articulo.estado_inicial_nombre,
      uuid_estado_inicial_articulo: articulo.uuid_estado_inicial_articulo,
      estado_inicial_color: articulo.estado_inicial_color,
      estado_inicial_texto_color: articulo.estado_inicial_texto_color,
    });
  }

  abrirDetalleArticulo(articulo: Articulo): void {
    this.articuloDetalle.set(articulo);
    this.mostrarDetalleArticulo.set(true);
  }

  cerrarDetalleArticulo(): void {
    this.mostrarDetalleArticulo.set(false);
    this.articuloDetalle.set(null);
  }

  private cargarDatosAgencia(agenciaUuid: string): void {
    this.cargando.set(true);
    this.error.set(null);

    this.agenciaApi.listar().subscribe({
      next: (agencias) => {
        this.agenciaActual.set(agencias.find((a) => a.uuid === agenciaUuid) ?? null);
      },
      error: () => this.agenciaActual.set(null),
    });

    this.categoriaApi.listarCategorias({ agenciaUuid }).subscribe({
      next: (cats) => this.railCategorias.set(buildRailCategorias(cats)),
      error: (err) => {
        console.error('Error cargando categorías:', err);
        this.railCategorias.set([]);
      },
    });

    this.categoriaApi.listarSubcategorias({ agenciaUuid }).subscribe({
      next: (subs) => this.subcategoriasAgencia.set(subs),
      error: (err) => {
        console.error('Error cargando subcategorías:', err);
        this.subcategoriasAgencia.set([]);
      },
    });

    this.articuloApi.listar({ agenciaUuid }).subscribe({
      next: (items) => {
        this.articulos.set(articulosVisiblesEnPortal(items));
        this.cargando.set(false);
      },
      error: (err) => {
        console.error('Error cargando artículos:', err);
        this.articulos.set([]);
        this.cargando.set(false);
        this.error.set('No fue posible cargar las existencias de tu agencia.');
      },
    });
  }
}

type BucketEstado = 'disponibles' | 'en_uso' | 'mantencion';

function bucketEstado(estadoNombre: string, estadoCodigo?: string): BucketEstado | null {
  const c = codigoDeEstado({ estado_nombre: estadoNombre, estado_codigo: estadoCodigo });
  if (c === 'disponibles') return 'disponibles';
  if (c === 'en_mantencion') return 'mantencion';
  if (c === 'en_uso' || c === 'reservado') return 'en_uso';
  return null;
}

const RAIL_ICON_SLUG_BY_CATEGORIA_NOMBRE: Readonly<Record<string, string>> = {
  Equipos: 'equipos',
  Periféricos: 'perifericos',
  Audio: 'audio',
  Filmación: 'filmacion',
  Bodega: 'stands',
  Stands: 'stands',
  'Stands publicitarios': 'stands',
};

const RAIL_CATEGORIA_ICON_ORDER: readonly string[] = [
  'equipos',
  'perifericos',
  'audio',
  'filmacion',
  'stands',
];

function labelCategoriaRail(nombreReal: string): string {
  const trimmed = nombreReal.trim();
  if (trimmed === 'Stands' || trimmed === 'Stands publicitarios' || trimmed === 'Bodega') {
    return 'Bodega';
  }
  return trimmed;
}

function categoriaNombreARailIconSlug(nombreReal: string): string {
  const trimmed = nombreReal.trim();
  const exact = RAIL_ICON_SLUG_BY_CATEGORIA_NOMBRE[trimmed];
  if (exact) return exact;

  const n = trimmed
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase();
  if (n.startsWith('equipo')) return 'equipos';
  if (n.startsWith('perifer')) return 'perifericos';
  if (n.startsWith('audio')) return 'audio';
  if (n.startsWith('film')) return 'filmacion';
  if (n.startsWith('stand')) return 'stands';
  return 'otro';
}

function buildRailCategorias(categorias: Categoria[]): RailCategoria[] {
  const items = categorias.map((cat) => ({
    id: categoriaNombreARailIconSlug(cat.nombre),
    categoriaUuid: cat.uuid,
    label: labelCategoriaRail(cat.nombre),
    ariaLabel: labelCategoriaRail(cat.nombre),
  }));

  return items.sort((a, b) => {
    const ia = RAIL_CATEGORIA_ICON_ORDER.indexOf(a.id);
    const ib = RAIL_CATEGORIA_ICON_ORDER.indexOf(b.id);
    return (ia === -1 ? RAIL_CATEGORIA_ICON_ORDER.length : ia)
      - (ib === -1 ? RAIL_CATEGORIA_ICON_ORDER.length : ib);
  });
}

function portalRailIcon(slug: string): MobileNavIcon {
  switch (slug) {
    case 'equipos':
      return 'equipos';
    case 'perifericos':
      return 'perifericos';
    case 'audio':
      return 'audio';
    case 'filmacion':
      return 'filmacion';
    case 'stands':
      return 'bodega';
    default:
      return 'default';
  }
}
