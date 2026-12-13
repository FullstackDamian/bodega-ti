import { Injectable, signal } from "@angular/core";
import type { IconoCategoria } from "../utils/categoria-icono.utils";

export type MobileNavIcon =
  | "panel"
  | IconoCategoria
  | "bodega"
  | "movimientos"
  | "solicitudes"
  | "agencias"
  | "usuarios"
  | "bodegueros"
  | "config"
  | "cuenta"
  | "flujos"
  | "sistema"
  | "pendientes"
  | "aprobadas"
  | "rechazadas"
  | "prestamo"
  | "historial"
  | "solicitar"
  | "default";

/** Clave de sección del shell (topbar / drawer). */
export type MobileSectionKey =
  | "inventario"
  | "movimientos"
  | "configuracion"
  | "usuarios"
  | "existencias"
  | "solicitar"
  | "mismovimientos"
  | "equipo"
  | "";

export interface MobileNavItem {
  id: string;
  label: string;
  active: boolean;
  icon: MobileNavIcon;
  /** Icono propio de la categoría, relleno. Si está, sustituye a `icon`. */
  trazoPropio?: string | null;
  badge?: number;
  /** Ejecuta la navegación interna de la vista (setVistaPanel, etc.). */
  run: () => void;
}

/** FAB "+" (esquina inf. derecha) — mock: Inventario y Gestión de usuarios. */
export interface MobileFabAction {
  ariaLabel: string;
  run: () => void;
}

export interface MobileShellContext {
  /** Sección a la que pertenecen estos ítems del bottom-nav / atajos. */
  sectionKey: MobileSectionKey;
  viewTitle: string;
  sectionTitle: string;
  items: MobileNavItem[];
  /** Si se omite o es null, el FAB se oculta. */
  fab?: MobileFabAction | null;
}

/**
 * Estado del chrome móvil (header / bottom nav / drawer).
 * Cada página sincroniza su rail vía `setContext`; el layout renderiza el chrome.
 */
@Injectable({ providedIn: "root" })
export class MobileShellService {
  readonly sectionKey = signal<MobileSectionKey>("");
  readonly viewTitle = signal("Panel");
  readonly sectionTitle = signal("");
  readonly items = signal<MobileNavItem[]>([]);
  readonly fab = signal<MobileFabAction | null>(null);
  readonly drawerOpen = signal(false);
  readonly agencyPickerOpen = signal(false);
  readonly expandedSections = signal<Record<string, boolean>>({});

  setContext(ctx: MobileShellContext): void {
    this.sectionKey.set(ctx.sectionKey);
    this.viewTitle.set(ctx.viewTitle);
    this.sectionTitle.set(ctx.sectionTitle);
    this.items.set(ctx.items);
    this.fab.set(ctx.fab ?? null);
  }

  /**
   * Limpia el chrome solo si este dueño sigue activo.
   * Evita que el `ngOnDestroy` de la página saliente borre el contexto
   * que la página entrante ya publicó (race en navegación).
   */
  clearContextIfOwner(owner: MobileSectionKey): void {
    if (this.sectionKey() === owner) {
      this.clearContext();
    }
  }

  clearContext(): void {
    this.sectionKey.set("");
    this.items.set([]);
    this.viewTitle.set("Panel");
    this.sectionTitle.set("");
    this.fab.set(null);
  }

  openDrawer(): void {
    this.drawerOpen.set(true);
  }

  closeDrawer(): void {
    this.drawerOpen.set(false);
    this.agencyPickerOpen.set(false);
  }

  toggleDrawer(): void {
    if (this.drawerOpen()) this.closeDrawer();
    else this.openDrawer();
  }

  toggleAgencyPicker(): void {
    this.agencyPickerOpen.update((v) => !v);
  }

  toggleSection(label: string): void {
    this.expandedSections.update((m) => ({ ...m, [label]: !m[label] }));
  }

  ensureSectionExpanded(label: string): void {
    this.expandedSections.update((m) =>
      m[label] ? m : { ...m, [label]: true },
    );
  }

  /** Al abrir el drawer: todos los acordeones cerrados. */
  collapseAllSections(): void {
    this.expandedSections.set({});
  }
}
