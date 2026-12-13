import { DatePipe, DOCUMENT } from '@angular/common';
import {
  booleanAttribute,
  Component,
  ElementRef,
  EventEmitter,
  HostListener,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  Renderer2,
  SimpleChanges,
  ViewChild,
  inject,
  signal,
} from '@angular/core';
import { Observable, forkJoin, of } from 'rxjs';
import { catchError, finalize, map, switchMap } from 'rxjs/operators';
import { Articulo, ArticuloJsonMap } from '../../../core/models/articulo.model';
import { labelEstadoInicial } from '../../../core/models/estado-inicial.model';
import { ArticuloApiService } from '../../../core/services/articulo-api.service';
import { EstadoCatalogoService } from '../../../core/services/estado-catalogo.service';
import { BadgeEstadoView } from '../../../core/utils/estado-colores.utils';
import { StatusBadgeComponent } from '../status-badge/status-badge.component';

const DRAWER_MS = 380;
const NO_APLICA = 'no aplica';
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const CONDICION_LABELS: { key: string; label: string }[] = [
  { key: 'condiciones_fisicas', label: 'Condiciones físicas' },
  { key: 'condiciones_esteticas', label: 'Condiciones estéticas' },
  { key: 'condiciones_funcionales', label: 'Condiciones funcionales' },
  { key: 'fallas_internas', label: 'Fallas internas' },
];

const SPEC_LABELS: { key: string; label: string }[] = [
  { key: 'procesador', label: 'Procesador' },
  { key: 'ram', label: 'RAM' },
  { key: 'almacenamiento', label: 'Almacenamiento' },
  { key: 'grafica', label: 'Gráfica' },
];

const INCLUIDO_LABELS: Record<string, string> = {
  cable_alimentacion: 'Cable de alimentación',
  teclado: 'Teclado',
  mouse: 'Mouse',
  monitor: 'Monitor',
  cargador_notebook: 'Cargador notebook',
  cargador: 'Cargador',
};

@Component({
  selector: 'app-articulo-detalle-drawer',
  standalone: true,
  imports: [DatePipe, StatusBadgeComponent],
  templateUrl: './articulo-detalle-drawer.component.html',
  styleUrl: './articulo-detalle-drawer.component.scss',
})
export class ArticuloDetalleDrawerComponent implements OnChanges, OnDestroy {
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly estadoCatalogo = inject(EstadoCatalogoService);
  private readonly document = inject(DOCUMENT);
  private readonly renderer = inject(Renderer2);
  readonly labelEstadoInicial = labelEstadoInicial;

  @Input({ transform: booleanAttribute }) open = false;
  /** Fila de listado (puede venir sin ficha); se recarga el detalle completo. */
  @Input() articulo: Articulo | null = null;
  @Output() closed = new EventEmitter<void>();

  @ViewChild('lightbox') private lightboxRef?: ElementRef<HTMLElement>;

  drawerVisible = false;
  drawerOpen = false;
  private closing = false;
  private closeTimer: ReturnType<typeof setTimeout> | null = null;
  private loadSeq = 0;
  private bodyOverflowPrev: string | null = null;

  readonly cargando = signal(false);
  /** true solo cuando ficha + nombres de incluidos están listos (evita parpadeo). */
  readonly fichaLista = signal(false);
  readonly error = signal<string | null>(null);
  readonly detalle = signal<Articulo | null>(null);
  /** uuid → "serie — nombre" para slots de incluidos. */
  readonly nombresIncluidos = signal<Record<string, string>>({});
  /** Lightbox ampliado al hacer clic en la foto. */
  readonly imagenAmpliada = signal(false);

  readonly condicionLabels = CONDICION_LABELS;
  readonly specLabels = SPEC_LABELS;

  ngOnChanges(changes: SimpleChanges): void {
    if (!changes['open'] && !changes['articulo']) return;

    if (this.open && this.articulo) {
      this.estadoCatalogo.cargar().subscribe();
      this.closing = false;
      if (this.closeTimer) {
        clearTimeout(this.closeTimer);
        this.closeTimer = null;
      }
      this.error.set(null);
      this.nombresIncluidos.set({});
      this.fichaLista.set(false);
      this.imagenAmpliada.set(false);
      this.restaurarBodyScroll();
      // Cabecera inmediata con datos de la fila; el cuerpo espera el GET.
      this.detalle.set(this.articulo);
      this.drawerVisible = true;
      this.cargarDetalle(this.articulo);
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          this.drawerOpen = true;
        });
      });
      return;
    }

    if (!this.open && this.drawerVisible && !this.closing) {
      this.iniciarCierre(false);
    }
  }

  ngOnDestroy(): void {
    if (this.closeTimer) clearTimeout(this.closeTimer);
    this.restaurarBodyScroll();
    this.desmontarLightboxDelBody();
  }

  @HostListener('document:keydown.escape', ['$event'])
  onEscape(event: Event): void {
    if (!this.drawerVisible) return;
    if (this.imagenAmpliada()) {
      event.preventDefault();
      event.stopPropagation();
      this.cerrarImagenAmpliada();
      return;
    }
  }

  cerrar(): void {
    if (this.imagenAmpliada()) {
      this.cerrarImagenAmpliada();
      return;
    }
    this.iniciarCierre(true);
  }

  ampliarImagen(event: Event): void {
    event.stopPropagation();
    const url = this.detalle()?.imagen_url?.trim();
    if (!url || !this.fichaLista()) return;
    this.imagenAmpliada.set(true);
    this.bloquearBodyScroll();
    // Fuera del árbol con transform (drawer/layout) para centrar en el viewport.
    requestAnimationFrame(() => {
      requestAnimationFrame(() => this.montarLightboxEnBody());
    });
  }

  cerrarImagenAmpliada(event?: Event): void {
    event?.stopPropagation();
    this.imagenAmpliada.set(false);
    this.restaurarBodyScroll();
  }

  private montarLightboxEnBody(): void {
    const el = this.lightboxRef?.nativeElement;
    if (!el || el.parentElement === this.document.body) return;
    this.renderer.appendChild(this.document.body, el);
  }

  private desmontarLightboxDelBody(): void {
    const el = this.lightboxRef?.nativeElement;
    if (el?.parentElement === this.document.body) {
      this.renderer.removeChild(this.document.body, el);
    }
  }

  private bloquearBodyScroll(): void {
    if (this.bodyOverflowPrev !== null) return;
    this.bodyOverflowPrev = this.document.body.style.overflow;
    this.renderer.setStyle(this.document.body, 'overflow', 'hidden');
  }

  private restaurarBodyScroll(): void {
    if (this.bodyOverflowPrev === null) return;
    this.renderer.setStyle(this.document.body, 'overflow', this.bodyOverflowPrev);
    this.bodyOverflowPrev = null;
  }

  textoFicha(value: string | null | undefined): string {
    const text = (value ?? '').trim();
    if (!text || text.toLowerCase() === NO_APLICA) return '—';
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  valorJson(map: ArticuloJsonMap | undefined, key: string): string {
    return this.textoFicha(map?.[key] == null ? '' : String(map[key]));
  }

  tieneComponentes(art: Articulo): boolean {
    return this.specLabels.some(
      (s) => this.valorJson(art.especificacion, s.key) !== '—',
    );
  }

  esCategoriaBodega(art: Articulo): boolean {
    const n = (art.categoria_nombre ?? '')
      .trim()
      .normalize('NFD')
      .replace(/\p{M}/gu, '')
      .toLowerCase();
    return n.startsWith('bodega') || n.startsWith('stand');
  }

  condicionLabelsVisibles(art: Articulo): { key: string; label: string }[] {
    if (!this.esCategoriaBodega(art)) return this.condicionLabels;
    return this.condicionLabels.filter(
      (c) =>
        c.key === 'condiciones_fisicas' || c.key === 'condiciones_esteticas',
    );
  }

  badgeInventario(art: Articulo): BadgeEstadoView {
    return this.estadoCatalogo.badgeInventario({
      estado_nombre: art.estado_nombre,
      estado_codigo: art.estado_codigo,
      uuid_estado: art.uuid_estado,
      estado_color: art.estado_color,
      estado_texto_color: art.estado_texto_color,
    });
  }

  badgeInicial(art: Articulo): BadgeEstadoView | null {
    return this.estadoCatalogo.badgeInicial({
      estado_inicial_nombre: art.estado_inicial_nombre,
      uuid_estado_inicial_articulo: art.uuid_estado_inicial_articulo,
      estado_inicial_color: art.estado_inicial_color,
      estado_inicial_texto_color: art.estado_inicial_texto_color,
    });
  }

  incluidosEntries(art: Articulo): { key: string; label: string; value: string }[] {
    const raw = art.incluidos ?? {};
    const nombres = this.nombresIncluidos();
    return Object.entries(raw)
      .map(([key, value]) => {
        const text = String(value ?? '').trim().toLowerCase();
        if (!text || text === NO_APLICA) return null;
        const label = INCLUIDO_LABELS[key] ?? key.replace(/_/g, ' ');
        if (UUID_RE.test(text)) {
          return {
            key,
            label,
            value: nombres[text] || 'Equipo vinculado',
          };
        }
        return { key, label, value: this.textoFicha(text) };
      })
      .filter((x): x is { key: string; label: string; value: string } => x !== null);
  }

  private cargarDetalle(base: Articulo): void {
    const seq = ++this.loadSeq;
    this.cargando.set(true);
    this.fichaLista.set(false);

    this.articuloApi
      .obtener(base.uuid)
      .pipe(
        switchMap((full) => {
          const merged: Articulo = {
            ...full,
            asignado_a: full.asignado_a ?? base.asignado_a ?? null,
            lider_nombre: full.lider_nombre ?? base.lider_nombre ?? null,
            tipo_asignacion: full.tipo_asignacion ?? base.tipo_asignacion ?? null,
            aprobado_por: full.aprobado_por ?? base.aprobado_por ?? null,
            fecha_devolucion_prevista:
              full.fecha_devolucion_prevista ??
              base.fecha_devolucion_prevista ??
              null,
            imagen_url: full.imagen_url ?? base.imagen_url ?? null,
          };
          return this.cargarNombresIncluidos$(merged).pipe(
            map((nombres) => ({ merged, nombres, ok: true as const })),
          );
        }),
        catchError(() =>
          of({
            merged: base,
            nombres: {} as Record<string, string>,
            ok: false as const,
          }),
        ),
        finalize(() => {
          if (seq === this.loadSeq) this.cargando.set(false);
        }),
      )
      .subscribe({
        next: ({ merged, nombres, ok }) => {
          if (seq !== this.loadSeq) return;
          this.detalle.set(merged);
          this.nombresIncluidos.set(nombres);
          this.fichaLista.set(true);
          this.error.set(
            ok ? null : 'No se pudo cargar el detalle completo del equipo.',
          );
        },
      });
  }

  private cargarNombresIncluidos$(
    art: Articulo,
  ): Observable<Record<string, string>> {
    const ids = Object.values(art.incluidos ?? {})
      .map((v) => String(v ?? '').trim().toLowerCase())
      .filter((v) => UUID_RE.test(v));
    const unique = [...new Set(ids)];
    if (!unique.length) return of({});

    return forkJoin(
      unique.map((id) =>
        this.articuloApi.obtener(id).pipe(
          map((a) => ({
            id,
            label: `${a.numero_serie || a.codigo} — ${a.nombre}`,
          })),
          catchError(() => of({ id, label: 'Equipo vinculado' })),
        ),
      ),
    ).pipe(
      map((rows) => {
        const mapNames: Record<string, string> = {};
        for (const row of rows) mapNames[row.id] = row.label;
        return mapNames;
      }),
    );
  }

  private iniciarCierre(emitClosed: boolean): void {
    if (this.closing && !emitClosed) return;
    this.closing = true;
    this.loadSeq += 1;
    this.drawerOpen = false;
    this.imagenAmpliada.set(false);
    this.restaurarBodyScroll();
    if (this.closeTimer) clearTimeout(this.closeTimer);
    this.closeTimer = setTimeout(() => {
      this.drawerVisible = false;
      this.closing = false;
      this.closeTimer = null;
      this.detalle.set(null);
      this.error.set(null);
      this.nombresIncluidos.set({});
      this.fichaLista.set(false);
      this.cargando.set(false);
      if (emitClosed) this.closed.emit();
    }, DRAWER_MS);
  }
}
