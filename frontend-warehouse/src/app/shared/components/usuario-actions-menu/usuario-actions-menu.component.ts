import { DOCUMENT } from '@angular/common';
import {
  AfterViewInit,
  booleanAttribute,
  Component,
  ElementRef,
  EventEmitter,
  HostListener,
  inject,
  Input,
  OnDestroy,
  Output,
  Renderer2,
  signal,
  ViewChild,
} from '@angular/core';

interface MenuPosition {
  top: number;
  left: number;
}

@Component({
  selector: 'app-usuario-actions-menu',
  standalone: true,
  templateUrl: './usuario-actions-menu.component.html',
  styleUrl: './usuario-actions-menu.component.scss',
})
export class UsuarioActionsMenuComponent implements AfterViewInit, OnDestroy {
  private readonly document = inject(DOCUMENT);
  private readonly renderer = inject(Renderer2);
  private readonly host = inject(ElementRef<HTMLElement>);

  @Input({ transform: booleanAttribute }) activo = true;
  @Input({ transform: booleanAttribute }) disabled = false;
  @Output() editar = new EventEmitter<void>();
  @Output() toggleActivo = new EventEmitter<void>();

  @ViewChild('trigger') private triggerRef?: ElementRef<HTMLButtonElement>;
  @ViewChild('menu') private menuRef?: ElementRef<HTMLElement>;

  readonly abierto = signal(false);
  readonly abrirArriba = signal(false);
  readonly menuPos = signal<MenuPosition>({ top: 0, left: 0 });

  private ignoreCloseUntil = 0;

  ngAfterViewInit(): void {
    this.montarMenuEnBody();
  }

  ngOnDestroy(): void {
    const menu = this.menuRef?.nativeElement;
    if (menu?.parentElement === this.document.body) {
      this.renderer.removeChild(this.document.body, menu);
    }
  }

  toggleMenu(event: MouseEvent): void {
    event.stopPropagation();
    if (this.disabled) return;

    if (this.abierto()) {
      this.cerrarMenu();
      return;
    }

    this.ignoreCloseUntil = Date.now() + 120;

    const trigger = this.triggerRef?.nativeElement;
    if (trigger) {
      const rect = trigger.getBoundingClientRect();
      this.menuPos.set({
        top: rect.bottom + 8,
        left: Math.max(12, rect.right - 168),
      });
    }

    this.montarMenuEnBody();
    this.abierto.set(true);
    requestAnimationFrame(() => this.posicionarMenu());
  }

  onEditar(event: Event): void {
    event.stopPropagation();
    this.cerrarMenu();
    this.editar.emit();
  }

  onToggleActivo(event: Event): void {
    event.stopPropagation();
    this.cerrarMenu();
    this.toggleActivo.emit();
  }

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent): void {
    if (!this.abierto() || Date.now() < this.ignoreCloseUntil) return;

    const target = event.target as Node;
    if (this.host.nativeElement.contains(target)) return;
    if (this.menuRef?.nativeElement.contains(target)) return;

    this.cerrarMenu();
  }

  @HostListener('window:scroll')
  @HostListener('window:resize')
  onViewportChange(): void {
    if (this.abierto()) this.posicionarMenu();
  }

  private cerrarMenu(): void {
    this.abierto.set(false);
  }

  private montarMenuEnBody(): void {
    const menu = this.menuRef?.nativeElement;
    if (!menu || menu.parentElement === this.document.body) return;
    this.renderer.appendChild(this.document.body, menu);
  }

  private posicionarMenu(): void {
    const trigger = this.triggerRef?.nativeElement;
    const menu = this.menuRef?.nativeElement;
    if (!trigger || !menu) return;

    const rect = trigger.getBoundingClientRect();
    const menuW = menu.offsetWidth || 168;
    const menuH = menu.offsetHeight || 92;
    const gap = 8;
    const margin = 12;

    let top = rect.bottom + gap;
    let abrirArriba = false;

    if (top + menuH > window.innerHeight - margin) {
      top = rect.top - menuH - gap;
      abrirArriba = true;
    }

    top = Math.max(margin, Math.min(top, window.innerHeight - menuH - margin));

    let left = rect.right - menuW;
    left = Math.max(margin, Math.min(left, window.innerWidth - menuW - margin));

    this.abrirArriba.set(abrirArriba);
    this.menuPos.set({ top, left });
  }
}
