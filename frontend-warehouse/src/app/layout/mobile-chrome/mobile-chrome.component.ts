import { DatePipe } from "@angular/common";
import {
  Component,
  ElementRef,
  HostListener,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
  viewChild,
} from "@angular/core";
import { Router, RouterLink } from "@angular/router";
import { AdminNotificacionesService } from "../../core/services/admin-notificaciones.service";
import { AgenciaScopeService } from "../../core/services/agencia-scope.service";
import { AuthSessionService } from "../../core/services/auth-session.service";
import { ConfiguracionNavService } from "../../core/services/configuracion-nav.service";
import {
  MobileNavIcon,
  MobileShellService,
} from "../../core/services/mobile-shell.service";
import { PortalNotificacion } from "../../core/models/portal-notificacion.model";
import { PortalNotificacionesService } from "../../core/services/portal-notificaciones.service";
import { ThemeService } from "../../core/services/theme.service";
import {
  agenciaMostrarSubtitulo,
  inicialesAgencia,
} from "../../core/models/agencia.model";

interface DrawerSectionDef {
  key: string;
  label: string;
  route: string;
  queryParams?: Record<string, string>;
  /** Ítems fijos del acordeón (además de los vivos del bottom nav si es la sección activa). */
  items: { id: string; label: string }[];
}

@Component({
  selector: "app-mobile-chrome",
  standalone: true,
  imports: [RouterLink, DatePipe],
  templateUrl: "./mobile-chrome.component.html",
  styleUrl: "./mobile-chrome.component.scss",
})
export class MobileChromeComponent {
  /** `admin` | `portal` */
  readonly mode = input<"admin" | "portal">("admin");

  readonly shell = inject(MobileShellService);
  readonly theme = inject(ThemeService);
  readonly auth = inject(AuthSessionService);
  readonly agenciaScope = inject(AgenciaScopeService);
  readonly adminNotifs = inject(AdminNotificacionesService);
  readonly portalNotifs = inject(PortalNotificacionesService);
  private readonly configNav = inject(ConfiguracionNavService);
  private readonly router = inject(Router);

  readonly notifsOpen = signal(false);
  readonly notifMenu = viewChild<ElementRef<HTMLElement>>("notifMenu");
  readonly bottomScroll = viewChild<ElementRef<HTMLElement>>("bottomScroll");

  constructor() {
    // Al cambiar de apartado, la barra inferior vuelve al inicio del scroll.
    effect(() => {
      const section = this.shell.sectionKey();
      void section;
      untracked(() => this.resetBottomScroll());
    });
  }

  private resetBottomScroll(): void {
    queueMicrotask(() => {
      requestAnimationFrame(() => {
        const el = this.bottomScroll()?.nativeElement;
        if (!el) return;
        el.scrollLeft = 0;
      });
    });
  }

  readonly agencyLabel = computed(() => {
    if (this.mode() === "portal") {
      return this.auth.agenciaLabel() || "—";
    }
    const ag = this.agenciaScope.agenciaSeleccionada();
    if (!ag) return "…";
    return (ag.codigo || ag.nombre || "…").trim();
  });

  /** Iniciales cortas para el icono del tenant (ej. Delta → DELTA). */
  readonly agencyInitials = computed(() => {
    const ag = this.agenciaScope.agenciaSeleccionada();
    return inicialesAgencia(ag?.codigo, ag?.nombre);
  });

  readonly agencyDisplayName = computed(() => {
    const ag = this.agenciaScope.agenciaSeleccionada();
    if (!ag) return this.agencyLabel();
    return (ag.nombre || ag.codigo || "…").trim();
  });

  readonly agenciaMostrarSubtitulo = agenciaMostrarSubtitulo;
  readonly inicialesAgencia = inicialesAgencia;

  readonly subtitle = computed(() => {
    const section = this.shell.sectionTitle();
    const agency = this.agencyLabel();
    return section ? `${section} · ${agency}` : agency;
  });

  notifTieneNoLeidas(): boolean {
    return this.mode() === "admin"
      ? this.adminNotifs.tieneNoLeidas()
      : this.portalNotifs.tieneNoLeidas();
  }

  notifContador(): number {
    return this.mode() === "admin"
      ? this.adminNotifs.contadorNoLeidas()
      : this.portalNotifs.contadorNoLeidas();
  }

  marcarTodasLeidas(): void {
    if (this.mode() === "admin") this.adminNotifs.marcarTodasLeidas();
    else this.portalNotifs.marcarTodasLeidas();
  }

  readonly drawerSections = computed((): DrawerSectionDef[] => {
    if (this.mode() === "portal") {
      return [
        {
          key: "existencias",
          label: "Existencias",
          route: "/portal/bodega",
          items: [
            { id: "dashboard", label: "Panel" },
            { id: "equipos", label: "Equipos" },
            { id: "perifericos", label: "Periféricos" },
            { id: "audio", label: "Audio" },
            { id: "filmacion", label: "Filmación" },
            { id: "stands", label: "Bodega" },
          ],
        },
        {
          key: "solicitar",
          label: "Solicitar",
          route: "/portal/solicitud",
          items: [
            { id: "todos", label: "Todos" },
            { id: "equipos", label: "Equipos" },
            { id: "perifericos", label: "Periféricos" },
            { id: "audio", label: "Audio" },
            { id: "filmacion", label: "Filmación" },
            { id: "stands", label: "Bodega" },
          ],
        },
        {
          key: "movimientos",
          label: "Mis movimientos",
          route: "/portal/movimientos",
          items: [
            { id: "pendientes", label: "Pendientes" },
            { id: "aprobadas", label: "Aprobadas" },
            { id: "rechazadas", label: "Rechazadas" },
            { id: "activas", label: "En préstamo" },
            { id: "historial", label: "Historial" },
          ],
        },
        ...(this.auth.esLider()
          ? [
              {
                key: "equipo",
                label: "Mi equipo",
                route: "/portal/equipo",
                items: [{ id: "integrantes", label: "Integrantes" }, { id: "bajas", label: "Dados de baja" }],
              },
            ]
          : []),
      ];
    }

    const sections: DrawerSectionDef[] = [
      {
        key: "inventario",
        label: "Inventario",
        route: "/admin/inventario",
        items: [
          { id: "dashboard", label: "Panel" },
          { id: "equipos", label: "Equipos" },
          { id: "perifericos", label: "Periféricos" },
          { id: "audio", label: "Audio" },
          { id: "filmacion", label: "Filmación" },
          { id: "stands", label: "Bodega" },
        ],
      },
      {
        key: "movimientos",
        label: "Movimientos",
        route: "/admin/entregas",
        items: [
          { id: "dashboard", label: "Movimientos" },
          { id: "solicitudes", label: "Solicitudes" },
          { id: "agencias", label: "Agencias" },
        ],
      },
      {
        key: "configuracion",
        label: "Configuración",
        route: "/admin/configuracion",
        queryParams: { grupo: "dashboard" },
        items: [
          { id: "dashboard", label: "Config" },
          { id: "cuenta", label: "Cuenta" },
          { id: "bodega", label: "Bodega" },
          { id: "qr", label: "QR" },
          { id: "flujos", label: "Flujos" },
          { id: "sistema", label: "Sistema" },
        ],
      },
    ];

    if (this.auth.canManageUsuarios()) {
      sections.push({
        key: "usuarios",
        label: "Gestión de usuarios",
        route: "/admin/agenda",
        items: [
          { id: "dashboard", label: "Usuarios" },
          { id: "bodegueros", label: "Bodegueros" },
          { id: "colaboradores", label: "Usuarios" },
          { id: "agencias", label: "Agencias" },
        ],
      });
    }

    return sections;
  });

  readonly activeSectionKey = computed(() => {
    const url = this.router.url;
    if (this.mode() === "portal") {
      if (url.includes("/portal/solicitud")) return "solicitar";
      if (url.includes("/portal/movimientos")) return "movimientos";
      if (url.includes("/portal/equipo")) return "equipo";
      return "existencias";
    }
    if (url.includes("/admin/entregas")) return "movimientos";
    if (url.includes("/admin/configuracion")) return "configuracion";
    if (url.includes("/admin/agenda")) return "usuarios";
    return "inventario";
  });

  sectionOpen(label: string): boolean {
    return !!this.shell.expandedSections()[label];
  }

  /**
   * Atajos del acordeón: solo usa el bottom-nav vivo si pertenece a ESA sección
   * (`sectionKey`). Evita que Inventario muestre ítems de Movimientos por contexto stale.
   */
  drawerItemsFor(sec: DrawerSectionDef): { id: string; label: string }[] {
    const liveKey = this.shell.sectionKey();
    const liveItems = this.shell.items();
    if (sec.key === liveKey && liveItems.length > 0) {
      return liveItems.map((i) => ({ id: i.id, label: i.label }));
    }
    return sec.items;
  }

  isDrawerItemActive(sec: DrawerSectionDef, itemId: string): boolean {
    if (sec.key !== this.shell.sectionKey()) return false;
    return this.shell.items().some((i) => i.id === itemId && i.active);
  }

  toggleSection(label: string): void {
    this.shell.toggleSection(label);
  }

  /**
   * Redirección parametrizada: el destino viaja en la URL (`?vista=`,
   * o `?grupo=` en Configuración) y cada página lo aplica leyendo sus
   * query params. `nav` es un nonce que fuerza a que la URL siempre
   * cambie, para que el router nunca se salte la navegación aunque se
   * toque el mismo botón dos veces o ya estemos en la sección.
   */
  onDrawerItem(sec: DrawerSectionDef, itemId: string): void {
    this.shell.closeDrawer();
    const nav = Date.now().toString(36);

    if (sec.key === "configuracion") {
      if (itemId === "dashboard") {
        this.configNav.pedirPanelPrincipal();
      }
      void this.router.navigate([sec.route], {
        queryParams: { grupo: itemId, nav },
      });
      return;
    }

    void this.router.navigate([sec.route], {
      queryParams: { ...(sec.queryParams ?? {}), vista: itemId, nav },
    });
  }

  openDrawer(): void {
    this.shell.collapseAllSections();
    this.cerrarNotifs();
    this.shell.openDrawer();
  }

  closeDrawer(): void {
    this.shell.closeDrawer();
  }

  goConfig(): void {
    if (this.mode() === "portal") {
      void this.router.navigateByUrl("/portal/bodega");
      return;
    }
    this.configNav.pedirPanelPrincipal();
    void this.router.navigate(["/admin/configuracion"], {
      queryParams: { grupo: "dashboard" },
    });
  }

  logout(): void {
    this.shell.closeDrawer();
    this.auth.logoutAndRedirect(this.router);
  }

  toggleTheme(): void {
    this.theme.toggle();
  }

  onAgencia(uuid: string): void {
    this.agenciaScope.setAgencia(uuid);
    this.shell.agencyPickerOpen.set(false);
    this.adminNotifs.sincronizarAhora();
  }

  toggleNotifs(event: Event): void {
    event.stopPropagation();
    const abrir = !this.notifsOpen();
    this.notifsOpen.set(abrir);
    if (!abrir) return;

    this.shell.closeDrawer();
    if (this.mode() === "admin") {
      this.adminNotifs.sincronizarAhora();
    } else {
      this.portalNotifs.sincronizarAhora();
    }
  }

  cerrarNotifs(): void {
    this.notifsOpen.set(false);
  }

  irNotifAdmin(n: {
    id: string;
    solicitudUuid: string;
    lineaUuid: string;
    agenciaUuid: string;
  }): void {
    this.adminNotifs.marcarLeida(n.id);
    this.cerrarNotifs();
    void this.router.navigate(["/admin/entregas"], {
      queryParams: {
        linea: n.lineaUuid,
        solicitud: n.solicitudUuid,
        agencia: n.agenciaUuid,
        vista: "solicitudes",
      },
    });
  }

  irNotifPortal(notif: PortalNotificacion): void {
    this.cerrarNotifs();
    // Se marca por el id del propio aviso. Antes se componía uno
    // —`atraso-${solicitudId}`— que era el esquema de la maqueta; ahora los
    // ids los pone el servidor y aquel nunca habría coincidido.
    this.portalNotifs.marcarLeida(notif.id);
    // Se navega SIEMPRE con la línea en la URL, incluso estando ya en
    // Movimientos: `navigateByUrl` a la misma ruta no hace nada, y por eso
    // pulsar un aviso desde esa misma pantalla parecía no responder. Con el
    // parámetro la URL cambia, la pantalla reacciona y te deja en la tarjeta.
    void this.router.navigate(["/portal/movimientos"], {
      queryParams: notif.lineaId ? { linea: notif.lineaId } : {},
    });
  }

  iconPath(icon: MobileNavIcon): string {
    const map: Record<MobileNavIcon, string> = {
      panel: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
      equipos: "M3 4h18v12H3zM8 20h8M12 16v4",
      perifericos: "M12 2a6 6 0 0 0-6 6v8a6 6 0 0 0 12 0V8a6 6 0 0 0-6-6zM12 6v4",
      audio: "M11 5 6 9H3v6h3l5 4zM15 9a3 3 0 0 1 0 6M18 6a7 7 0 0 1 0 12",
      filmacion: "M4 8h4l2-2h4l2 2h4v10H4V8zM15 13a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
      bodega: "M3 21V8l9-4 9 4v13M3 21h18M8 21v-7h8v7",
      movimientos: "M3 3v18h18M7 14l3-4 3 3 4-6",
      solicitudes: "M3 12h5l2 3h4l2-3h5M5 6 3 12v6h18v-6l-2-6z",
      agencias: "M3 21h18M6 21V7l7-4v18M18 21V11l-5-3",
      usuarios: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
      bodegueros: "M3 21V8l9-4 9 4v13M3 21h18M8 21v-7h8v7",
      config:
        "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 2v3M12 19v3M5 5l2 2M17 17l2 2M2 12h3M19 12h3M5 19l2-2M17 7l2-2",
      cuenta: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
      flujos: "M13 2 3 14h7l-1 8 10-12h-7z",
      sistema: "M3 4h18v12H3zM8 20h8M12 16v4",
      pendientes: "M12 8v4l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
      aprobadas: "M20 6 9 17l-5-5",
      rechazadas: "M18 6 6 18M6 6l12 12",
      prestamo: "M12 8v4l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
      historial: "M3 3v18h18M7 14l3-4 3 3 4-6",
      solicitar: "M12 5v14M5 12h14",
      default: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
    };
    return map[icon] ?? map.default;
  }

  @HostListener("document:keydown.escape")
  onEscape(): void {
    this.closeDrawer();
    this.cerrarNotifs();
  }

  @HostListener("document:click", ["$event"])
  onDocumentClick(event: MouseEvent): void {
    const target = event.target as Element | null;
    if (!target) return;
    const host = this.notifMenu()?.nativeElement;
    if (host?.contains(target)) return;
    if (target.closest(".mchrome__notif-panel")) return;
    this.cerrarNotifs();
  }
}
