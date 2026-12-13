import { HttpErrorResponse } from '@angular/common/http';
import {
  booleanAttribute,
  Component,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
} from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { FormsModule } from '@angular/forms';
import { Subject, debounceTime, distinctUntilChanged, finalize, of, switchMap, takeUntil } from 'rxjs';
import { Bodega } from '../../../core/models/bodega.model';
import {
  SugerenciaDireccion,
  Ubicacion,
  UBICACION_MAPA_DEFAULT,
  textoDesdeUbicacion,
  ubicacionDesdeSugerencia,
  urlMapaEmbebido,
} from '../../../core/models/ubicacion.model';
import { AgenciaApi } from '../../../core/models/usuario-admin.model';
import { AgenciaApiService } from '../../../core/services/agencia-api.service';
import { BodegaApiService } from '../../../core/services/bodega-api.service';
import { DireccionAutocompleteService } from '../../../core/services/direccion-autocomplete.service';
import { UiSelectComponent } from '../ui-select/ui-select.component';
import { UiSelectOption } from '../ui-select/ui-select.model';

export type CatalogoDrawerTipo = 'agencia' | 'bodega';

const DRAWER_MS = 380;

@Component({
  selector: 'app-catalogo-bodega-drawer',
  standalone: true,
  imports: [FormsModule, UiSelectComponent],
  templateUrl: './catalogo-bodega-drawer.component.html',
  styleUrl: './catalogo-bodega-drawer.component.scss',
})
export class CatalogoBodegaDrawerComponent implements OnChanges, OnDestroy {
  private readonly bodegaApi = inject(BodegaApiService);
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly direccionApi = inject(DireccionAutocompleteService);
  private readonly sanitizer = inject(DomSanitizer);

  @Input({ transform: booleanAttribute }) open = false;
  @Input() bodega: Bodega | null = null;
  @Input() agencia: AgenciaApi | null = null;
  @Input() tipoCreacion: CatalogoDrawerTipo = 'bodega';
  @Input() agencias: AgenciaApi[] = [];
  @Output() closed = new EventEmitter<void>();
  @Output() bodegaCreada = new EventEmitter<Bodega>();
  @Output() bodegaActualizada = new EventEmitter<Bodega>();
  @Output() agenciaCreada = new EventEmitter<AgenciaApi>();
  @Output() agenciaActualizada = new EventEmitter<AgenciaApi>();

  drawerVisible = false;
  drawerOpen = false;
  private closing = false;
  private closeTimer: ReturnType<typeof setTimeout> | null = null;

  guardando = false;
  error: string | null = null;

  tipo: CatalogoDrawerTipo = 'bodega';

  readonly tipoOptions: UiSelectOption[] = [
    { value: 'agencia', label: 'Agencia' },
    { value: 'bodega', label: 'Bodega' },
  ];

  formAgencia = { nombre: '', codigo: '' };
  formBodega = { nombre: '', agencia_uuid: '', direccion: '' };
  sugerenciasDireccion: SugerenciaDireccion[] = [];
  mostrarSugerencias = false;
  ubicacionPreview: Ubicacion | null = null;
  resolviendoUbicacion = false;
  mapaEmbebidoUrl: SafeResourceUrl | null = null;
  private readonly busquedaDireccion$ = new Subject<string>();
  private readonly resolverDireccion$ = new Subject<string>();
  private readonly destroy$ = new Subject<void>();

  get esEdicion(): boolean {
    return !!this.bodega || !!this.agencia;
  }

  get mapaTienePin(): boolean {
    return (
      !!this.ubicacionPreview &&
      (this.ubicacionPreview.latitud !== UBICACION_MAPA_DEFAULT.latitud ||
        this.ubicacionPreview.longitud !== UBICACION_MAPA_DEFAULT.longitud)
    );
  }

  get agenciaOptions(): UiSelectOption[] {
    return [
      { value: '', label: 'Seleccionar…' },
      ...this.agencias.map((a) => ({
        value: a.uuid,
        label: a.codigo?.trim() ? `${a.codigo} — ${a.nombre}` : a.nombre,
      })),
    ];
  }

  constructor() {
    this.busquedaDireccion$
      .pipe(
        debounceTime(350),
        distinctUntilChanged(),
        switchMap((q) => this.direccionApi.sugerir(q)),
        takeUntil(this.destroy$),
      )
      .subscribe((items) => {
        this.sugerenciasDireccion = items;
        this.mostrarSugerencias = items.length > 0;
      });

    this.resolverDireccion$
      .pipe(
        debounceTime(500),
        distinctUntilChanged(),
        switchMap((q) => {
          const texto = q.trim();
          if (texto.length < 3) {
            this.resolviendoUbicacion = false;
            return of(null);
          }
          this.resolviendoUbicacion = true;
          return this.direccionApi.resolver(texto).pipe(
            finalize(() => {
              this.resolviendoUbicacion = false;
            }),
          );
        }),
        takeUntil(this.destroy$),
      )
      .subscribe((ubicacion) => {
        this.actualizarVistaMapa(ubicacion);
      });
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (!changes['open']) return;

    if (this.open) {
      this.closing = false;
      if (this.closeTimer) {
        clearTimeout(this.closeTimer);
        this.closeTimer = null;
      }
      this.error = null;
      this.sugerenciasDireccion = [];
      this.mostrarSugerencias = false;
      if (this.bodega) {
        this.tipo = 'bodega';
        this.formBodega = {
          nombre: this.bodega.nombre,
          agencia_uuid: this.bodega.agencia_uuid,
          direccion: this.bodega.direccion ?? '',
        };
        this.mostrarMapaPorDefecto();
        this.resolverDireccionDesdeTexto(this.formBodega.direccion);
      } else if (this.agencia) {
        this.tipo = 'agencia';
        this.formAgencia = {
          nombre: this.agencia.nombre,
          codigo: this.agencia.codigo,
        };
        this.ubicacionPreview = null;
        this.mapaEmbebidoUrl = null;
      } else {
        this.tipo = this.tipoCreacion;
        this.resetForms();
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
    this.destroy$.next();
    this.destroy$.complete();
    if (this.closeTimer) clearTimeout(this.closeTimer);
  }

  onDireccionInput(valor: string): void {
    this.formBodega.direccion = valor;
    this.busquedaDireccion$.next(valor);
    this.resolverDireccion$.next(valor);
  }

  elegirDireccion(sugerencia: SugerenciaDireccion): void {
    this.formBodega.direccion = textoDesdeUbicacion(sugerencia);
    this.sugerenciasDireccion = [];
    this.mostrarSugerencias = false;

    const desdeSugerencia = ubicacionDesdeSugerencia(sugerencia);
    if (desdeSugerencia) {
      this.actualizarVistaMapa(desdeSugerencia);
      return;
    }
    this.resolverDireccionDesdeTexto(this.formBodega.direccion);
  }

  cerrarSugerencias(): void {
    setTimeout(() => {
      this.mostrarSugerencias = false;
    }, 180);
  }

  onTipoChange(value: string): void {
    if (this.esEdicion) return;
    this.tipo = value === 'agencia' ? 'agencia' : 'bodega';
    this.error = null;
    if (this.tipo !== 'bodega') {
      this.ubicacionPreview = null;
      this.mapaEmbebidoUrl = null;
      return;
    }
    this.mostrarMapaPorDefecto();
    if (this.formBodega.direccion.trim().length >= 3) {
      this.resolverDireccionDesdeTexto(this.formBodega.direccion);
    }
  }

  cerrar(): void {
    if (this.guardando) return;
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

  enviar(): void {
    if (this.guardando) return;
    this.error = null;

    if (this.esEdicion && this.bodega) {
      this.guardarBodegaEdicion();
      return;
    }
    if (this.esEdicion && this.agencia) {
      this.guardarAgenciaEdicion();
      return;
    }

    if (this.tipo === 'agencia') {
      this.crearAgencia();
      return;
    }

    this.crearBodega();
  }

  private guardarBodegaEdicion(): void {
    if (!this.bodega) return;
    const nombre = this.formBodega.nombre.trim();
    const agenciaUuid = this.formBodega.agencia_uuid;
    if (!nombre || !agenciaUuid) {
      this.error = 'Nombre y agencia son obligatorios.';
      return;
    }

    this.guardando = true;
    this.bodegaApi
      .actualizar(this.bodega.uuid, {
        nombre,
        agencia_uuid: agenciaUuid,
        activa: this.bodega.activa,
        direccion: this.formBodega.direccion.trim() || null,
      })
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (actualizada) => {
          this.bodegaActualizada.emit(actualizada);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private crearBodega(): void {
    const nombre = this.formBodega.nombre.trim();
    const agenciaUuid = this.formBodega.agencia_uuid;
    if (!nombre || !agenciaUuid) {
      this.error = 'Nombre y agencia son obligatorios.';
      return;
    }

    this.guardando = true;
    this.bodegaApi
      .crear({
        nombre,
        agencia_uuid: agenciaUuid,
        activa: true,
        direccion: this.formBodega.direccion.trim() || null,
      })
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (creada) => {
          this.bodegaCreada.emit(creada);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private crearAgencia(): void {
    const nombre = this.formAgencia.nombre.trim();
    const codigo = this.formAgencia.codigo.trim().toUpperCase();
    if (!nombre || !codigo) {
      this.error = 'Nombre y código de agencia son obligatorios.';
      return;
    }

    this.guardando = true;
    this.agenciaApi
      .crear({ nombre, codigo, activa: true })
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (creada) => {
          this.agenciaCreada.emit(creada);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private guardarAgenciaEdicion(): void {
    if (!this.agencia) return;
    const nombre = this.formAgencia.nombre.trim();
    const codigo = this.formAgencia.codigo.trim().toUpperCase();
    if (!nombre || !codigo) {
      this.error = 'Nombre y código de agencia son obligatorios.';
      return;
    }

    this.guardando = true;
    this.agenciaApi
      .actualizar(this.agencia.uuid, {
        nombre,
        codigo,
        activa: this.agencia.activa,
      })
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (actualizada) => {
          this.agenciaActualizada.emit(actualizada);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private resetForms(): void {
    this.formAgencia = { nombre: '', codigo: '' };
    this.formBodega = { nombre: '', agencia_uuid: '', direccion: '' };
    this.sugerenciasDireccion = [];
    this.mostrarSugerencias = false;
    if (this.tipo === 'bodega') {
      this.mostrarMapaPorDefecto();
      return;
    }
    this.ubicacionPreview = null;
    this.mapaEmbebidoUrl = null;
  }

  private resolverDireccionDesdeTexto(texto: string): void {
    const limpio = texto.trim();
    if (limpio.length < 3) {
      this.mostrarMapaPorDefecto();
      return;
    }
    this.resolverDireccion$.next(limpio);
  }

  private mostrarMapaPorDefecto(): void {
    this.ubicacionPreview = UBICACION_MAPA_DEFAULT;
    this.mapaEmbebidoUrl = this.sanitizer.bypassSecurityTrustResourceUrl(
      urlMapaEmbebido(UBICACION_MAPA_DEFAULT),
    );
  }

  private actualizarVistaMapa(ubicacion: Ubicacion | null): void {
    if (ubicacion) {
      this.ubicacionPreview = ubicacion;
      this.mapaEmbebidoUrl = this.sanitizer.bypassSecurityTrustResourceUrl(
        urlMapaEmbebido(ubicacion),
      );
      return;
    }
    if (this.tipo === 'bodega' && !this.mapaEmbebidoUrl) {
      this.mostrarMapaPorDefecto();
    }
  }

  private parseApiError(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const body = error.error as { detail?: string } | null;
      if (typeof body?.detail === 'string') return body.detail;
      if (error.status === 422) return 'Revisa los datos del formulario.';
      if (error.status === 403) return 'No tienes permiso para realizar esta acción.';
      if (error.status === 404) return 'El registro ya no existe.';
    }
    return 'No fue posible completar la operación.';
  }
}
