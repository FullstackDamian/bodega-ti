import { HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  HostListener,
  OnDestroy,
  OnInit,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, ParamMap, Router, RouterLink } from '@angular/router';
import { Observable, catchError, finalize, firstValueFrom, forkJoin, of, switchMap } from 'rxjs';
import Swal from 'sweetalert2';
import { UsuarioApi, AgenciaApi, AgenciaConfigApi } from '../../core/models/usuario-admin.model';
import { Articulo } from '../../core/models/articulo.model';
import { Bodega } from '../../core/models/bodega.model';
import { Categoria, Subcategoria } from '../../core/models/categoria.model';
import { CuadrillaApi } from '../../core/models/cuadrilla.model';
import { LiderApi } from '../../core/models/lider.model';
import { UsuarioMe } from '../../core/models/auth.model';
import { AuthApiService } from '../../core/services/auth-api.service';
import { AuthSessionService } from '../../core/services/auth-session.service';
import { AgenciaApiService } from '../../core/services/agencia-api.service';
import { ArticuloApiService } from '../../core/services/articulo-api.service';
import { BodegaApiService } from '../../core/services/bodega-api.service';
import { CategoriaApiService } from '../../core/services/categoria-api.service';
import {
  TRAZO_CATEGORIA,
  iconoDeCategoria,
  mascaraDeIcono,
} from '../../core/utils/categoria-icono.utils';
import { FORMATOS_ICONO, imagenAIcono } from '../../core/utils/imagen-icono.utils';
import { ConfiguracionNavService } from '../../core/services/configuracion-nav.service';
import { CuadrillaApiService } from '../../core/services/cuadrilla-api.service';
import { LiderApiService } from '../../core/services/lider-api.service';
import { MobileNavIcon, MobileShellService } from '../../core/services/mobile-shell.service';
import { UsuarioApiService } from '../../core/services/usuario-api.service';
import { SolicitudApiService } from '../../core/services/solicitud-api.service';
import { esCorreoValido, inicialesDesdeCorreo } from '../../core/utils/agencia-email.utils';
import { codigoDeRol, esCodigoAdmin, esCodigoBodega } from '../../core/utils/catalogo.utils';
import { StatusBadgeComponent } from '../../shared/components/status-badge/status-badge.component';
import { UsuarioFormModalComponent } from '../../shared/components/usuario-form-modal/usuario-form-modal.component';
import {
  UsuarioDetalleData,
  UsuarioDetailDrawerComponent,
} from '../../shared/components/usuario-detail-drawer/usuario-detail-drawer.component';
import {
  CatalogoBodegaDrawerComponent,
  CatalogoDrawerTipo,
} from '../../shared/components/catalogo-bodega-drawer/catalogo-bodega-drawer.component';
import { UiSelectComponent } from '../../shared/components/ui-select/ui-select.component';
import { UiSelectOption } from '../../shared/components/ui-select/ui-select.model';
import {
  CandidatoALider,
  OrganizacionDrawerComponent,
  OrganizacionDrawerTipo,
} from '../../shared/components/organizacion-drawer/organizacion-drawer.component';
import {
  descargarBlobComoArchivo,
  mensajeErrorDescargaBlob,
  nombreArchivoReporteMovimientos,
} from '../../shared/utils/download-blob.utils';
import { QrCodigosComponent } from '../qr-codigos/qr-codigos.component';

interface AprobacionesConfig {
  autoAprobacion: boolean;
  requerirMotivo: boolean;
  multiplesEquipos: boolean;
  notificarCliente: boolean;
}

export type ConfigGroup = 'dashboard' | 'cuenta' | 'bodega' | 'qr' | 'flujos' | 'sistema';

export type ConfigSection =
  | 'perfil'
  | 'seguridad'
  | 'bodegas'
  | 'categorias'
  | 'qr'
  | 'aprobaciones'
  | 'notificaciones'
  | 'plazos'
  | 'usuarios'
  | 'organizacion'
  | 'reportar'
  | 'peligro';

type TipoSugerenciaCfg = 'seccion' | 'usuario' | 'bodega' | 'agencia';

interface SugerenciaBusquedaCfg {
  id: string;
  tipo: TipoSugerenciaCfg;
  titulo: string;
  subtitulo: string;
  grupo?: ConfigGroup;
  seccion?: ConfigSection;
  usuarioId?: string;
  bodegaId?: string;
  agenciaUuid?: string;
}

interface ConfigNavItem {
  id: ConfigSection;
  label: string;
  danger?: boolean;
}

interface ConfigGroupDef {
  id: ConfigGroup;
  label: string;
  ariaLabel: string;
  tabs: ConfigNavItem[];
}

interface BodegaRow {
  id: string;
  nombre: string;
  agencia: string;
  agenciaUuid: string;
  direccion: string;
  responsable: string;
  equipos: number;
  estado: 'activa' | 'inactiva';
}

interface UsuarioRow {
  id: string;
  iniciales: string;
  nombre: string;
  correo: string;
  rol: string;
  rolNombre: string;
  rolUuid: string;
  activo: boolean;
  agencia_uuid: string | null;
  bodega_uuid: string | null;
  lider_uuid: string | null;
  equipo: string | null;
}

interface AccesoRapido {
  grupo: ConfigGroup;
  seccion: ConfigSection;
  label: string;
  desc: string;
}

interface PerfilForm {
  nombre: string;
  correo: string;
}

interface SeguridadForm {
  passwordActual: string;
  passwordNueva: string;
  passwordConfirmar: string;
}

@Component({
  selector: 'app-configuracion',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    StatusBadgeComponent,
    UsuarioFormModalComponent,
    UsuarioDetailDrawerComponent,
    CatalogoBodegaDrawerComponent,
    OrganizacionDrawerComponent,
    UiSelectComponent,
    QrCodigosComponent,
  ],
  templateUrl: './configuracion.component.html',
  styleUrl: './configuracion.component.scss',
})
export class ConfiguracionComponent implements OnInit, OnDestroy {
  readonly auth = inject(AuthSessionService);
  private readonly authApi = inject(AuthApiService);
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly bodegaApi = inject(BodegaApiService);
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly categoriaApi = inject(CategoriaApiService);
  private readonly liderApi = inject(LiderApiService);
  private readonly cuadrillaApi = inject(CuadrillaApiService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly configNav = inject(ConfiguracionNavService);
  private readonly usuarioApi = inject(UsuarioApiService);
  private readonly solicitudApi = inject(SolicitudApiService);
  private readonly mobileShell = inject(MobileShellService);

  /** Evita bucles al sincronizar query ↔ estado. */
  private syncingFromUrl = false;

  readonly activeGroup = signal<ConfigGroup>('dashboard');
  readonly activeSection = signal<ConfigSection>('perfil');
  readonly busqueda = signal('');
  readonly sugerenciasAbiertas = signal(false);

  readonly canGestionarUsuarios = computed(() => this.auth.canManageUsuarios());
  /** Bodeguero y admin gestionan plazos / límites / mail por agencia. */
  readonly canConfigurarFlujos = computed(() => {
    const rol = this.auth.backendRole();
    return rol === 'admin' || rol === 'bodeguero';
  });

  /** true desde el inicio: apaga el dashboard hasta que llegue la API (como Inventario/Movimientos). */
  readonly dashboardCargando = signal(true);
  private bodegasReqEnVuelo = false;
  private usuariosReqEnVuelo = false;
  private organizacionReqEnVuelo = false;

  ngOnInit(): void {
    this.auth.ensureSession();
    this.aplicarQueryNavegacion(this.route.snapshot.queryParamMap, true);
    this.route.queryParamMap.subscribe((params) =>
      this.aplicarQueryNavegacion(params, false),
    );
    this.cargarMiPerfil();
    this.cargarBodegas();
    if (this.canGestionarUsuarios()) {
      this.cargarUsuarios();
    }
  }

  constructor() {
    effect(() => {
      const tick = this.configNav.panelPrincipalTick();
      if (tick === 0) return;
      untracked(() => this.irAPanelPrincipal(true));
    });

    effect(() => {
      const grupo = this.activeGroup();

      const iconMap: Record<string, MobileNavIcon> = {
        dashboard: 'config',
        cuenta: 'cuenta',
        bodega: 'bodega',
        qr: 'default',
        flujos: 'flujos',
        sistema: 'sistema',
      };

      this.mobileShell.setContext({
        sectionKey: 'configuracion',
        viewTitle: this.tituloGrupo(),
        sectionTitle: 'Configuración',
        items: [
          {
            id: 'dashboard',
            label: 'Config',
            icon: 'config',
            active: grupo === 'dashboard',
            run: () => this.setGrupo('dashboard'),
          },
          ...this.configGroups.map((g) => ({
            id: g.id,
            label: g.label,
            icon: iconMap[g.id] ?? ('default' as MobileNavIcon),
            active: grupo === g.id,
            run: () => this.setGrupo(g.id),
          })),
        ],
      });
    });
  }

  ngOnDestroy(): void {
    this.mobileShell.clearContextIfOwner('configuracion');
  }

  /**
   * Fuente de verdad desde la URL.
   * - sin `grupo` → panel principal (dashboard)
   * - `grupo=dashboard` → panel principal
   * - `grupo=cuenta|bodega|flujos|sistema` (+ `seccion`) → apartado interno
   */
  private aplicarQueryNavegacion(params: ParamMap, normalizarVacio: boolean): void {
    const grupoRaw = params.get('grupo');
    const seccionRaw = params.get('seccion');

    if (!grupoRaw && !seccionRaw) {
      if (normalizarVacio) this.irAPanelPrincipal(true);
      return;
    }

    if (!grupoRaw || grupoRaw === 'dashboard') {
      this.aplicarEstadoInterno('dashboard', 'perfil', false);
      return;
    }

    const def = this.configGroups.find((g) => g.id === grupoRaw);
    if (def) {
      const seccion =
        def.tabs.find((t) => t.id === seccionRaw)?.id ?? def.tabs[0].id;
      this.aplicarEstadoInterno(def.id, seccion, false);
      return;
    }

    if (seccionRaw) {
      for (const g of this.configGroups) {
        if (g.tabs.some((t) => t.id === seccionRaw)) {
          this.aplicarEstadoInterno(g.id, seccionRaw as ConfigSection, false);
          return;
        }
      }
    }

    this.irAPanelPrincipal(true);
  }

  /** Panel principal del rail («Config»). */
  irAPanelPrincipal(syncUrl: boolean): void {
    this.aplicarEstadoInterno('dashboard', 'perfil', syncUrl);
  }

  private aplicarEstadoInterno(
    grupo: ConfigGroup,
    seccion: ConfigSection,
    syncUrl: boolean,
  ): void {
    this.syncingFromUrl = !syncUrl;
    this.activeGroup.set(grupo);
    this.activeSection.set(seccion);
    this.mensajeCatalogo.set(null);
    this.errorCatalogo.set(null);

    if (grupo === 'dashboard') {
      this.cargarBodegas();
      if (this.canGestionarUsuarios()) this.cargarUsuarios();
    } else {
      if (seccion === 'usuarios') this.cargarUsuarios();
      if (seccion === 'organizacion') this.cargarOrganizacion();
      if (seccion === 'bodegas') this.cargarBodegas();
      if (seccion === 'categorias') this.cargarCategorias();
      if (
        seccion === 'plazos' ||
        seccion === 'aprobaciones' ||
        seccion === 'notificaciones' ||
        seccion === 'peligro'
      ) {
        this.cargarAgenciaConfig();
      }
      if (seccion === 'perfil' || seccion === 'seguridad' || grupo === 'cuenta') {
        this.cargarMiPerfil();
      }
    }

    if (syncUrl) this.sincronizarUrl(grupo, seccion);
    this.syncingFromUrl = false;
  }

  private sincronizarUrl(grupo: ConfigGroup, seccion: ConfigSection): void {
    if (this.syncingFromUrl) return;
    const cur = this.route.snapshot.queryParamMap;
    if (grupo === 'dashboard') {
      if (cur.get('grupo') === 'dashboard' && !cur.get('seccion')) return;
      void this.router.navigate([], {
        relativeTo: this.route,
        queryParams: { grupo: 'dashboard' },
        replaceUrl: true,
      });
      return;
    }
    if (cur.get('grupo') === grupo && cur.get('seccion') === seccion) return;
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { grupo, seccion },
      replaceUrl: true,
    });
  }

  readonly perfilMe = signal<UsuarioMe | null>(null);
  readonly cargandoPerfil = signal(false);
  readonly errorPerfil = signal<string | null>(null);
  readonly mensajePerfil = signal<string | null>(null);
  readonly guardandoPerfil = signal(false);
  readonly guardandoPassword = signal(false);
  readonly agenciasCatalogo = signal<AgenciaApi[]>([]);

  perfilForm: PerfilForm = { nombre: '', correo: '' };
  seguridad: SeguridadForm = {
    passwordActual: '',
    passwordNueva: '',
    passwordConfirmar: '',
  };

  readonly usuarios = signal<UsuarioRow[]>([]);
  readonly cargandoUsuarios = signal(false);
  // Solo el fallo de CARGA de la lista. La plantilla la usa como rama
  // excluyente —o la lista, o este error—, así que meter aquí el fallo de una
  // acción borraba de la pantalla los usuarios que sí se habían cargado: el
  // admin pulsaba un toggle, le salía un 409 correcto, y perdía la tabla.
  // Los fallos de acción van al toast, que no desmonta nada.
  readonly errorUsuarios = signal<string | null>(null);

  readonly mostrarFormularioUsuario = signal(false);
  readonly usuarioEditando = signal<UsuarioApi | null>(null);
  readonly mostrarDetalleUsuario = signal(false);
  readonly usuarioDetalle = signal<UsuarioDetalleData | null>(null);
  readonly usuariosActualizando = signal<ReadonlySet<string>>(new Set());

  // --- Organización: quién es líder y qué cuadrillas dirige --------------
  readonly lideres = signal<LiderApi[]>([]);
  readonly cuadrillas = signal<CuadrillaApi[]>([]);
  readonly cargandoOrganizacion = signal(false);
  readonly errorOrganizacion = signal<string | null>(null);
  readonly mostrarDrawerOrganizacion = signal(false);
  readonly cuadrillaEditando = signal<CuadrillaApi | null>(null);
  readonly liderAReactivar = signal<LiderApi | null>(null);
  readonly tipoCreacionOrganizacion = signal<OrganizacionDrawerTipo>('cuadrilla');

  /** Solo se puede asignar cuadrilla a un líder encendido. */
  readonly lideresActivos = computed(() => this.lideres().filter((l) => l.activo));

  /**
   * Usuarios que pueden ser líderes y todavía no lo son. Se cruzan los dos
   * listados en vez de pedir un campo `es_lider` al backend: `rol_codigo` ya
   * viene en el usuario y la lista de líderes se carga igualmente.
   */
  readonly candidatosALider = computed<CandidatoALider[]>(() => {
    const yaSonLider = new Set(this.lideres().map((l) => l.usuario_uuid));
    return this.usuarios()
      .filter((u) => u.rol === 'team_leader' && u.activo && !yaSonLider.has(u.id))
      .map((u) => ({
        uuid: u.id,
        nombre: u.nombre,
        correo: u.correo,
        agencia_uuid: u.agencia_uuid,
      }));
  });

  readonly mostrarDrawerCatalogo = signal(false);
  readonly bodegaEditando = signal<Bodega | null>(null);
  readonly agenciaEditando = signal<AgenciaApi | null>(null);
  readonly tipoCreacionCatalogo = signal<CatalogoDrawerTipo>('bodega');

  readonly bodegasCatalogo = signal<Bodega[]>([]);
  readonly articulosCatalogo = signal<Articulo[]>([]);
  readonly responsablesPorBodega = signal<ReadonlyMap<string, string>>(new Map());
  readonly cargandoBodegas = signal(false);
  readonly errorBodegas = signal<string | null>(null);
  readonly guardandoCatalogo = signal(false);
  readonly bodegasActualizando = signal<ReadonlySet<string>>(new Set());
  readonly agenciasActualizando = signal<ReadonlySet<string>>(new Set());
  readonly mensajeCatalogo = signal<string | null>(null);
  readonly errorCatalogo = signal<string | null>(null);

  readonly muestraGuardarCuenta = computed(
    () => this.activeSection() === 'perfil' || this.activeSection() === 'seguridad'
  );

  readonly muestraGuardarFlujos = computed(() => {
    if (!this.canConfigurarFlujos()) return false;
    const s = this.activeSection();
    return s === 'plazos' || s === 'aprobaciones' || s === 'notificaciones';
  });

  readonly agenciaConfigUuid = signal<string>('');
  /** Agencia del reporte PDF (`todas` = sin filtro). */
  readonly reporteAgenciaUuid = signal<string>('todas');
  readonly generandoReporte = signal(false);
  readonly cargandoAgenciaConfig = signal(false);
  readonly guardandoAgenciaConfig = signal(false);

  readonly categoriasApi = signal<Categoria[]>([]);
  readonly subcategoriasApi = signal<Subcategoria[]>([]);
  readonly cargandoCategorias = signal(false);
  readonly errorCategorias = signal<string | null>(null);
  readonly filtroAgenciaCategorias = signal<string>('');

  nuevaCategoria = { nombre: '' };
  readonly formatosIcono = FORMATOS_ICONO;
  /** Icono elegido para la categoría que se va a crear, ya convertido. */
  readonly iconoNuevaCategoria = signal<string | null>(null);
  /** Uuid de la categoría cuyo icono se está guardando. */
  readonly guardandoIcono = signal<string | null>(null);
  nuevaSubcategoria = { nombre: '', categoria_uuid: '' };


  readonly agenciaFilterOptions = computed((): UiSelectOption[] =>
    this.agenciasCatalogo().map((a) => ({
      value: a.uuid,
      label: a.codigo?.trim() ? `${a.codigo} — ${a.nombre}` : a.nombre,
    }))
  );

  /** En categorías, bodeguero solo ve (y puede elegir) su agencia. */
  readonly agenciaFilterOptionsCategorias = computed((): UiSelectOption[] => {
    const opts = this.agenciaFilterOptions();
    if (this.auth.isAdmin()) return opts;
    const propia = this.auth.agenciaUuid();
    return opts.filter((o) => o.value === propia);
  });

  readonly categoriasSinAcceso = signal(false);
  readonly mensajeAgenciaSinAcceso =
    'No posee acceso a la información de esta agencia.';

  readonly reporteAgenciaOptions = computed((): UiSelectOption[] => [
    { value: 'todas', label: 'Todas las agencias' },
    ...this.agenciaFilterOptions(),
  ]);

  readonly categoriaOptions = computed((): UiSelectOption[] => [
    { value: '', label: 'Seleccionar…' },
    ...this.categoriasApi().map((c) => ({ value: c.uuid, label: c.nombre })),
  ]);

  readonly categoriasConSubs = computed(() => {
    const subs = this.subcategoriasApi();
    return this.categoriasApi().map((c) => ({
      ...c,
      mascara: mascaraDeIcono(c.icono_url),
      trazo: TRAZO_CATEGORIA[iconoDeCategoria(c.nombre)],
      subcategorias: subs.filter((s) => s.categoria_uuid === c.uuid),
    }));
  });

  plazos = {
    maximoDias: 30,
    alertaDias: 7,
  };

  /** Límite de equipos en POST cabecera + líneas (por agencia). */
  maxEquiposPorSolicitud = 3;

  aprobaciones = signal<AprobacionesConfig>({
    autoAprobacion: true,
    requerirMotivo: true,
    multiplesEquipos: true,
    notificarCliente: true,
  });

  readonly configGroups: ConfigGroupDef[] = [
    {
      id: 'cuenta',
      label: 'Cuenta',
      ariaLabel: 'Mi cuenta',
      tabs: [
        { id: 'perfil', label: 'Perfil' },
        { id: 'seguridad', label: 'Seguridad' },
      ],
    },
    {
      id: 'bodega',
      label: 'Bodega',
      ariaLabel: 'Bodega',
      tabs: [
        { id: 'bodegas', label: 'Bodegas y agencias' },
        { id: 'categorias', label: 'Categorías' },
      ],
    },
    {
      id: 'qr',
      label: 'QR',
      ariaLabel: 'Códigos QR',
      tabs: [{ id: 'qr', label: 'Generación de QR' }],
    },
    {
      id: 'flujos',
      label: 'Flujos',
      ariaLabel: 'Flujos de trabajo',
      tabs: [
        { id: 'aprobaciones', label: 'Aprobaciones' },
        { id: 'notificaciones', label: 'Notificaciones' },
        { id: 'plazos', label: 'Plazos y vencimientos' },
      ],
    },
    {
      id: 'sistema',
      label: 'Sistema',
      ariaLabel: 'Sistema',
      tabs: [
        { id: 'usuarios', label: 'Usuarios y roles' },
        { id: 'organizacion', label: 'Líderes y equipos' },
        { id: 'reportar', label: 'Reportar datos' },
        { id: 'peligro', label: 'Zona de peligro', danger: true },
      ],
    },
  ];

  readonly accesosRapidos: AccesoRapido[] = [
    { grupo: 'qr', seccion: 'qr', label: 'Generador QR', desc: 'Etiquetas para equipos' },
    { grupo: 'sistema', seccion: 'usuarios', label: 'Usuarios y roles', desc: 'Gestión de accesos' },
    { grupo: 'flujos', seccion: 'aprobaciones', label: 'Aprobaciones', desc: 'Flujo de solicitudes' },
    { grupo: 'flujos', seccion: 'plazos', label: 'Plazos', desc: `${30} días máx.` },
    { grupo: 'sistema', seccion: 'peligro', label: 'Zona de peligro', desc: 'Acciones irreversibles' },
  ];

  readonly bodegas = computed((): BodegaRow[] => {
    const agenciasByUuid = new Map(this.agenciasCatalogo().map((a) => [a.uuid, a]));
    const responsables = this.responsablesPorBodega();
    const conteoEquipos = new Map<string, number>();
    for (const art of this.articulosCatalogo()) {
      conteoEquipos.set(art.bodega_uuid, (conteoEquipos.get(art.bodega_uuid) ?? 0) + 1);
    }

    const rows = this.bodegasCatalogo().map((b): BodegaRow => {
      const ag = agenciasByUuid.get(b.agencia_uuid);
      return {
        id: b.uuid,
        nombre: b.nombre,
        agencia: ag ? `${ag.codigo}` : b.agencia_uuid.slice(0, 8),
        agenciaUuid: b.agencia_uuid,
        direccion: (b.direccion ?? '').trim() || '—',
        responsable: responsables.get(b.uuid) ?? '—',
        equipos: conteoEquipos.get(b.uuid) ?? 0,
        estado: b.activa ? 'activa' : 'inactiva',
      };
    });

    const q = this.busqueda().trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (b) =>
        b.nombre.toLowerCase().includes(q) ||
        b.agencia.toLowerCase().includes(q) ||
        b.direccion.toLowerCase().includes(q) ||
        b.responsable.toLowerCase().includes(q)
    );
  });

  readonly usuariosFiltrados = computed((): UsuarioRow[] => {
    const q = this.busqueda().trim().toLowerCase();
    const lista = this.usuarios();
    if (!q || this.activeSection() !== 'usuarios') return lista;
    return lista.filter(
      (u) =>
        u.nombre.toLowerCase().includes(q) ||
        u.correo.toLowerCase().includes(q) ||
        this.labelRol(u.rolNombre).toLowerCase().includes(q)
    );
  });

  /** Listado predictivo del buscador (secciones, usuarios, bodegas, agencias). */
  readonly sugerenciasBusqueda = computed((): SugerenciaBusquedaCfg[] => {
    const q = this.busqueda().trim().toLowerCase();
    if (q.length < 1) return [];

    const sugerencias: SugerenciaBusquedaCfg[] = [];

    for (const g of this.configGroups) {
      for (const tab of g.tabs) {
        if (sugerencias.filter((s) => s.tipo === 'seccion').length >= 4) break;
        const hit =
          tab.label.toLowerCase().includes(q) ||
          g.label.toLowerCase().includes(q) ||
          tab.id.toLowerCase().includes(q);
        if (!hit) continue;
        sugerencias.push({
          id: `sec-${g.id}-${tab.id}`,
          tipo: 'seccion',
          titulo: tab.label,
          subtitulo: g.label,
          grupo: g.id,
          seccion: tab.id,
        });
      }
    }

    for (const u of this.usuarios()) {
      if (sugerencias.filter((s) => s.tipo === 'usuario').length >= 4) break;
      const hit =
        u.nombre.toLowerCase().includes(q) ||
        u.correo.toLowerCase().includes(q) ||
        this.labelRol(u.rolNombre).toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `usr-${u.id}`,
        tipo: 'usuario',
        titulo: u.nombre,
        subtitulo: `${u.rolNombre} · ${u.correo}`,
        usuarioId: u.id,
      });
    }

    for (const b of this.bodegasCatalogo()) {
      if (sugerencias.filter((s) => s.tipo === 'bodega').length >= 3) break;
      const ag = this.agenciasCatalogo().find((a) => a.uuid === b.agencia_uuid);
      const hit =
        b.nombre.toLowerCase().includes(q) ||
        (ag?.nombre ?? '').toLowerCase().includes(q) ||
        (ag?.codigo ?? '').toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `bd-${b.uuid}`,
        tipo: 'bodega',
        titulo: b.nombre,
        subtitulo: ag
          ? `${ag.codigo?.trim() || ag.nombre} · ${b.activa ? 'Activa' : 'Inactiva'}`
          : b.activa
            ? 'Activa'
            : 'Inactiva',
        bodegaId: b.uuid,
      });
    }

    for (const ag of this.agenciasCatalogo()) {
      if (sugerencias.filter((s) => s.tipo === 'agencia').length >= 2) break;
      const hit =
        ag.nombre.toLowerCase().includes(q) ||
        (ag.codigo ?? '').toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `ag-${ag.uuid}`,
        tipo: 'agencia',
        titulo: ag.nombre,
        subtitulo: ag.codigo?.trim() || 'Agencia',
        agenciaUuid: ag.uuid,
      });
    }

    return sugerencias.slice(0, 8);
  });

  readonly stats = computed(() => {
    const todas = this.bodegasCatalogo();
    const listaUsuarios = this.usuarios();
    const administradores = listaUsuarios.filter((u) => esCodigoAdmin(u.rol)).length;
    return {
      usuarios: listaUsuarios.length,
      administradores,
      bodegas: todas.length,
      bodegasActivas: todas.filter((b) => b.activa).length,
      equipos: this.articulosCatalogo().length,
      plazosMax: this.plazos.maximoDias,
      alertaDias: this.plazos.alertaDias,
    };
  });

  readonly porAgenciaBodega = computed(() => {
    const agencias = this.agenciasCatalogo().filter((a) => a.activa);
    const conteo = new Map<string, number>();
    for (const art of this.articulosCatalogo()) {
      conteo.set(art.agencia_uuid, (conteo.get(art.agencia_uuid) ?? 0) + 1);
    }

    const rows = agencias.map((ag) => ({
      id: ag.uuid,
      label: ag.codigo?.trim() || ag.nombre.slice(0, 8),
      count: conteo.get(ag.uuid) ?? 0,
    }));
    const max = Math.max(...rows.map((a) => a.count), 1);
    const maxCount = Math.max(...rows.map((a) => a.count), 0);
    return rows.map((a) => ({
      ...a,
      pct: Math.round((a.count / max) * 100),
      highlight: a.count === maxCount && a.count > 0,
    }));
  });

  readonly tabsActivos = computed(() => {
    const group = this.configGroups.find((g) => g.id === this.activeGroup());
    return group?.tabs ?? [];
  });

  readonly tituloGrupo = computed(() => {
    const map: Record<ConfigGroup, string> = {
      dashboard: 'Configuración',
      cuenta: 'Mi cuenta',
      bodega: 'Bodega',
      qr: 'Códigos QR',
      flujos: 'Flujos de trabajo',
      sistema: 'Sistema',
    };
    return map[this.activeGroup()];
  });

  readonly subtituloSeccion = computed(() => {
    const tab = this.tabsActivos().find((t) => t.id === this.activeSection());
    return tab?.label ?? '';
  });

  setGrupo(grupo: ConfigGroup): void {
    if (grupo === 'dashboard') {
      this.irAPanelPrincipal(true);
      return;
    }
    const def = this.configGroups.find((g) => g.id === grupo);
    if (!def?.tabs.length) return;
    this.aplicarEstadoInterno(def.id, def.tabs[0].id, true);
  }

  irA(grupo: ConfigGroup, seccion: ConfigSection): void {
    if (grupo === 'dashboard') {
      this.irAPanelPrincipal(true);
      return;
    }
    this.aplicarEstadoInterno(grupo, seccion, true);
  }

  onBusquedaInput(value: string): void {
    this.busqueda.set(value);
    this.sugerenciasAbiertas.set(value.trim().length > 0);
    if (value.trim().length > 0 && this.usuarios().length === 0 && this.canGestionarUsuarios()) {
      this.cargarUsuarios();
    }
  }

  onBusquedaFocus(): void {
    if (this.busqueda().trim().length > 0) {
      this.sugerenciasAbiertas.set(true);
    }
  }

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent): void {
    const target = event.target as HTMLElement | null;
    if (!target?.closest('.inv-toolbar__search')) {
      this.sugerenciasAbiertas.set(false);
    }
  }

  seleccionarSugerencia(s: SugerenciaBusquedaCfg): void {
    this.sugerenciasAbiertas.set(false);

    if (s.tipo === 'seccion' && s.grupo && s.seccion) {
      this.busqueda.set('');
      this.irA(s.grupo, s.seccion);
      return;
    }

    if (s.tipo === 'usuario' && s.usuarioId) {
      this.irA('sistema', 'usuarios');
      const u = this.usuarios().find((item) => item.id === s.usuarioId);
      this.busqueda.set(u?.correo || u?.nombre || '');
      return;
    }

    if (s.tipo === 'bodega' && s.bodegaId) {
      this.irA('bodega', 'bodegas');
      const b = this.bodegasCatalogo().find((item) => item.uuid === s.bodegaId);
      this.busqueda.set(b?.nombre ?? '');
      return;
    }

    if (s.tipo === 'agencia' && s.agenciaUuid) {
      this.irA('bodega', 'bodegas');
      const ag = this.agenciasCatalogo().find((a) => a.uuid === s.agenciaUuid);
      this.busqueda.set(ag?.codigo?.trim() || ag?.nombre || '');
    }
  }

  aceptarPrimeraSugerencia(): void {
    const primera = this.sugerenciasBusqueda()[0];
    if (primera) this.seleccionarSugerencia(primera);
  }

  labelTipoSugerencia(tipo: TipoSugerenciaCfg): string {
    const map: Record<TipoSugerenciaCfg, string> = {
      seccion: 'Sección',
      usuario: 'Usuario',
      bodega: 'Bodega',
      agencia: 'Agencia',
    };
    return map[tipo];
  }

  setSeccion(id: ConfigSection): void {
    this.activeSection.set(id);
    this.mensajeCatalogo.set(null);
    this.errorCatalogo.set(null);
    if (id === 'usuarios') this.cargarUsuarios();
    if (id === 'organizacion') this.cargarOrganizacion();
    if (id === 'bodegas') this.cargarBodegas();
    if (id === 'categorias') this.cargarCategorias();
    if (id === 'plazos' || id === 'aprobaciones' || id === 'notificaciones' || id === 'peligro') {
      this.cargarAgenciaConfig();
    }
    if (id === 'perfil' || id === 'seguridad') this.cargarMiPerfil();
  }

  /**
   * Líderes y cuadrillas van juntos: la tabla de cuadrillas muestra su líder y
   * el selector de alta necesita los activos, así que pedirlos por separado
   * dejaría la pantalla a medias durante un instante.
   *
   * Se piden **todos**, no solo los activos: esta pantalla existe justamente
   * para poder reactivar a un líder apagado o desarchivar una cuadrilla.
   */
  cargarOrganizacion(): void {
    if (this.organizacionReqEnVuelo) return;
    this.organizacionReqEnVuelo = true;
    this.cargandoOrganizacion.set(true);
    this.errorOrganizacion.set(null);
    // Los usuarios entran en el mismo forkJoin y no por su lado: los candidatos
    // a líder salen de cruzarlos con los líderes, y si llegaran después el
    // cajón diría «no hay usuarios disponibles» mientras aún se cargan.
    forkJoin({
      lideres: this.liderApi.listar(),
      cuadrillas: this.cuadrillaApi.listar(),
      usuarios: this.usuarioApi.listar(),
    })
      .pipe(
        finalize(() => {
          this.organizacionReqEnVuelo = false;
          this.cargandoOrganizacion.set(false);
        }),
      )
      .subscribe({
        next: ({ lideres, cuadrillas, usuarios }) => {
          this.lideres.set(lideres);
          this.cuadrillas.set(cuadrillas);
          this.usuarios.set(usuarios.map((u) => this.toUsuarioRow(u)));
        },
        error: (err) => this.errorOrganizacion.set(this.parseApiError(err)),
      });
  }

  /**
   * Sin líderes activos no se puede crear una cuadrilla, así que en un sistema
   * recién instalado el botón abre directamente el formulario que sí se puede
   * completar. Abrirlo en «cuadrilla» sería ofrecer un callejón sin salida.
   */
  abrirDrawerOrganizacion(tipo: OrganizacionDrawerTipo): void {
    this.cuadrillaEditando.set(null);
    this.liderAReactivar.set(null);
    this.tipoCreacionOrganizacion.set(
      this.lideresActivos().length === 0 ? 'lider' : tipo,
    );
    this.mostrarDrawerOrganizacion.set(true);
  }

  editarCuadrilla(cuadrilla: CuadrillaApi): void {
    this.liderAReactivar.set(null);
    this.cuadrillaEditando.set(cuadrilla);
    this.mostrarDrawerOrganizacion.set(true);
  }

  cerrarDrawerOrganizacion(): void {
    this.mostrarDrawerOrganizacion.set(false);
    this.cuadrillaEditando.set(null);
    this.liderAReactivar.set(null);
  }

  onLiderCreado(lider: LiderApi): void {
    // Habilitar un líder crea también su cuadrilla, así que no basta con
    // insertar la fila: hay que releer para que aparezcan las dos cosas.
    this.notificarExito(`${lider.usuario_nombre ?? 'El líder'} ya puede recibir equipos.`);
    this.cargarOrganizacion();
  }

  onCuadrillaCreada(cuadrilla: CuadrillaApi): void {
    this.notificarExito(`Equipo «${cuadrilla.nombre}» creado.`);
    // Se recarga en vez de parchear la lista en local, como ya hace
    // `onLiderCreado`. El líder lleva DOS contadores: `cantidad_cuadrillas`
    // sirve para mostrar y `cantidad_cuadrillas_activas` para decidir si al
    // reactivarlo hay que pedirle equipo. Parchear solo el primero dejaba el
    // segundo rancio, y el aviso del cajón acababa mintiendo.
    this.cargarOrganizacion();
  }

  onCuadrillaActualizada(cuadrilla: CuadrillaApi): void {
    this.notificarExito('Equipo actualizado.');
    // Archivar cambia `cantidad_cuadrillas_activas`, que antes no se tocaba.
    this.cargarOrganizacion();
  }

  /**
   * El backend responde 409 si alguna de sus cuadrillas todavía tiene gente, y
   * el mensaje ya nombra cuáles. Aquí no se replica esa comprobación: sería una
   * segunda verdad que puede quedar desfasada respecto a la de la base.
   *
   * Por eso se pregunta al backend ANTES de pedir confirmación: confirmar algo
   * que va a fallar es hacerle perder el tiempo al usuario dos veces.
   */
  desactivarLider(lider: LiderApi): void {
    const conGente = this.cuadrillas().filter(
      (c) => c.lider_uuid === lider.uuid && c.cantidad_integrantes > 0,
    );
    if (conGente.length > 0) {
      void Swal.fire({
        icon: 'info',
        title: 'Primero hay que traspasar sus equipos',
        html:
          `${lider.usuario_nombre ?? 'Este líder'} todavía dirige ` +
          `<strong>${conGente.map((c) => c.nombre).join(', ')}</strong>. ` +
          'Si lo desactivas ahora, sus artículos quedarían sin nadie que pueda moverlos. ' +
          'Usa «Traspasar» en cada equipo y vuelve.',
        confirmButtonText: 'Entendido',
      });
      return;
    }

    const vacias = this.cuadrillas().filter(
      (c) => c.lider_uuid === lider.uuid && c.cantidad_integrantes === 0 && c.activa,
    );
    if (vacias.length > 0) {
      void this.resolverCuadrillasVacias(lider, vacias);
      return;
    }

    void Swal.fire({
      icon: 'warning',
      title: `¿Desactivar a ${lider.usuario_nombre ?? 'este líder'}?`,
      text: 'Perderá el acceso. Podrás volver a habilitarlo cuando quieras.',
      showCancelButton: true,
      confirmButtonText: 'Desactivar',
      cancelButtonText: 'Cancelar',
    }).then((res) => {
      if (!res.isConfirmed) return;
      this.apagarLider(lider);
    });
  }

  /**
   * Las cuadrillas vacías no bloquean la baja ni desaparecen: siguen saliendo
   * en la lista, con su líder marcado «Desactivado». Así que aquí no hay
   * ninguna garantía que imponer — solo un aviso, para que nadie las olvide.
   *
   * Por eso «Dejarlo por ahora» es una opción de verdad y no una trampa: el
   * traspaso está disponible en cualquier momento desde su propia fila, y
   * obligar a resolverlo justo en este instante sería friccion sin motivo.
   */
  private async resolverCuadrillasVacias(
    lider: LiderApi,
    vacias: CuadrillaApi[],
  ): Promise<void> {
    const destinos = this.lideresActivos().filter(
      (l) => l.uuid !== lider.uuid && l.agencia_uuid === lider.agencia_uuid,
    );

    for (let i = 0; i < vacias.length; i++) {
      const c = vacias[i];
      const opciones: Record<string, string> = {
        posponer: 'Dejarlo por ahora',
        archivar: 'Archivarlo',
      };
      for (const d of destinos) {
        opciones[d.uuid] = `Traspasarlo a ${d.usuario_nombre ?? d.usuario_correo}`;
      }

      const res = await Swal.fire({
        title: `«${c.nombre}» está vacío`,
        text:
          `${lider.usuario_nombre ?? 'El líder'} se va y este equipo no tiene ` +
          'integrantes. Seguirá en la lista aunque no hagas nada.' +
          (vacias.length > 1 ? `  (${i + 1} de ${vacias.length})` : ''),
        input: 'select',
        inputOptions: opciones,
        inputValue: 'posponer',
        showCancelButton: true,
        confirmButtonText: 'Continuar',
        cancelButtonText: 'Cancelar la baja',
      });
      if (!res.isConfirmed) return;

      const eleccion = String(res.value ?? 'posponer');
      if (eleccion === 'posponer') continue;

      const peticion =
        eleccion === 'archivar'
          ? this.cuadrillaApi.actualizar(c.uuid, { nombre: c.nombre, activa: false })
          : this.cuadrillaApi.traspasar(c.uuid, eleccion);

      try {
        await firstValueFrom(peticion);
      } catch (err) {
        this.notificarError(this.parseApiError(err));
        this.cargarOrganizacion();
        return;
      }
    }

    this.apagarLider(lider);
  }

  private apagarLider(lider: LiderApi): void {
    this.liderApi.desactivar(lider.uuid).subscribe({
      next: (r) => {
        this.notificarExito(r.detail);
        this.cargarOrganizacion();
      },
      error: (err) => {
        this.notificarError(this.parseApiError(err));
        this.cargarOrganizacion();
      },
    });
  }

  /**
   * Quien vuelve conservando sus cuadrillas se reactiva de un clic. Quien
   * vuelve **sin ninguna** —le traspasaron la última antes de apagarlo— tiene
   * que recibir una, así que se abre el cajón a elegirla: preferentemente una
   * que ya exista, y solo se crea una nueva si no hay ninguna disponible.
   */
  /** Si la CUENTA del líder está apagada, reactivar su ficha no sirve de nada.
   *
   * Son dos interruptores distintos y la lista solo pintaba uno. Con la cuenta
   * apagada el líder no puede entrar aunque su ficha esté encendida, así que
   * el botón se ofrecía y siempre acababa en error. Se cruza con `usuarios()`,
   * que viaja en el mismo `forkJoin` que `lideres()`.
   */
  cuentaApagada(lider: LiderApi): boolean {
    const cuenta = this.usuarios().find((u) => u.id === lider.usuario_uuid);
    return cuenta ? !cuenta.activo : false;
  }

  /**
   * Volver sin equipo es válido, así que aquí se pregunta, no se obliga.
   *
   * Antes, un líder con cero equipos activos no se podía reactivar sin darle
   * uno, y las únicas salidas eran inventarle uno vacío o quitárselo a quien
   * se hizo cargo mientras no estaba —dejándole a ÉL en cero—. Como un equipo
   * con gente nunca queda suelto, que alguien vuelva sin ninguno solo
   * significa que su gente ya está a salvo con otro líder.
   *
   * Mismo patrón que el diálogo de equipos vacíos al desactivar: se avisa de
   * lo que es raro y se bloquea solo lo que rompe.
   */
  reactivarLider(lider: LiderApi): void {
    if (lider.cantidad_cuadrillas_activas === 0) {
      void this.preguntarPorSuEquipo(lider);
      return;
    }
    this.enviarReactivacion(lider);
  }

  private async preguntarPorSuEquipo(lider: LiderApi): Promise<void> {
    const quien = lider.usuario_nombre ?? 'Este líder';
    const res = await Swal.fire({
      icon: 'question',
      title: `${quien} vuelve sin equipo`,
      text:
        'Puedes asignarle uno ahora o dejarlo para más adelante. Sin equipo ' +
        'podrá entrar al sistema, pero no tendrá a nadie a cargo.',
      showDenyButton: true,
      showCancelButton: true,
      confirmButtonText: 'Asignarle un equipo',
      denyButtonText: 'Reactivarlo sin equipo',
      cancelButtonText: 'Cancelar',
    });
    if (res.isConfirmed) {
      this.cuadrillaEditando.set(null);
      this.liderAReactivar.set(lider);
      this.mostrarDrawerOrganizacion.set(true);
      return;
    }
    if (res.isDenied) this.enviarReactivacion(lider);
  }

  private enviarReactivacion(lider: LiderApi): void {
    this.liderApi.crear({ usuario_uuid: lider.usuario_uuid }).subscribe({
      next: () => {
        this.notificarExito(`${lider.usuario_nombre ?? 'El líder'} vuelve a estar activo.`);
        this.cargarOrganizacion();
      },
      error: (err) => this.notificarError(this.parseApiError(err)),
    });
  }

  /**
   * Traspasar es la salida que el 409 de desactivar pide, y sin ella la regla
   * de negocio no se puede cumplir desde la interfaz. Se ofrecen solo líderes
   * activos de la misma agencia, que es lo que el backend acepta.
   */
  traspasarCuadrilla(cuadrilla: CuadrillaApi): void {
    const destinos = this.lideresActivos().filter(
      (l) => l.uuid !== cuadrilla.lider_uuid && l.agencia_uuid === cuadrilla.agencia_uuid,
    );
    if (destinos.length === 0) {
      void Swal.fire({
        icon: 'info',
        title: 'No hay a quién traspasarla',
        text: 'Hace falta otro líder activo de la misma agencia. Habilita uno primero.',
        confirmButtonText: 'Entendido',
      });
      return;
    }

    const opciones: Record<string, string> = {};
    for (const l of destinos) opciones[l.uuid] = l.usuario_nombre ?? l.usuario_correo ?? l.uuid;

    void Swal.fire({
      title: `Traspasar «${cuadrilla.nombre}»`,
      text: `Pasarán ${cuadrilla.cantidad_integrantes} integrante(s) con sus artículos. Nadie cambia de manos: solo quién los dirige.`,
      input: 'select',
      inputOptions: opciones,
      inputPlaceholder: 'Elige el nuevo líder',
      showCancelButton: true,
      confirmButtonText: 'Traspasar',
      cancelButtonText: 'Cancelar',
      inputValidator: (v) => (v ? null : 'Elige a quién se lo traspasas'),
    }).then((res) => {
      if (!res.isConfirmed || !res.value) return;
      this.cuadrillaApi.traspasar(cuadrilla.uuid, String(res.value)).subscribe({
        next: () => {
          this.notificarExito(`«${cuadrilla.nombre}» traspasado.`);
          this.cargarOrganizacion();
        },
        error: (err) => this.notificarError(this.parseApiError(err)),
      });
    });
  }

  cargarBodegas(): void {
    if (this.bodegasReqEnVuelo) return;
    this.bodegasReqEnVuelo = true;
    this.cargandoBodegas.set(true);
    this.errorBodegas.set(null);

    forkJoin({
      bodegas: this.bodegaApi.listar(),
      agencias: this.agenciaApi.listar(),
      articulos: this.articuloApi.listar().pipe(catchError(() => of([] as Articulo[]))),
      usuarios: this.usuarioApi.listar().pipe(catchError(() => of([] as UsuarioApi[]))),
    })
      .pipe(
        finalize(() => {
          this.bodegasReqEnVuelo = false;
          this.cargandoBodegas.set(false);
          this.intentarEncenderDashboard();
        }),
      )
      .subscribe({
        next: ({ bodegas, agencias, articulos, usuarios }) => {
          this.bodegasCatalogo.set(bodegas);
          this.agenciasCatalogo.set(agencias);
          this.articulosCatalogo.set(articulos);
          this.responsablesPorBodega.set(mapearResponsablesBodega(usuarios));
        },
        error: (err) => this.errorBodegas.set(this.parseApiError(err)),
      });
  }

  cargarCategorias(): void {
    if (this.cargandoCategorias()) return;
    this.cargandoCategorias.set(true);
    this.errorCategorias.set(null);
    this.categoriasSinAcceso.set(false);

    const ensureAgencias$ =
      this.agenciasCatalogo().length > 0
        ? of(this.agenciasCatalogo())
        : this.agenciaApi.listar();

    ensureAgencias$
      .pipe(
        switchMap((agencias) => {
          this.agenciasCatalogo.set(agencias);
          const propia = this.auth.agenciaUuid();
          let uuid =
            this.filtroAgenciaCategorias() ||
            propia ||
            (this.auth.isAdmin() ? agencias[0]?.uuid : '') ||
            '';
          if (!this.auth.isAdmin()) {
            uuid = propia || '';
          }
          if (uuid && this.filtroAgenciaCategorias() !== uuid) {
            this.filtroAgenciaCategorias.set(uuid);
          }
          if (!this.auth.isAdmin() && this.filtroAgenciaCategorias() && this.filtroAgenciaCategorias() !== propia) {
            this.categoriasSinAcceso.set(true);
            this.categoriasApi.set([]);
            this.subcategoriasApi.set([]);
            return of({ categorias: [] as Categoria[], subcategorias: [] as Subcategoria[] });
          }
          if (!uuid) {
            return of({ categorias: [] as Categoria[], subcategorias: [] as Subcategoria[] });
          }
          return forkJoin({
            categorias: this.categoriaApi.listarCategorias({ agenciaUuid: uuid }),
            subcategorias: this.categoriaApi.listarSubcategorias({ agenciaUuid: uuid }),
          });
        }),
        finalize(() => this.cargandoCategorias.set(false))
      )
      .subscribe({
        next: ({ categorias, subcategorias }) => {
          if (this.categoriasSinAcceso()) return;
          this.categoriasApi.set(categorias);
          this.subcategoriasApi.set(subcategorias);
        },
        error: (err) => this.errorCategorias.set(this.parseApiError(err)),
      });
  }

  onFiltroAgenciaCategorias(uuid: string): void {
    this.filtroAgenciaCategorias.set(uuid);
    if (!this.auth.isAdmin() && uuid !== this.auth.agenciaUuid()) {
      this.categoriasSinAcceso.set(true);
      this.categoriasApi.set([]);
      this.subcategoriasApi.set([]);
      this.errorCategorias.set(null);
      return;
    }
    this.categoriasSinAcceso.set(false);
    this.cargarCategorias();
  }

  abrirDrawerCatalogo(tipo: CatalogoDrawerTipo = 'bodega'): void {
    if (!this.canGestionarUsuarios()) return;
    this.bodegaEditando.set(null);
    this.agenciaEditando.set(null);
    this.tipoCreacionCatalogo.set(tipo);
    this.errorCatalogo.set(null);
    this.mensajeCatalogo.set(null);
    this.mostrarDrawerCatalogo.set(true);
  }

  editarBodega(bodegaUuid: string): void {
    if (!this.canGestionarUsuarios()) return;
    const bodega = this.bodegasCatalogo().find((item) => item.uuid === bodegaUuid);
    if (!bodega) return;
    this.agenciaEditando.set(null);
    this.bodegaEditando.set(bodega);
    this.errorCatalogo.set(null);
    this.mensajeCatalogo.set(null);
    this.mostrarDrawerCatalogo.set(true);
  }

  cerrarDrawerCatalogo(): void {
    this.mostrarDrawerCatalogo.set(false);
    this.bodegaEditando.set(null);
    this.agenciaEditando.set(null);
  }

  onBodegaCreada(creada: Bodega): void {
    this.bodegasCatalogo.update((list) => [...list, creada]);
    this.notificarExito(`Bodega «${creada.nombre}» creada.`);
  }

  onBodegaActualizada(actualizada: Bodega): void {
    this.bodegasCatalogo.update((list) =>
      list.map((item) => (item.uuid === actualizada.uuid ? actualizada : item))
    );
    this.notificarExito(`Bodega «${actualizada.nombre}» actualizada.`);
  }

  estaBodegaActualizando(bodegaUuid: string): boolean {
    return this.bodegasActualizando().has(bodegaUuid);
  }

  toggleActivoBodega(bodegaUuid: string): void {
    if (!this.canGestionarUsuarios()) return;
    if (this.estaBodegaActualizando(bodegaUuid)) return;

    const bodega = this.bodegasCatalogo().find((item) => item.uuid === bodegaUuid);
    if (!bodega) return;

    this.errorCatalogo.set(null);
    this.mensajeCatalogo.set(null);
    this.bodegasActualizando.update((set) => new Set([...set, bodegaUuid]));

    this.bodegaApi
      .actualizar(bodega.uuid, {
        nombre: bodega.nombre,
        agencia_uuid: bodega.agencia_uuid,
        activa: !bodega.activa,
        direccion: bodega.direccion ?? null,
      })
      .pipe(
        finalize(() =>
          this.bodegasActualizando.update((set) => {
            const next = new Set(set);
            next.delete(bodegaUuid);
            return next;
          })
        )
      )
      .subscribe({
        next: (actualizada) => {
          this.bodegasCatalogo.update((list) =>
            list.map((item) => (item.uuid === actualizada.uuid ? actualizada : item))
          );
          this.notificarExito(
            `Bodega «${actualizada.nombre}» ${actualizada.activa ? 'activada' : 'desactivada'}.`
          );
        },
        error: (err) => this.notificarError(this.parseApiError(err)),
      });
  }

  onAgenciaCreada(creada: AgenciaApi): void {
    this.agenciasCatalogo.update((list) => [...list, creada]);
    this.notificarExito(`Agencia «${creada.codigo}» creada.`);
  }

  editarAgencia(agenciaUuid: string): void {
    if (!this.canGestionarUsuarios()) return;
    const agencia = this.agenciasCatalogo().find((item) => item.uuid === agenciaUuid);
    if (!agencia) return;
    this.bodegaEditando.set(null);
    this.agenciaEditando.set(agencia);
    this.errorCatalogo.set(null);
    this.mensajeCatalogo.set(null);
    this.mostrarDrawerCatalogo.set(true);
  }

  onAgenciaActualizada(actualizada: AgenciaApi): void {
    this.agenciasCatalogo.update((list) =>
      list.map((item) => (item.uuid === actualizada.uuid ? actualizada : item))
    );
    this.notificarExito(`Agencia «${actualizada.codigo}» actualizada.`);
  }

  estaAgenciaActualizando(agenciaUuid: string): boolean {
    return this.agenciasActualizando().has(agenciaUuid);
  }

  toggleActivoAgencia(agenciaUuid: string): void {
    if (!this.canGestionarUsuarios()) return;
    if (this.estaAgenciaActualizando(agenciaUuid)) return;

    const agencia = this.agenciasCatalogo().find((item) => item.uuid === agenciaUuid);
    if (!agencia) return;

    this.errorCatalogo.set(null);
    this.mensajeCatalogo.set(null);
    this.agenciasActualizando.update((set) => new Set([...set, agenciaUuid]));

    this.agenciaApi
      .actualizar(agencia.uuid, {
        nombre: agencia.nombre,
        codigo: agencia.codigo,
        activa: !agencia.activa,
      })
      .pipe(
        finalize(() =>
          this.agenciasActualizando.update((set) => {
            const next = new Set(set);
            next.delete(agenciaUuid);
            return next;
          })
        )
      )
      .subscribe({
        next: (actualizada) => {
          this.agenciasCatalogo.update((list) =>
            list.map((item) => (item.uuid === actualizada.uuid ? actualizada : item))
          );
          this.notificarExito(
            `Agencia «${actualizada.codigo}» ${actualizada.activa ? 'activada' : 'desactivada'}.`
          );
        },
        error: (err) => this.notificarError(this.parseApiError(err)),
      });
  }

  crearCategoria(): void {
    if (!this.canGestionarUsuarios()) return;
    const nombre = this.nuevaCategoria.nombre.trim();
    const agenciaUuid = this.filtroAgenciaCategorias();
    if (!nombre || !agenciaUuid) {
      this.errorCategorias.set('Indica agencia y nombre de la categoría.');
      return;
    }
    this.guardandoCatalogo.set(true);
    this.errorCategorias.set(null);
    this.categoriaApi
      .crearCategoria({ nombre, agencia_uuid: agenciaUuid })
      .pipe(finalize(() => this.guardandoCatalogo.set(false)))
      .subscribe({
        next: (creada) => {
          this.categoriasApi.update((list) => [...list, creada]);
          this.nuevaCategoria = { nombre: '' };
          this.notificarExito(`Categoría «${creada.nombre}» creada.`);
          const icono = this.iconoNuevaCategoria();
          this.iconoNuevaCategoria.set(null);
          if (icono) this.guardarIcono(creada, icono);
        },
        error: (err) => this.errorCategorias.set(this.parseApiError(err)),
      });
  }

  async elegirIconoNuevaCategoria(evento: Event): Promise<void> {
    const icono = await this.leerIcono(evento);
    if (icono) this.iconoNuevaCategoria.set(icono);
  }

  async subirIcono(categoria: Categoria, evento: Event): Promise<void> {
    const icono = await this.leerIcono(evento);
    if (icono) this.guardarIcono(categoria, icono);
  }

  quitarIcono(categoria: Categoria): void {
    this.aplicarIcono(
      categoria,
      this.categoriaApi.quitarIcono(categoria.uuid),
      `«${categoria.nombre}» vuelve a su icono de siempre.`,
    );
  }

  private guardarIcono(categoria: Categoria, icono: string): void {
    this.aplicarIcono(
      categoria,
      this.categoriaApi.guardarIcono(categoria.uuid, icono),
      `Icono de «${categoria.nombre}» guardado.`,
    );
  }

  private aplicarIcono(
    categoria: Categoria,
    peticion: Observable<Categoria>,
    exito: string,
  ): void {
    this.guardandoIcono.set(categoria.uuid);
    peticion.pipe(finalize(() => this.guardandoIcono.set(null))).subscribe({
      next: (guardada) => {
        this.categoriasApi.update((list) =>
          list.map((c) => (c.uuid === guardada.uuid ? guardada : c)),
        );
        this.notificarExito(exito);
      },
      error: (err) => this.notificarError(this.parseApiError(err)),
    });
  }

  /** Convierte el archivo elegido. Si no sirve, avisa y devuelve null. */
  private async leerIcono(evento: Event): Promise<string | null> {
    const input = evento.target as HTMLInputElement;
    const archivo = input.files?.[0];
    // Sin vaciarlo, volver a elegir el mismo archivo no dispararía el evento.
    input.value = '';
    if (!archivo) return null;
    try {
      return await imagenAIcono(archivo);
    } catch (err) {
      this.notificarError(err instanceof Error ? err.message : 'No se pudo leer la imagen.');
      return null;
    }
  }

  crearSubcategoria(): void {
    if (!this.canGestionarUsuarios()) return;
    const nombre = this.nuevaSubcategoria.nombre.trim();
    const categoriaUuid = this.nuevaSubcategoria.categoria_uuid;
    if (!nombre || !categoriaUuid) {
      this.errorCategorias.set('Indica categoría y nombre de la subcategoría.');
      return;
    }
    this.guardandoCatalogo.set(true);
    this.errorCategorias.set(null);
    this.categoriaApi
      .crearSubcategoria({ nombre, categoria_uuid: categoriaUuid })
      .pipe(finalize(() => this.guardandoCatalogo.set(false)))
      .subscribe({
        next: (creada) => {
          this.subcategoriasApi.update((list) => [...list, creada]);
          this.nuevaSubcategoria = { nombre: '', categoria_uuid: categoriaUuid };
          this.notificarExito(`Subcategoría «${creada.nombre}» creada.`);
        },
        error: (err) => this.errorCategorias.set(this.parseApiError(err)),
      });
  }

  cargarMiPerfil(): void {
    if (this.cargandoPerfil()) return;
    this.cargandoPerfil.set(true);
    this.errorPerfil.set(null);
    this.mensajePerfil.set(null);

    forkJoin({
      me: this.authApi.me(),
      agencias: this.agenciaApi.listar(),
    })
      .pipe(finalize(() => this.cargandoPerfil.set(false)))
      .subscribe({
        next: ({ me, agencias }) => {
          this.perfilMe.set(me);
          this.agenciasCatalogo.set(agencias);
          this.perfilForm = {
            nombre: me.nombre,
            correo: me.correo,
          };
        },
        error: (err) => this.errorPerfil.set(this.parseApiError(err)),
      });
  }

  labelAgenciaUuid(uuid: string | null | undefined): string {
    if (!uuid) return 'Sin asignar';
    const agencia = this.agenciasCatalogo().find((a) => a.uuid === uuid);
    return agencia ? `${agencia.nombre} (${agencia.codigo})` : uuid;
  }

  rolDesdeMe(me: UsuarioMe | null): string {
    if (!me) return '';
    const raw = (me.rol_nombre ?? me.rol ?? '').trim();
    if (!raw) return this.auth.rolLabel();
    return raw;
  }

  toggleAprobacion(key: keyof AprobacionesConfig): void {
    if (key === 'multiplesEquipos') {
      const next = !this.aprobaciones().multiplesEquipos;
      this.aprobaciones.update((a) => ({ ...a, multiplesEquipos: next }));
      if (!next) this.maxEquiposPorSolicitud = 1;
      else if (this.maxEquiposPorSolicitud < 2) this.maxEquiposPorSolicitud = 3;
      return;
    }
    this.aprobaciones.update((a) => ({ ...a, [key]: !a[key] }));
  }

  onAgenciaConfigChange(uuid: string): void {
    this.agenciaConfigUuid.set(uuid);
    this.cargarAgenciaConfig(uuid);
  }

  cargarAgenciaConfig(forceUuid?: string): void {
    if (!this.canConfigurarFlujos()) return;
    const uuid =
      forceUuid ||
      this.agenciaConfigUuid() ||
      this.auth.agenciaUuid() ||
      this.agenciasCatalogo()[0]?.uuid ||
      '';
    if (!uuid) {
      if (this.agenciasCatalogo().length === 0) {
        this.agenciaApi.listar().subscribe({
          next: (ags) => {
            this.agenciasCatalogo.set(ags);
            const first = this.auth.agenciaUuid() || ags[0]?.uuid;
            if (first) this.cargarAgenciaConfig(first);
          },
        });
      }
      return;
    }

    this.agenciaConfigUuid.set(uuid);
    this.cargandoAgenciaConfig.set(true);
    this.agenciaApi
      .obtenerConfig(uuid)
      .pipe(finalize(() => this.cargandoAgenciaConfig.set(false)))
      .subscribe({
        next: (cfg) => this.aplicarAgenciaConfig(cfg),
        error: (err) => this.notificarError(this.parseApiError(err)),
      });
  }

  private aplicarAgenciaConfig(cfg: AgenciaConfigApi): void {
    this.plazos = {
      maximoDias: cfg.plazo_maximo_dias,
      alertaDias: cfg.alerta_vencimiento_dias,
    };
    this.maxEquiposPorSolicitud = cfg.max_equipos_por_solicitud;
    this.aprobaciones.update((a) => ({
      ...a,
      multiplesEquipos: cfg.max_equipos_por_solicitud > 1,
      notificarCliente: cfg.notificar_confirmacion_mail,
    }));
  }

  guardarAgenciaConfig(): void {
    if (!this.canConfigurarFlujos()) return;
    const uuid = this.agenciaConfigUuid();
    if (!uuid) {
      this.notificarError('Selecciona una agencia para guardar la configuración.');
      return;
    }

    const maxEquipos = this.aprobaciones().multiplesEquipos
      ? Math.max(2, Math.min(20, Number(this.maxEquiposPorSolicitud) || 3))
      : 1;
    const plazo = Math.max(1, Math.min(365, Number(this.plazos.maximoDias) || 30));
    const alerta = Math.max(0, Math.min(90, Number(this.plazos.alertaDias) || 7));

    this.guardandoAgenciaConfig.set(true);
    this.agenciaApi
      .actualizarConfig(uuid, {
        plazo_maximo_dias: plazo,
        alerta_vencimiento_dias: alerta,
        max_equipos_por_solicitud: maxEquipos,
        notificar_confirmacion_mail: this.aprobaciones().notificarCliente,
      })
      .pipe(finalize(() => this.guardandoAgenciaConfig.set(false)))
      .subscribe({
        next: (cfg) => {
          this.aplicarAgenciaConfig(cfg);
          this.notificarExito('Configuración de agencia guardada.');
        },
        error: (err) => this.notificarError(this.parseApiError(err)),
      });
  }

  labelRol(rol: string): string {
    return rol;
  }

  cargarUsuarios(): void {
    if (this.usuariosReqEnVuelo) return;
    this.usuariosReqEnVuelo = true;
    this.cargandoUsuarios.set(true);
    this.errorUsuarios.set(null);
    this.usuarioApi
      .listar()
      .pipe(
        finalize(() => {
          this.usuariosReqEnVuelo = false;
          this.cargandoUsuarios.set(false);
          this.intentarEncenderDashboard();
        }),
      )
      .subscribe({
        next: (lista) => this.usuarios.set(lista.map((u) => this.toUsuarioRow(u))),
        error: (err) => this.errorUsuarios.set(this.parseApiError(err)),
      });
  }

  /** Enciende el dashboard solo cuando terminaron las cargas iniciales. */
  private intentarEncenderDashboard(): void {
    if (this.bodegasReqEnVuelo) return;
    if (this.canGestionarUsuarios() && this.usuariosReqEnVuelo) return;
    this.dashboardCargando.set(false);
  }

  abrirFormularioUsuario(): void {
    if (!this.canGestionarUsuarios()) return;
    this.usuarioEditando.set(null);
    this.mostrarFormularioUsuario.set(true);
  }

  cerrarFormularioUsuario(): void {
    this.mostrarFormularioUsuario.set(false);
    this.usuarioEditando.set(null);
  }

  editarUsuario(u: UsuarioRow): void {
    if (!this.canGestionarUsuarios()) return;
    this.usuarioEditando.set(this.toUsuarioApi(u));
    this.mostrarFormularioUsuario.set(true);
  }

  verDetalleUsuario(u: UsuarioRow): void {
    this.usuarioDetalle.set(this.toUsuarioDetalle(u));
    this.mostrarDetalleUsuario.set(true);
  }

  cerrarDetalleUsuario(): void {
    this.mostrarDetalleUsuario.set(false);
    this.usuarioDetalle.set(null);
  }

  editarDesdeDetalleUsuario(): void {
    const detalle = this.usuarioDetalle();
    if (!detalle) return;
    const u = this.usuarios().find((item) => item.id === detalle.uuid);
    if (u) this.editarUsuario(u);
    this.cerrarDetalleUsuario();
  }

  estaUsuarioActualizando(usuarioUuid: string): boolean {
    return this.usuariosActualizando().has(usuarioUuid);
  }

  toggleActivoUsuario(u: UsuarioRow): void {
    if (!this.canGestionarUsuarios()) return;
    if (this.estaUsuarioActualizando(u.id)) return;
    if (!u.agencia_uuid) {
      this.notificarError('El usuario no tiene agencia asignada; no se puede actualizar.');
      return;
    }
    this.usuariosActualizando.update((set) => new Set([...set, u.id]));
    const rolUuid = u.rolUuid;
    if (!rolUuid) {
      this.usuariosActualizando.update((set) => {
        const next = new Set(set);
        next.delete(u.id);
        return next;
      });
      this.notificarError('No se encontró el rol del usuario.');
      return;
    }
    this.usuarioApi
      .actualizar(u.id, {
        nombre: u.nombre,
        correo: u.correo,
        rol_uuid: rolUuid,
        agencia_uuid: u.agencia_uuid!,
        activo: !u.activo,
      })
      .pipe(
        finalize(() =>
          this.usuariosActualizando.update((set) => {
            const next = new Set(set);
            next.delete(u.id);
            return next;
          })
        )
      )
      .subscribe({
        next: (actualizado) => {
          const row = this.toUsuarioRow(actualizado);
          this.usuarios.update((list) =>
            list.map((item) => (item.id === u.id ? row : item))
          );
          const detalle = this.usuarioDetalle();
          if (detalle?.uuid === u.id) {
            this.usuarioDetalle.set(this.toUsuarioDetalle(row));
          }
        },
        error: (err) => this.notificarError(this.parseApiError(err)),
      });
  }

  /** Una cuenta que entra, pero que no puede pedir ni recibir nada. */
  faltaEquipo(u: UsuarioRow): boolean {
    if (u.rol === 'team_leader') return !u.lider_uuid;
    return u.rol === 'team_member' && !u.equipo;
  }

  onUsuarioCreado(creado: UsuarioApi): void {
    this.usuarios.update((list) => [...list, this.toUsuarioRow(creado)]);
  }

  onUsuarioActualizado(actualizado: UsuarioApi): void {
    this.usuarios.update((list) =>
      list.map((item) => (item.id === actualizado.uuid ? this.toUsuarioRow(actualizado) : item))
    );
  }

  guardar(): void {
    const seccion = this.activeSection();
    if (seccion === 'perfil') {
      this.guardarPerfil();
      return;
    }
    if (seccion === 'seguridad') {
      this.cambiarContrasena();
      return;
    }
    if (seccion === 'plazos' || seccion === 'aprobaciones' || seccion === 'notificaciones') {
      this.guardarAgenciaConfig();
      return;
    }
    this.notificarExito('No hay cambios pendientes en esta sección.');
  }

  guardarPerfil(): void {
    const me = this.perfilMe();
    if (!me) return;

    const nombre = this.perfilForm.nombre.trim();
    const correo = this.perfilForm.correo.trim();

    if (!nombre) {
      this.errorPerfil.set('El nombre es obligatorio.');
      return;
    }
    if (!correo) {
      this.errorPerfil.set('El correo es obligatorio.');
      return;
    }
    if (!esCorreoValido(correo)) {
      this.errorPerfil.set('Ingresa un correo válido.');
      return;
    }

    this.guardandoPerfil.set(true);
    this.errorPerfil.set(null);
    this.mensajePerfil.set(null);

    this.authApi
      .actualizarPerfil({ nombre, correo })
      .pipe(
        switchMap(() => this.auth.syncFromMe()),
        finalize(() => this.guardandoPerfil.set(false))
      )
      .subscribe({
        next: () => {
          this.cargarMiPerfil();
          this.mensajePerfil.set('Perfil actualizado correctamente.');
        },
        error: (err) => this.errorPerfil.set(this.parseApiError(err)),
      });
  }

  cambiarContrasena(): void {
    const { passwordActual, passwordNueva, passwordConfirmar } = this.seguridad;

    if (!passwordActual.trim()) {
      this.errorPerfil.set('Ingresa tu contraseña actual.');
      return;
    }
    if (passwordNueva.length < 8) {
      this.errorPerfil.set('La nueva contraseña debe tener al menos 8 caracteres.');
      return;
    }
    if (passwordNueva !== passwordConfirmar) {
      this.errorPerfil.set('La confirmación no coincide con la nueva contraseña.');
      return;
    }

    this.guardandoPassword.set(true);
    this.errorPerfil.set(null);
    this.mensajePerfil.set(null);

    this.authApi
      .changePassword({
        password_actual: passwordActual,
        password_nueva: passwordNueva,
      })
      .pipe(finalize(() => this.guardandoPassword.set(false)))
      .subscribe({
        next: () => {
          this.seguridad = {
            passwordActual: '',
            passwordNueva: '',
            passwordConfirmar: '',
          };
          this.mensajePerfil.set('Contraseña actualizada correctamente.');
        },
        error: (err) => this.errorPerfil.set(this.parseApiError(err)),
      });
  }

  cancelar(): void {
    if (this.muestraGuardarCuenta()) {
      this.cargarMiPerfil();
      return;
    }
    this.cargarAgenciaConfig();
  }

  restablecerAjustes(): void {
    if (!this.canConfigurarFlujos()) return;
    const uuid = this.agenciaConfigUuid();
    if (!uuid) {
      this.notificarError('Selecciona una agencia para restablecer la configuración.');
      return;
    }

    const agencia = this.agenciasCatalogo().find((a) => a.uuid === uuid);
    const nombreAgencia = agencia?.nombre ?? agencia?.codigo ?? 'la agencia seleccionada';

    void Swal.fire({
      icon: 'warning',
      title: '¿Restablecer ajustes?',
      html: `Se volverán a los valores predeterminados de <strong>${nombreAgencia}</strong> (plazos, equipos por solicitud y correo).`,
      showCancelButton: true,
      focusCancel: true,
      confirmButtonText: 'Restablecer',
      cancelButtonText: 'Cancelar',
      confirmButtonColor: '#ef4444',
    }).then((result) => {
      if (!result.isConfirmed) return;

      this.guardandoAgenciaConfig.set(true);
      this.agenciaApi
        .actualizarConfig(uuid, {
          plazo_maximo_dias: 30,
          alerta_vencimiento_dias: 7,
          max_equipos_por_solicitud: 3,
          notificar_confirmacion_mail: true,
        })
        .pipe(finalize(() => this.guardandoAgenciaConfig.set(false)))
        .subscribe({
          next: (cfg) => {
            this.aplicarAgenciaConfig(cfg);
            this.notificarExito('Ajustes restablecidos a los valores predeterminados.');
          },
          error: (err) => this.notificarError(this.parseApiError(err)),
        });
    });
  }

  cerrarSesion(): void {
    this.auth.logoutAndRedirect(this.router);
  }

  /** Iniciales para el hueco de avatar de `.cfg-users__item`, que es de 4 columnas. */
  inicialesDeTexto(texto: string | null | undefined): string {
    const partes = (texto ?? '').trim().split(/\s+/).filter(Boolean);
    if (partes.length === 0) return '—';
    if (partes.length === 1) return partes[0].slice(0, 2).toUpperCase();
    return (partes[0][0] + partes[1][0]).toUpperCase();
  }

  private toUsuarioRow(u: UsuarioApi): UsuarioRow {
    return {
      id: u.uuid,
      iniciales: inicialesDesdeCorreo(u.correo),
      nombre: u.nombre,
      correo: u.correo,
      rol: codigoDeRol(u),
      rolNombre: u.rol_nombre,
      rolUuid: u.rol_uuid ?? '',
      activo: u.activo,
      agencia_uuid: u.agencia_uuid,
      bodega_uuid: u.bodega_uuid,
      lider_uuid: u.lider_uuid ?? null,
      equipo: u.cuadrilla_nombre ?? null,
    };
  }

  private toUsuarioApi(u: UsuarioRow): UsuarioApi {
    return {
      uuid: u.id,
      nombre: u.nombre,
      correo: u.correo,
      rol_nombre: u.rolNombre,
      rol_codigo: u.rol,
      rol_uuid: u.rolUuid,
      agencia_uuid: u.agencia_uuid,
      bodega_uuid: u.bodega_uuid,
      activo: u.activo,
    };
  }

  private toUsuarioDetalle(u: UsuarioRow): UsuarioDetalleData {
    const agencia = this.agenciasCatalogo().find((item) => item.uuid === u.agencia_uuid);
    const bodega = u.bodega_uuid
      ? this.bodegasCatalogo().find((item) => item.uuid === u.bodega_uuid)
      : null;

    return {
      uuid: u.id,
      nombre: u.nombre,
      correo: u.correo,
      iniciales: u.iniciales,
      rol: u.rolNombre,
      agencia: agencia?.nombre ?? 'Sin agencia asignada',
      bodega: bodega?.nombre ?? null,
      activo: u.activo,
    };
  }

  generarReportePrestamos(): void {
    if (this.generandoReporte()) return;

    const esAdmin = this.auth.isAdmin();
    let agenciaUuid: string | null = null;
    let scopeLabel = 'todas';

    if (esAdmin) {
      const sel = this.reporteAgenciaUuid();
      if (sel && sel !== 'todas') {
        agenciaUuid = sel;
        const ag = this.agenciasCatalogo().find((a) => a.uuid === sel);
        scopeLabel = ag?.codigo || ag?.nombre || sel;
      }
    } else {
      agenciaUuid = this.auth.agenciaUuid();
      if (!agenciaUuid) {
        this.notificarError('No hay una agencia asignada para generar el reporte.');
        return;
      }
      const ag = this.agenciasCatalogo().find((a) => a.uuid === agenciaUuid);
      scopeLabel = ag?.codigo || ag?.nombre || agenciaUuid;
    }

    this.generandoReporte.set(true);
    this.solicitudApi
      .descargarReporte({
        agenciaUuid,
        estados: null,
      })
      .subscribe({
        next: (blob) => {
          descargarBlobComoArchivo(
            blob,
            nombreArchivoReporteMovimientos(scopeLabel),
          );
          this.generandoReporte.set(false);
          this.notificarExito('Reporte de préstamos descargado.');
        },
        error: (err) => {
          this.generandoReporte.set(false);
          void mensajeErrorDescargaBlob(
            err,
            'No fue posible descargar el reporte.',
          ).then((msg) => this.notificarError(msg));
        },
      });
  }

  private parseApiError(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const body = error.error as { detail?: string } | null;
      if (typeof body?.detail === 'string') return body.detail;
      if (error.status === 409) return 'El correo ya está registrado.';
      if (error.status === 422) return 'Revisa los datos del formulario.';
      if (error.status === 403) return 'No tienes permiso para realizar esta acción.';
      if (error.status === 400) return 'Contraseña actual incorrecta.';
      if (error.status === 404) return 'El recurso solicitado no está disponible en el servidor.';
    }
    if (error instanceof Error && error.message) return error.message;
    return 'No fue posible completar la operación.';
  }

  private notificarExito(mensaje: string): void {
    void Swal.fire({
      toast: true,
      icon: 'success',
      title: mensaje,
      position: 'top-end',
      timer: 2600,
      showConfirmButton: false,
      timerProgressBar: true,
    });
  }

  private notificarError(mensaje: string): void {
    void Swal.fire({
      toast: true,
      icon: 'error',
      title: mensaje,
      position: 'top-end',
      timer: 3200,
      showConfirmButton: false,
      timerProgressBar: true,
    });
  }
}

function mapearResponsablesBodega(usuarios: UsuarioApi[]): ReadonlyMap<string, string> {
  const map = new Map<string, string>();
  for (const u of usuarios) {
    if (!u.activo || !u.bodega_uuid) continue;
    const rol = codigoDeRol(u);
    if (!esCodigoBodega(rol)) continue;
    if (!map.has(u.bodega_uuid)) {
      map.set(u.bodega_uuid, u.nombre);
    }
  }
  return map;
}
