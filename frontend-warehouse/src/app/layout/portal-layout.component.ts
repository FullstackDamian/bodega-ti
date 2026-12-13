import { DatePipe } from "@angular/common";
import {
  Component,
  ElementRef,
  HostListener,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from "@angular/core";
import {
  Router,
  RouterLink,
  RouterLinkActive,
  RouterOutlet,
} from "@angular/router";
import { AuthSessionService } from "../core/services/auth-session.service";
import { PortalNotificacion } from "../core/models/portal-notificacion.model";
import { PortalNotificacionesService } from "../core/services/portal-notificaciones.service";
import { ThemeService } from "../core/services/theme.service";
import { MobileChromeComponent } from "./mobile-chrome/mobile-chrome.component";

@Component({
  selector: "app-portal-layout",
  standalone: true,
  imports: [
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    DatePipe,
    MobileChromeComponent,
  ],
  templateUrl: "./portal-layout.component.html",
  styleUrls: ["./portal-layout.component.scss", "./main-layout.component.scss"],
})
export class PortalLayoutComponent implements OnInit {
  readonly theme = inject(ThemeService);
  readonly auth = inject(AuthSessionService);
  readonly notificaciones = inject(PortalNotificacionesService);
  private readonly router = inject(Router);

  readonly panelNotifsAbierto = signal(false);
  readonly notifMenu = viewChild<ElementRef<HTMLElement>>("notifMenu");

  /** Nombre/código real desde /me (agencia asignada en BD). */
  readonly agenciaLabelTopbar = computed(
    () => this.auth.agenciaLabel() || null,
  );

  ngOnInit(): void {
    this.auth.refreshSession().subscribe({
      next: () => {
        if (this.auth.redirectIfMustChangePassword(this.router)) return;
        this.notificaciones.sincronizarAhora();
      },
    });
  }

  toggleNotificaciones(event: Event): void {
    event.stopPropagation();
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

  irAMovimientos(notif: PortalNotificacion): void {
    this.cerrarNotificaciones();
    this.notificaciones.marcarLeida(notif.id);
    // Se navega SIEMPRE con la línea en la URL, incluso estando ya en
    // Movimientos: `navigateByUrl` a la misma ruta no hace nada, y por eso
    // pulsar un aviso desde esa misma pantalla parecía no responder. Con el
    // parámetro la URL cambia, la pantalla reacciona y te deja en la tarjeta.
    void this.router.navigate(["/portal/movimientos"], {
      queryParams: notif.lineaId ? { linea: notif.lineaId } : {},
    });
  }

  @HostListener("document:keydown.escape")
  onEscape(): void {
    this.cerrarNotificaciones();
  }

  @HostListener("document:click", ["$event"])
  onDocumentClick(event: MouseEvent): void {
    const host = this.notifMenu()?.nativeElement;
    if (!host?.contains(event.target as Node)) {
      this.cerrarNotificaciones();
    }
  }
}
