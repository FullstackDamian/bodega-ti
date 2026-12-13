import {
  Component,
  HostListener,
  OnInit,
  inject,
  signal,
  computed,
  ElementRef,
  viewChild,
} from "@angular/core";
import { DatePipe } from "@angular/common";
import {
  Router,
  RouterLink,
  RouterLinkActive,
  RouterOutlet,
} from "@angular/router";
import { AdminNotificacionesService } from "../core/services/admin-notificaciones.service";
import { AgenciaScopeService } from "../core/services/agencia-scope.service";
import { AuthSessionService } from "../core/services/auth-session.service";
import { ConfiguracionNavService } from "../core/services/configuracion-nav.service";
import { ThemeService } from "../core/services/theme.service";
import { MobileChromeComponent } from "./mobile-chrome/mobile-chrome.component";
import { agenciaMostrarSubtitulo } from "../core/models/agencia.model";

interface ProfileMenuItem {
  id: string;
  label: string;
  hint?: string;
  route?: string;
  queryParams?: Record<string, string>;
  action?: "theme" | "logout";
  danger?: boolean;
  dividerBefore?: boolean;
}

@Component({
  selector: "app-main-layout",
  standalone: true,
  imports: [
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    DatePipe,
    MobileChromeComponent,
  ],
  templateUrl: "./main-layout.component.html",
  styleUrl: "./main-layout.component.scss",
})
export class MainLayoutComponent implements OnInit {
  readonly theme = inject(ThemeService);
  readonly auth = inject(AuthSessionService);
  readonly agenciaScope = inject(AgenciaScopeService);
  readonly agenciaMostrarSubtitulo = agenciaMostrarSubtitulo;
  readonly notificaciones = inject(AdminNotificacionesService);
  private readonly configNav = inject(ConfiguracionNavService);
  private readonly router = inject(Router);

  readonly profileMenuOpen = signal(false);
  readonly agenciaMenuOpen = signal(false);
  readonly panelNotifsAbierto = signal(false);
  readonly profileMenu = viewChild<ElementRef<HTMLElement>>("profileMenu");
  readonly agenciaMenu = viewChild<ElementRef<HTMLElement>>("agenciaMenu");
  readonly notifMenu = viewChild<ElementRef<HTMLElement>>("notifMenu");

  readonly labelAgenciaActiva = computed(() => {
    const ag = this.agenciaScope.agenciaSeleccionada();
    if (!ag) return "…";
    return (ag.codigo || ag.nombre || "…").trim();
  });

  readonly menuItems = computed((): ProfileMenuItem[] => {
    const items: ProfileMenuItem[] = [
      {
        id: "perfil",
        label: "Mi perfil",
        hint: "Datos y seguridad",
        route: "/admin/configuracion",
        queryParams: { grupo: "cuenta", seccion: "perfil" },
      },
      {
        id: "config",
        label: "Configuración",
        hint: "Bodegas, flujos y sistema",
        route: "/admin/configuracion",
        queryParams: { grupo: "dashboard" },
      },
    ];

    if (this.auth.canManageUsuarios()) {
      items.push({
        id: "usuarios",
        label: "Gestión de usuarios",
        hint: "Roles y accesos",
        route: "/admin/agenda",
      });
    }

    items.push(
      {
        id: "theme",
        label: "Modo oscuro",
        action: "theme",
        dividerBefore: true,
      },
      {
        id: "logout",
        label: "Cerrar sesión",
        action: "logout",
        danger: true,
        dividerBefore: true,
      },
    );

    return items;
  });

  ngOnInit(): void {
    // Relee /me antes de fijar el alcance de agencia (bodeguero no debe caer a ANDES por carrera).
    this.auth.refreshSession().subscribe({
      next: () => {
        if (this.auth.redirectIfMustChangePassword(this.router)) return;
        this.agenciaScope.init();
        this.notificaciones.sincronizarAhora();
      },
      error: () => {
        this.agenciaScope.init();
        this.notificaciones.sincronizarAhora();
      },
    });
  }

  onAgenciaScopeChange(uuid: string, event?: Event): void {
    event?.stopPropagation();
    this.agenciaScope.setAgencia(uuid);
    this.closeAgenciaMenu();
    this.notificaciones.sincronizarAhora();
  }

  toggleAgenciaMenu(event: Event): void {
    event.stopPropagation();
    this.closeProfileMenu();
    this.cerrarNotificaciones();
    this.agenciaMenuOpen.update((open) => !open);
  }

  closeAgenciaMenu(): void {
    this.agenciaMenuOpen.set(false);
  }

  toggleNotificaciones(event: Event): void {
    event.stopPropagation();
    this.closeProfileMenu();
    this.closeAgenciaMenu();
    const abrir = !this.panelNotifsAbierto();
    this.panelNotifsAbierto.set(abrir);
    if (abrir) this.notificaciones.sincronizarAhora();
  }

  cerrarNotificaciones(): void {
    this.panelNotifsAbierto.set(false);
  }

  marcarTodasLeidas(): void {
    this.notificaciones.marcarTodasLeidas();
  }

  irASolicitud(n: {
    id: string;
    solicitudUuid: string;
    lineaUuid: string;
    agenciaUuid: string;
  }): void {
    this.notificaciones.marcarLeida(n.id);
    this.cerrarNotificaciones();
    void this.router.navigate(["/admin/entregas"], {
      queryParams: {
        linea: n.lineaUuid,
        solicitud: n.solicitudUuid,
        agencia: n.agenciaUuid,
        vista: "solicitudes",
      },
    });
  }

  toggleProfileMenu(event: Event): void {
    event.stopPropagation();
    this.closeAgenciaMenu();
    this.cerrarNotificaciones();
    this.profileMenuOpen.update((open) => !open);
  }

  closeProfileMenu(): void {
    this.profileMenuOpen.set(false);
  }

  onMenuAction(item: ProfileMenuItem, event: Event): void {
    event.stopPropagation();
    this.closeProfileMenu();

    if (item.action === "theme") {
      this.theme.toggle();
      return;
    }

    if (item.action === "logout") {
      this.auth.logoutAndRedirect(this.router);
      return;
    }

    if (item.route) {
      if (item.id === "config") {
        this.irAConfiguracionPanelPrincipal();
        return;
      }
      void this.router.navigate([item.route], {
        queryParams: item.queryParams ?? {},
      });
    }
  }

  /** Siempre al panel principal (rail Config), desde cualquier vista. */
  irAConfiguracionPanelPrincipal(): void {
    this.configNav.pedirPanelPrincipal();
    void this.router.navigate(["/admin/configuracion"], {
      queryParams: { grupo: "dashboard" },
    });
  }

  menuItemLabel(item: ProfileMenuItem): string {
    if (item.action === "theme") {
      return this.theme.theme() === "dark" ? "Modo claro" : "Modo oscuro";
    }
    return item.label;
  }

  @HostListener("document:keydown.escape")
  onEscape(): void {
    this.closeProfileMenu();
    this.closeAgenciaMenu();
    this.cerrarNotificaciones();
  }

  @HostListener("document:click", ["$event"])
  onDocumentClick(event: MouseEvent): void {
    const target = event.target as Node;
    const profileHost = this.profileMenu()?.nativeElement;
    if (!profileHost?.contains(target)) {
      this.closeProfileMenu();
    }
    const agenciaHost = this.agenciaMenu()?.nativeElement;
    if (!agenciaHost?.contains(target)) {
      this.closeAgenciaMenu();
    }
    const notifHost = this.notifMenu()?.nativeElement;
    if (!notifHost?.contains(target)) {
      this.cerrarNotificaciones();
    }
  }
}
