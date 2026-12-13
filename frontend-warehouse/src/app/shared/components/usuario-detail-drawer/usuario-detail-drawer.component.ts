import {
  booleanAttribute,
  Component,
  EventEmitter,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
} from '@angular/core';
import { StatusBadgeComponent } from '../status-badge/status-badge.component';

export interface UsuarioDetalleData {
  uuid: string;
  nombre: string;
  correo: string;
  iniciales: string;
  rol: string;
  agencia: string;
  bodega: string | null;
  activo: boolean;
}

const DRAWER_MS = 380;

@Component({
  selector: 'app-usuario-detail-drawer',
  standalone: true,
  imports: [StatusBadgeComponent],
  templateUrl: './usuario-detail-drawer.component.html',
  styleUrl: './usuario-detail-drawer.component.scss',
})
export class UsuarioDetailDrawerComponent implements OnChanges, OnDestroy {
  @Input({ transform: booleanAttribute }) open = false;
  @Input() usuario: UsuarioDetalleData | null = null;
  @Output() closed = new EventEmitter<void>();
  @Output() editar = new EventEmitter<void>();

  drawerVisible = false;
  drawerOpen = false;
  private closing = false;
  private closeTimer: ReturnType<typeof setTimeout> | null = null;

  ngOnChanges(changes: SimpleChanges): void {
    if (!changes['open']) return;

    if (this.open) {
      this.closing = false;
      if (this.closeTimer) {
        clearTimeout(this.closeTimer);
        this.closeTimer = null;
      }
      this.drawerVisible = true;
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          this.drawerOpen = true;
        });
      });
      return;
    }

    if (this.drawerVisible && !this.closing) {
      this.iniciarCierre(false);
    }
  }

  ngOnDestroy(): void {
    if (this.closeTimer) clearTimeout(this.closeTimer);
  }

  cerrar(): void {
    this.iniciarCierre(true);
  }

  onEditar(): void {
    this.editar.emit();
    this.iniciarCierre(true);
  }

  private iniciarCierre(emitClosed: boolean): void {
    if (this.closing && !emitClosed) return;
    this.closing = true;
    this.drawerOpen = false;
    if (this.closeTimer) clearTimeout(this.closeTimer);
    this.closeTimer = setTimeout(() => {
      this.drawerVisible = false;
      this.closing = false;
      this.closeTimer = null;
      if (emitClosed) this.closed.emit();
    }, DRAWER_MS);
  }
}
