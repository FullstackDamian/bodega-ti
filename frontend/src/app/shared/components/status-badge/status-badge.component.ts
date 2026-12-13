import { Component, Input } from '@angular/core';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-status-badge',
  standalone: true,
  imports: [CommonModule],
  template: `<span
    class="badge"
    [class.badge--dinamico]="tieneColoresDinamicos"
    [ngClass]="tieneColoresDinamicos ? null : ('badge--' + tipo)"
    [style.background-color]="tieneColoresDinamicos ? fondoColor : null"
    [style.color]="tieneColoresDinamicos ? textoColor : null"
  >{{ label }}</span>`,
  styles: [
    `
      .badge {
        display: inline-flex;
        align-items: center;
        padding: 0.2rem 0.55rem;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        text-transform: uppercase;
        max-width: 100%;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      .badge--dinamico {
        text-transform: uppercase;
      }

      .badge--disponible {
        background: #ecfdf5;
        color: var(--ui-status-success);
      }

      .badge--no_disponible,
      .badge--en_uso {
        background: #fef2f2;
        color: var(--ui-status-danger);
      }

      .badge--en_mantenimiento {
        background: #fff7ed;
        color: var(--ui-status-amber);
      }

      .badge--reservado {
        background: #f5f3ff;
        color: var(--ui-status-violet);
      }

      .badge--chatarra {
        background: #f1f5f9;
        color: var(--ui-status-slate);
      }

      [class*='badge--inicial_'] {
        background: #f1f5f9;
        color: var(--ui-status-slate);
      }

      .badge--inicial_nuevo {
        background: #eff6ff;
        color: var(--ui-status-info);
      }

      .badge--inicial_sellado {
        background: #ecfeff;
        color: #0e7490;
      }

      .badge--inicial_reacondicionado {
        background: #fdf2f8;
        color: var(--ui-status-pink);
      }

      .badge--inicial_usado {
        background: #f1f5f9;
        color: var(--ui-status-slate);
      }

      .badge--pendiente {
        background: #f1f5f9;
        color: var(--ui-status-slate);
      }

      .badge--aprobada {
        background: #eff6ff;
        color: var(--ui-blue-700);
      }

      .badge--rechazada,
      .badge--cancelada {
        background: var(--surface-muted);
        color: var(--text-muted);
      }

      .badge--entregada {
        background: #eff6ff;
        color: var(--ui-blue-700);
      }

      .badge--devolucion_solicitada {
        background: #fff7ed;
        color: var(--ui-status-amber);
      }

      .badge--extension_solicitada {
        background: #fff7ed;
        color: var(--ui-status-amber);
      }

      .badge--plazo_extendido {
        background: #ecfeff;
        color: #0e7490;
      }

      .badge--devuelta {
        background: #ecfdf5;
        color: var(--ui-status-success);
      }
    `,
  ],
})
export class StatusBadgeComponent {
  @Input({ required: true }) label!: string;
  @Input({ required: true }) tipo!: string;
  @Input() fondoColor?: string | null;
  @Input() textoColor?: string | null;

  get tieneColoresDinamicos(): boolean {
    return Boolean(this.fondoColor?.trim() && this.textoColor?.trim());
  }
}
