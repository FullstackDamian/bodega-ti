import { NgTemplateOutlet } from "@angular/common";
import { HttpErrorResponse } from "@angular/common/http";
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
} from "@angular/core";
import { FormsModule } from "@angular/forms";
import { takeUntilDestroyed } from "@angular/core/rxjs-interop";
import { ActivatedRoute, Router, RouterLink } from "@angular/router";
import { finalize, forkJoin } from "rxjs";
import { AgenciaApi, RolApi, UsuarioApi } from "../../core/models/usuario-admin.model";
import { CuadrillaApi } from "../../core/models/cuadrilla.model";
import { PersonaApi } from "../../core/models/persona.model";
import { AuthSessionService } from "../../core/services/auth-session.service";
import { AgenciaApiService } from "../../core/services/agencia-api.service";
import { AgenciaScopeService } from "../../core/services/agencia-scope.service";
import { CuadrillaApiService } from "../../core/services/cuadrilla-api.service";
import { MobileShellService } from "../../core/services/mobile-shell.service";
import { PersonaApiService } from "../../core/services/persona-api.service";
import { RolApiService } from "../../core/services/rol-api.service";
import { UsuarioApiService } from "../../core/services/usuario-api.service";
import { inicialesDesdeCorreo } from "../../core/utils/agencia-email.utils";
import {
  codigoDeRol,
  esCodigoAdmin,
  esCodigoBodega,
} from "../../core/utils/catalogo.utils";
import { UsuarioActionsMenuComponent } from "../../shared/components/usuario-actions-menu/usuario-actions-menu.component";
import { UsuarioFormModalComponent } from "../../shared/components/usuario-form-modal/usuario-form-modal.component";
import { UiSelectComponent } from "../../shared/components/ui-select/ui-select.component";
import { UiSelectOption } from "../../shared/components/ui-select/ui-select.model";
import {
  AgenciaId,
  logoAgencia,
  normalizarAgenciaId,
} from "../../core/models/agencia.model";

type RolUsuario = string;
type VistaUsuarios = "dashboard" | "bodegueros" | "colaboradores" | "agencia" | "equipos";
type VistaTabla = "bodegueros" | "administradores" | "colaboradores" | "equipos";
type TipoSugerenciaUsr = "usuario" | "agencia";

interface EquipoLectura {
  cuadrilla: CuadrillaApi;
  integrantes: PersonaApi[];
}

interface UsuarioGestion {
  id: string;
  iniciales: string;
  nombre: string;
  correo: string;
  rol: RolUsuario;
  rolNombre: string;
  rolUuid: string;
  agencia: AgenciaId;
  agencia_uuid: string | null;
  agenciaLabel: string;
  ultimoAcceso: string;
  enLinea?: boolean;
  entregasActivas?: number;
  solicitudesActivas?: number;
  vencePronto?: boolean;
  activo: boolean;
  esBodeguero: boolean;
}

interface AgenciaUsuarios {
  id: string;
  label: string;
  count: number;
  bodegueros: number;
  colaboradores: number;
  pct: number;
  highlight: boolean;
}

interface RailAgenciaApi {
  uuid: string;
  label: string;
  shortLabel: string;
  logo: string;
}

interface SugerenciaBusquedaUsr {
  id: string;
  tipo: TipoSugerenciaUsr;
  titulo: string;
  subtitulo: string;
  usuarioId?: string;
  agenciaUuid?: string;
}

@Component({
  selector: "app-agenda",
  standalone: true,
  imports: [
    FormsModule,
    NgTemplateOutlet,
    RouterLink,
    UsuarioFormModalComponent,
    UsuarioActionsMenuComponent,
    UiSelectComponent,
  ],
  templateUrl: "./agenda.component.html",
  styleUrl: "./agenda.component.scss",
})
export class AgendaComponent implements OnInit, OnDestroy {
  private readonly auth = inject(AuthSessionService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly usuarioApi = inject(UsuarioApiService);
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly agenciaScope = inject(AgenciaScopeService);
  private readonly rolApi = inject(RolApiService);
  private readonly cuadrillaApi = inject(CuadrillaApiService);
  private readonly personaApi = inject(PersonaApiService);
  private readonly mobileShell = inject(MobileShellService);

  /** Vista llegada por URL (?vista=) pendiente de aplicar (drawer móvil). */
  private readonly vistaUrlPendiente = signal<string | null>(null);

  readonly railAgenciasApi = computed((): RailAgenciaApi[] =>
    this.agenciaScope.agencias().map((ag) => ({
      uuid: ag.uuid,
      label: ag.nombre,
      shortLabel: ag.codigo || ag.nombre,
      logo: logoAgencia(normalizarAgenciaId((ag.codigo ?? "").toLowerCase())),
    })),
  );

  vistaPanel = signal<VistaUsuarios>("dashboard");
  /** UUID de agencia cuando vistaPanel === 'agencia'. */
  vistaAgenciaUuid = signal<string | null>(null);
  vistaTabla = signal<VistaTabla>("bodegueros");
  busqueda = signal("");
  sugerenciasAbiertas = signal(false);
  usuarioResaltadoId = signal<string | null>(null);
  private clearHighlightTimer: ReturnType<typeof setTimeout> | null = null;
  /** 'todas' o UUID real de agencia. */
  filtroAgencia = signal<"todas" | string>("todas");
  filtroRol = signal<string>("todos");
  mostrarFormularioUsuario = signal(false);

  private readonly rolesCatalogo = signal<RolApi[]>([]);

  readonly filtroRolBodeguerosOptions = computed((): UiSelectOption[] => {
    const delCatalogo = this.rolesCatalogo().filter((r) => {
      const codigo = (r.codigo || "").trim().toLowerCase();
      return esCodigoAdmin(codigo) || codigo === "bodeguero";
    });
    if (delCatalogo.length > 0) {
      return [
        { value: "todos", label: "Todos" },
        ...delCatalogo.map((r) => ({
          value: r.codigo || r.uuid,
          label: r.nombre,
        })),
      ];
    }
    return [
      { value: "todos", label: "Todos" },
      { value: "admin", label: "Administrador" },
      { value: "bodeguero", label: "Bodeguero" },
    ];
  });

  usuarioEditando = signal<UsuarioApi | null>(null);
  /** true desde el inicio: apaga el dashboard hasta que llegue la API (como Inventario/Movimientos). */
  cargandoUsuarios = signal(true);
  private usuariosReqEnVuelo = false;
  errorUsuarios = signal<string | null>(null);
  /** Bodeguero eligió una agencia que no es la suya. */
  readonly agenciaSinAcceso = signal(false);
  readonly mensajeAgenciaSinAcceso =
    "No posee acceso a la información de esta agencia.";

  /** Lectura de cuadrillas (solo GET; el líder gestiona integrantes). */
  readonly cuadrillas = signal<CuadrillaApi[]>([]);
  readonly personasEquipo = signal<PersonaApi[]>([]);
  readonly cargandoEquipos = signal(false);
  readonly errorEquipos = signal<string | null>(null);
  readonly equipoExpandidoUuid = signal<string | null>(null);
  private equiposReqEnVuelo = false;

  readonly canGestionarUsuarios = computed(() => this.auth.canManageUsuarios());

  readonly usuarios = signal<UsuarioGestion[]>([]);
  private readonly agenciasCatalogo = signal<AgenciaApi[]>([]);

  readonly stats = computed(() => {
    const lista = this.usuarios();
    const total = lista.length;
    const bodegueros = lista.filter((u) => esCodigoBodega(u.rol) && !esCodigoAdmin(u.rol)).length;
    const administradores = lista.filter((u) => esCodigoAdmin(u.rol)).length;
    const usuariosActivos = lista.filter((u) => u.activo).length;
    return {
      total,
      bodegueros,
      administradores,
      usuariosActivos,
      pctBodegueros: total ? Math.round((bodegueros / total) * 100) : 0,
      pctAdministradores: total
        ? Math.round((administradores / total) * 100)
        : 0,
      pctActivos: total ? Math.round((usuariosActivos / total) * 100) : 0,
    };
  });

  readonly statsVista = computed(() => {
    const uuid = this.vistaAgenciaUuid();
    const lista =
      this.vistaPanel() === "agencia" && uuid
        ? this.usuarios().filter((u) => u.agencia_uuid === uuid)
        : this.usuarios();
    const total = lista.length;
    const bodegueros = lista.filter((u) => esCodigoBodega(u.rol) && !esCodigoAdmin(u.rol)).length;
    const administradores = lista.filter((u) => esCodigoAdmin(u.rol)).length;
    const usuariosActivos = lista.filter((u) => u.activo).length;
    const colaboradores = lista.filter((u) => !esCodigoBodega(u.rol)).length;
    return {
      total,
      bodegueros,
      administradores,
      usuariosActivos,
      colaboradores,
      colaboradoresActivos: lista.filter(
        (u) => !esCodigoBodega(u.rol) && u.activo,
      ).length,
      pctBodegueros: total ? Math.round((bodegueros / total) * 100) : 0,
      pctAdministradores: total
        ? Math.round((administradores / total) * 100)
        : 0,
      pctActivos: total ? Math.round((usuariosActivos / total) * 100) : 0,
    };
  });

  readonly porAgencia = computed((): AgenciaUsuarios[] => {
    const counts = this.railAgenciasApi().map((ag) => {
      const deAgencia = this.usuarios().filter(
        (u) => u.agencia_uuid === ag.uuid,
      );
      return {
        id: ag.uuid,
        label: ag.shortLabel,
        count: deAgencia.length,
        bodegueros: deAgencia.filter((u) => esCodigoBodega(u.rol) && !esCodigoAdmin(u.rol)).length,
        colaboradores: deAgencia.filter((u) => !esCodigoBodega(u.rol)).length,
      };
    });
    const max = Math.max(...counts.map((c) => c.count), 1);
    const maxCount = Math.max(...counts.map((c) => c.count), 0);
    return counts.map((c) => ({
      ...c,
      pct: Math.round((c.count / max) * 100),
      highlight: c.count === maxCount && c.count > 0,
    }));
  });

  readonly usuariosActivosPreview = computed(() =>
    this.usuarios()
      .filter((u) => u.activo)
      .slice(0, 5),
  );

  /** Listado predictivo del buscador (usuarios y agencias). */
  readonly sugerenciasBusqueda = computed((): SugerenciaBusquedaUsr[] => {
    const q = this.busqueda().trim().toLowerCase();
    if (q.length < 1) return [];

    const sugerencias: SugerenciaBusquedaUsr[] = [];

    for (const u of this.usuarios()) {
      if (sugerencias.filter((s) => s.tipo === "usuario").length >= 6) break;
      const hit =
        u.nombre.toLowerCase().includes(q) ||
        u.correo.toLowerCase().includes(q) ||
        this.labelRol(u.rol).toLowerCase().includes(q) ||
        u.agenciaLabel.toLowerCase().includes(q);
      if (!hit) continue;
      sugerencias.push({
        id: `usr-${u.id}`,
        tipo: "usuario",
        titulo: u.nombre,
        subtitulo: `${this.labelRol(u.rol)} · ${u.correo} · ${u.agenciaLabel}`,
        usuarioId: u.id,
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
        subtitulo: ag.shortLabel?.trim() || "Usuarios por agencia",
        agenciaUuid: ag.uuid,
      });
    }

    return sugerencias.slice(0, 8);
  });

  readonly tituloVista = computed(() => {
    const panel = this.vistaPanel();
    if (panel === "dashboard") return "Gestión de usuarios";
    if (panel === "bodegueros") return "Bodegueros";
    if (panel === "colaboradores") return "Usuarios";
    if (panel === "equipos") return "Equipos";
    const ag = this.agenciaActiva();
    if (panel === "agencia" && this.vistaTabla() === "equipos") {
      return ag ? `Equipos · ${ag.label}` : "Equipos por agencia";
    }
    return ag ? `Usuarios · ${ag.label}` : "Usuarios por agencia";
  });

  /** Búsqueda de equipos (sección global o tab dentro de agencia). */
  esContextoEquipos(): boolean {
    return (
      this.vistaPanel() === "equipos" ||
      (this.vistaPanel() === "agencia" && this.vistaTabla() === "equipos")
    );
  }

  /**
   * Sección Equipos → todos (alcance del rol).
   * Tab Equipos dentro de una agencia → solo esa agencia.
   */
  readonly equiposVista = computed((): EquipoLectura[] => {
    const panel = this.vistaPanel();
    const ag =
      panel === "agencia" ? this.vistaAgenciaUuid() : null;
    const q = this.busqueda().trim().toLowerCase();
    const personas = this.personasEquipo();

    let lista = this.cuadrillas().filter((c) =>
      ag ? c.agencia_uuid === ag : true,
    );

    const conIntegrantes: EquipoLectura[] = lista.map((cuadrilla) => ({
      cuadrilla,
      integrantes: personas
        .filter((p) => p.cuadrilla_uuid === cuadrilla.uuid && p.activo)
        .slice()
        .sort((a, b) => a.nombre.localeCompare(b.nombre, "es")),
    }));

    const ordenados = !q
      ? conIntegrantes
      : conIntegrantes.filter((eq) => {
          const c = eq.cuadrilla;
          if (c.nombre.toLowerCase().includes(q)) return true;
          if ((c.lider_nombre || "").toLowerCase().includes(q)) return true;
          return eq.integrantes.some(
            (p) =>
              p.nombre.toLowerCase().includes(q) ||
              (p.cargo || "").toLowerCase().includes(q),
          );
        });

    return ordenados.sort((a, b) =>
      a.cuadrilla.nombre.localeCompare(b.cuadrilla.nombre, "es"),
    );
  });

  readonly bodeguerosFiltrados = computed(() => {
    const soloBodeguero = this.esVistaAgencia();
    return this.filtrarLista(
      this.usuarios().filter((u) =>
        soloBodeguero
          ? u.rol === "bodeguero"
          : esCodigoBodega(u.rol),
      ),
    );
  });

  readonly administradoresFiltrados = computed(() =>
    this.filtrarLista(
      this.usuarios().filter((u) => esCodigoAdmin(u.rol)),
    ),
  );

  readonly colaboradoresFiltrados = computed(() =>
    this.filtrarLista(this.usuarios().filter((u) => !esCodigoBodega(u.rol))),
  );

  readonly totalVisibles = computed(() => {
    if (this.esVistaAgencia()) {
      const tabla = this.vistaTabla();
      if (tabla === "administradores") {
        return this.administradoresFiltrados().length;
      }
      if (tabla === "colaboradores") {
        return this.colaboradoresFiltrados().length;
      }
      if (tabla === "equipos") {
        return this.equiposVista().length;
      }
      return this.bodeguerosFiltrados().length;
    }
    return this.vistaPanel() === "colaboradores"
      ? this.colaboradoresFiltrados().length
      : this.bodeguerosFiltrados().length;
  });

  readonly agenciaActiva = computed(() => {
    const uuid = this.vistaAgenciaUuid();
    if (this.vistaPanel() !== "agencia" || !uuid) return null;
    return this.railAgenciasApi().find((a) => a.uuid === uuid) ?? null;
  });

  ngOnInit(): void {
    this.auth.ensureSession();
    this.agenciaScope.init();
    this.cargarUsuarios();
  }

  constructor() {
    // Redirección parametrizada del drawer: la vista destino viaja en la URL
    // (?vista=). Si apunta a una agencia, se espera a que carguen.
    this.route.queryParamMap.pipe(takeUntilDestroyed()).subscribe((params) => {
      const vista = params.get("vista");
      if (vista) this.vistaUrlPendiente.set(vista);
    });

    effect(() => {
      const view = this.vistaUrlPendiente();
      if (view == null) return;
      const agencias = this.railAgenciasApi();
      untracked(() => {
        if (
          view === "dashboard" ||
          view === "bodegueros" ||
          view === "colaboradores" ||
          view === "equipos"
        ) {
          this.vistaUrlPendiente.set(null);
          this.setVistaPanel(view);
          return;
        }
        if (view === "agencias") {
          const first = agencias[0];
          if (!first) return;
          this.vistaUrlPendiente.set(null);
          this.abrirUsuariosAgencia(first.uuid);
          return;
        }
        if (agencias.some((a) => a.uuid === view)) {
          this.vistaUrlPendiente.set(null);
          this.abrirUsuariosAgencia(view);
        }
      });
    });

    effect(() => {
      const vista = this.vistaPanel();
      const tabla = this.vistaTabla();
      const agUuid = this.vistaAgenciaUuid();
      const agencias = this.railAgenciasApi();
      const enEquipos =
        vista === "equipos" || (vista === "agencia" && tabla === "equipos");

      let viewTitle = "Usuarios";
      if (vista === "bodegueros") viewTitle = "Bodegueros";
      else if (vista === "colaboradores") viewTitle = "Usuarios";
      else if (vista === "equipos") viewTitle = "Equipos";
      else if (vista === "agencia") {
        const agLabel =
          agencias.find((a) => a.uuid === agUuid)?.shortLabel ?? "Agencia";
        viewTitle = tabla === "equipos" ? `Equipos · ${agLabel}` : agLabel;
      }

      this.mobileShell.setContext({
        sectionKey: "usuarios",
        viewTitle,
        sectionTitle: "Gestión de usuarios",
        items: [
          {
            id: "dashboard",
            label: "Usuarios",
            icon: "usuarios",
            active: vista === "dashboard",
            run: () => this.setVistaPanel("dashboard"),
          },
          {
            id: "bodegueros",
            label: "Bodegueros",
            icon: "bodegueros",
            active: vista === "bodegueros",
            run: () => this.setVistaPanel("bodegueros"),
          },
          {
            id: "colaboradores",
            label: "Usuarios",
            icon: "usuarios",
            active: vista === "colaboradores",
            run: () => this.setVistaPanel("colaboradores"),
          },
          {
            id: "equipos",
            label: "Equipos",
            icon: "equipos",
            active: vista === "equipos",
            run: () => this.setVistaPanel("equipos"),
          },
          ...agencias.map((ag) => ({
            id: ag.uuid,
            label: ag.shortLabel,
            icon: "agencias" as const,
            active: vista === "agencia" && agUuid === ag.uuid,
            run: () => this.abrirUsuariosAgencia(ag.uuid),
          })),
        ],
        fab:
          this.canGestionarUsuarios() && !enEquipos
            ? {
                ariaLabel: "Nuevo registro de usuario",
                run: () => this.abrirFormularioUsuario(),
              }
            : null,
      });
    });
  }

  ngOnDestroy(): void {
    if (this.clearHighlightTimer) clearTimeout(this.clearHighlightTimer);
    this.mobileShell.clearContextIfOwner("usuarios");
  }

  railAgenciaActiva(agenciaUuid: string): boolean {
    return (
      this.vistaPanel() === "agencia" &&
      this.vistaAgenciaUuid() === agenciaUuid
    );
  }

  /** Abre el listado filtrado por agencia (sidebar, como archivo en Movimientos). */
  abrirUsuariosAgencia(agenciaUuid: string): void {
    this.limpiarContextoListado();
    this.vistaPanel.set("agencia");
    this.vistaAgenciaUuid.set(agenciaUuid);
    this.filtroAgencia.set(agenciaUuid);
    this.vistaTabla.set("bodegueros");
    this.equipoExpandidoUuid.set(null);
    this.agenciaSinAcceso.set(!this.puedeVerAgencia(agenciaUuid));
  }

  puedeVerAgencia(agenciaUuid: string): boolean {
    if (this.auth.isAdmin()) return true;
    const propia = this.auth.agenciaUuid();
    return !!propia && propia === agenciaUuid;
  }

  onBusquedaInput(value: string): void {
    this.busqueda.set(value);
    if (this.esContextoEquipos()) {
      this.sugerenciasAbiertas.set(false);
      return;
    }
    this.sugerenciasAbiertas.set(value.trim().length > 0);
  }

  onBusquedaFocus(): void {
    if (this.esContextoEquipos()) {
      this.sugerenciasAbiertas.set(false);
      return;
    }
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
  }

  seleccionarSugerencia(s: SugerenciaBusquedaUsr): void {
    this.sugerenciasAbiertas.set(false);

    if (s.tipo === "agencia" && s.agenciaUuid) {
      this.busqueda.set("");
      this.abrirUsuariosAgencia(s.agenciaUuid);
      return;
    }

    if (s.tipo === "usuario" && s.usuarioId) {
      const usuario = this.usuarios().find((u) => u.id === s.usuarioId);
      if (usuario) this.irAUsuario(usuario);
    }
  }

  aceptarPrimeraSugerencia(): void {
    const primera = this.sugerenciasBusqueda()[0];
    if (primera) this.seleccionarSugerencia(primera);
  }

  labelTipoSugerencia(tipo: TipoSugerenciaUsr): string {
    return tipo === "agencia" ? "Agencia" : "Usuario";
  }

  /** Abre el listado correcto, filtra y señala la fila. */
  irAUsuario(u: UsuarioGestion): void {
    if (u.agencia_uuid) {
      this.abrirUsuariosAgencia(u.agencia_uuid);
      if (esCodigoAdmin(u.rol)) {
        this.vistaTabla.set("administradores");
      } else if (esCodigoBodega(u.rol)) {
        this.vistaTabla.set("bodegueros");
      } else {
        this.vistaTabla.set("colaboradores");
      }
    } else if (!esCodigoBodega(u.rol)) {
      this.vistaPanel.set("colaboradores");
      this.vistaAgenciaUuid.set(null);
      this.vistaTabla.set("colaboradores");
      this.filtroAgencia.set("todas");
    } else {
      this.vistaPanel.set("bodegueros");
      this.vistaAgenciaUuid.set(null);
      this.vistaTabla.set("bodegueros");
      this.filtroAgencia.set("todas");
    }
    this.filtroRol.set("todos");
    this.busqueda.set(u.correo || u.nombre);
    this.resaltarUsuario(u.id);
  }

  private resaltarUsuario(usuarioId: string): void {
    this.usuarioResaltadoId.set(usuarioId);
    if (this.clearHighlightTimer) clearTimeout(this.clearHighlightTimer);

    queueMicrotask(() => {
      requestAnimationFrame(() => {
        const el = document.getElementById(`usr-row-${usuarioId}`);
        el?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });

    this.clearHighlightTimer = setTimeout(() => {
      this.usuarioResaltadoId.set(null);
      this.clearHighlightTimer = null;
    }, 1950);
  }

  cargarUsuarios(): void {
    if (this.usuariosReqEnVuelo) return;
    this.usuariosReqEnVuelo = true;
    this.cargandoUsuarios.set(true);
    this.errorUsuarios.set(null);

    forkJoin({
      usuarios: this.usuarioApi.listar(),
      agencias: this.agenciaApi.listar(),
      roles: this.rolApi.listar(),
    })
      .pipe(
        finalize(() => {
          this.usuariosReqEnVuelo = false;
          this.cargandoUsuarios.set(false);
        }),
      )
      .subscribe({
        next: ({ usuarios, agencias, roles }) => {
          this.agenciasCatalogo.set(agencias);
          this.rolesCatalogo.set(roles);
          this.usuarios.set(
            usuarios.map((u) => this.toUsuarioGestion(u, agencias)),
          );
        },
        error: (err) => this.errorUsuarios.set(this.parseApiError(err)),
      });
  }

  /** Solo lectura: cuadrillas + integrantes. Altas/bajas las hace el líder. */
  cargarEquipos(): void {
    if (this.equiposReqEnVuelo) return;
    this.equiposReqEnVuelo = true;
    this.cargandoEquipos.set(true);
    this.errorEquipos.set(null);

    forkJoin({
      cuadrillas: this.cuadrillaApi.listar({ soloActivas: false }),
      personas: this.personaApi.listar({ incluirInactivas: false }),
    })
      .pipe(
        finalize(() => {
          this.equiposReqEnVuelo = false;
          this.cargandoEquipos.set(false);
        }),
      )
      .subscribe({
        next: ({ cuadrillas, personas }) => {
          this.cuadrillas.set(cuadrillas);
          this.personasEquipo.set(personas);
        },
        error: (err) => this.errorEquipos.set(this.parseApiError(err)),
      });
  }

  toggleEquipoExpandido(cuadrillaUuid: string): void {
    this.equipoExpandidoUuid.update((actual) =>
      actual === cuadrillaUuid ? null : cuadrillaUuid,
    );
  }

  labelAgenciaEquipo(agenciaUuid: string | null | undefined): string {
    if (!agenciaUuid) return "Sin agencia";
    const ag = this.railAgenciasApi().find((a) => a.uuid === agenciaUuid);
    if (ag) return ag.shortLabel || ag.label;
    const catalogo = this.agenciasCatalogo().find((a) => a.uuid === agenciaUuid);
    return catalogo?.codigo || catalogo?.nombre || agenciaUuid.slice(0, 8);
  }

  inicialesNombre(nombre: string): string {
    const partes = nombre.trim().split(/\s+/).filter(Boolean);
    if (partes.length === 0) return "?";
    if (partes.length === 1) return partes[0].slice(0, 2).toUpperCase();
    return `${partes[0][0] ?? ""}${partes[1][0] ?? ""}`.toUpperCase();
  }

  setVistaPanel(vista: VistaUsuarios): void {
    this.limpiarContextoListado();
    this.agenciaSinAcceso.set(false);
    this.vistaPanel.set(vista);
    if (vista === "agencia") return;
    this.vistaAgenciaUuid.set(null);
    this.filtroAgencia.set("todas");
    if (vista === "dashboard") return;
    if (vista === "bodegueros") {
      this.vistaTabla.set("bodegueros");
      return;
    }
    if (vista === "colaboradores") {
      this.vistaTabla.set("colaboradores");
      return;
    }
    if (vista === "equipos") {
      this.equipoExpandidoUuid.set(null);
      this.cargarEquipos();
    }
  }

  /**
   * Cada entrada a una sección parte de un listado limpio. Evita que filtros
   * ocultos de otra vista (agencia, rol o búsqueda) hagan parecer que los
   * registros desaparecieron al volver desde el drawer o el rail desktop.
   */
  private limpiarContextoListado(): void {
    this.busqueda.set("");
    this.filtroRol.set("todos");
    this.sugerenciasAbiertas.set(false);
    this.usuarioResaltadoId.set(null);
    if (this.clearHighlightTimer) {
      clearTimeout(this.clearHighlightTimer);
      this.clearHighlightTimer = null;
    }
  }

  setVistaTabla(v: VistaTabla): void {
    this.vistaTabla.set(v);
    this.equipoExpandidoUuid.set(null);
    if (v === "equipos") {
      this.cargarEquipos();
    }
  }

  labelAgenciaUsuario(u: UsuarioGestion): string {
    return u.agenciaLabel || u.agencia;
  }

  labelRol(rol: RolUsuario): string {
    const hit = this.rolesCatalogo().find(
      (r) => r.codigo === rol || r.nombre === rol,
    );
    if (hit) return hit.nombre;
    if (esCodigoAdmin(rol)) return "Administrador";
    return rol;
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

  editarUsuario(u: UsuarioGestion): void {
    if (!this.canGestionarUsuarios()) return;
    this.usuarioEditando.set(this.toUsuarioApi(u));
    this.mostrarFormularioUsuario.set(true);
  }

  toggleActivoUsuario(u: UsuarioGestion): void {
    if (!this.canGestionarUsuarios()) return;
    if (!u.agencia_uuid) {
      this.errorUsuarios.set(
        "El usuario no tiene agencia asignada; no se puede actualizar.",
      );
      return;
    }
    this.errorUsuarios.set(null);
    const rolUuid =
      u.rolUuid ||
      this.rolesCatalogo().find((r) => r.codigo === u.rol || r.nombre === u.rolNombre)?.uuid;
    if (!rolUuid) {
      this.errorUsuarios.set("No se encontró el rol del usuario.");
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
      .subscribe({
        next: (actualizado) => {
          this.usuarios.update((list) =>
            list.map((item) =>
              item.id === u.id
                ? this.toUsuarioGestion(actualizado, this.agenciasCatalogo())
                : item,
            ),
          );
        },
        error: (err) => this.errorUsuarios.set(this.parseApiError(err)),
      });
  }

  onUsuarioCreado(creado: UsuarioApi): void {
    this.usuarios.update((list) => [
      ...list,
      this.toUsuarioGestion(creado, this.agenciasCatalogo()),
    ]);
  }

  onUsuarioActualizado(actualizado: UsuarioApi): void {
    this.usuarios.update((list) =>
      list.map((item) =>
        item.id === actualizado.uuid
          ? this.toUsuarioGestion(actualizado, this.agenciasCatalogo())
          : item,
      ),
    );
  }

  esVistaAgencia(vista: VistaUsuarios = this.vistaPanel()): boolean {
    return vista === "agencia";
  }

  private filtrarLista(lista: UsuarioGestion[]): UsuarioGestion[] {
    if (this.agenciaSinAcceso()) return [];
    const q = this.busqueda().trim().toLowerCase();
    const panel = this.vistaPanel();

    // Agencia solo aplica al rail de agencias; Bodegueros/Usuarios ya no filtran por agencia.
    let agencia: "todas" | string = "todas";
    if (panel === "agencia" && this.vistaAgenciaUuid()) {
      agencia = this.vistaAgenciaUuid()!;
    }

    // Rol solo en Bodegueros (admin / bodeguero). En Usuarios no hay filtro de rol.
    const rol = panel === "bodegueros" ? this.filtroRol() : "todos";

    return lista.filter((u) => {
      if (agencia !== "todas" && u.agencia_uuid !== agencia) return false;
      if (rol !== "todos") {
        if (esCodigoAdmin(rol)) {
          if (!esCodigoAdmin(u.rol)) return false;
        } else if (u.rol !== rol) {
          return false;
        }
      }
      if (!q) return true;
      return (
        u.nombre.toLowerCase().includes(q) ||
        u.correo.toLowerCase().includes(q) ||
        this.labelRol(u.rol).toLowerCase().includes(q)
      );
    });
  }

  private toUsuarioGestion(
    u: UsuarioApi,
    agencias: AgenciaApi[],
  ): UsuarioGestion {
    const rol = codigoDeRol(u);
    const agenciaApi = agencias.find((a) => a.uuid === u.agencia_uuid);
    const agencia = agenciaApi
      ? this.agenciaIdDesdeCodigo(agenciaApi.codigo)
      : normalizarAgenciaId("andes");

    return {
      id: u.uuid,
      iniciales: inicialesDesdeCorreo(u.correo),
      nombre: u.nombre,
      correo: u.correo,
      rol,
      rolNombre: u.rol_nombre,
      rolUuid: u.rol_uuid ?? "",
      agencia,
      agencia_uuid: u.agencia_uuid,
      agenciaLabel: agenciaApi
        ? agenciaApi.codigo?.trim() || agenciaApi.nombre
        : "—",
      ultimoAcceso: "—",
      activo: u.activo,
      esBodeguero: esCodigoBodega(rol),
    };
  }

  private toUsuarioApi(u: UsuarioGestion): UsuarioApi {
    return {
      uuid: u.id,
      nombre: u.nombre,
      correo: u.correo,
      rol_nombre: u.rolNombre,
      rol_codigo: u.rol,
      rol_uuid: u.rolUuid,
      agencia_uuid: u.agencia_uuid,
      bodega_uuid: null,
      activo: u.activo,
    };
  }

  private agenciaIdDesdeCodigo(codigo: string): AgenciaId {
    const key = codigo.trim().toLowerCase();
    const map: Record<string, AgenciaId> = {
      andes: "andes",
      boreal: "boreal",
      costa: "costa",
      delta: "delta",
      estepa: "estepa",
      faro: "faro",
    };
    return map[key] ?? normalizarAgenciaId(key);
  }

  private parseApiError(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const body = error.error as { detail?: string } | null;
      if (typeof body?.detail === "string") return body.detail;
      if (error.status === 403)
        return "No tienes permiso para realizar esta acción.";
    }
    return "No fue posible completar la operación.";
  }

  cerrarSesion(): void {
    this.auth.logoutAndRedirect(this.router);
  }
}
