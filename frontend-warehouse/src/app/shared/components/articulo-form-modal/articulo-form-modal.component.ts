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
import { FormsModule } from '@angular/forms';
import { forkJoin, of } from 'rxjs';
import { catchError, finalize } from 'rxjs/operators';
import {
  Articulo,
  ArticuloCreatePayload,
  ArticuloJsonMap,
  ArticuloUpdatePayload,
} from '../../../core/models/articulo.model';
import { ArticuloFormContext } from '../../../core/models/articulo-form-context.model';
import { ArbolBodegaOption } from '../../../core/models/categoria-arbol.model';
import { Categoria, Subcategoria } from '../../../core/models/categoria.model';
import { Estado } from '../../../core/models/estado.model';
import { EstadoInicialArticulo, labelEstadoInicial } from '../../../core/models/estado-inicial.model';
import { ArticuloApiService } from '../../../core/services/articulo-api.service';
import { CategoriaApiService } from '../../../core/services/categoria-api.service';
import { EstadoApiService } from '../../../core/services/estado-api.service';
import { EstadoInicialApiService } from '../../../core/services/estado-inicial-api.service';
import { UiSelectComponent } from '../ui-select/ui-select.component';
import { UiSelectOption } from '../ui-select/ui-select.model';

const DRAWER_MS = 380;
const NO_APLICA = 'no aplica';

type FichaPerfil =
  | 'aio'
  | 'pc'
  | 'notebook'
  | 'tablet'
  | 'celular'
  | 'cable'
  | 'cargador'
  | 'teclado'
  | 'mouse'
  | 'bodega'
  | null;

type IncluidoSlot =
  | 'cable_alimentacion'
  | 'teclado'
  | 'mouse'
  | 'monitor'
  | 'cargador_notebook'
  | 'cargador';

interface IncluidoSlotDef {
  key: IncluidoSlot;
  label: string;
  /** Patrones normalizados para encontrar la subcategoría en el catálogo. */
  subcategoriaMatch: (nombreNorm: string) => boolean;
}

const INCLUIDOS_POR_PERFIL: Record<Exclude<FichaPerfil, null>, IncluidoSlotDef[]> = {
  aio: [
    {
      key: 'cable_alimentacion',
      label: 'Incluye cable de alimentación',
      subcategoriaMatch: (n) => n.includes('cable') && n.includes('aliment'),
    },
    {
      key: 'teclado',
      label: 'Incluye teclado',
      subcategoriaMatch: (n) => n.startsWith('teclado'),
    },
    {
      key: 'mouse',
      label: 'Incluye mouse',
      subcategoriaMatch: (n) => n === 'mouse' || n.startsWith('mouse'),
    },
  ],
  pc: [
    {
      key: 'teclado',
      label: 'Incluye teclado',
      subcategoriaMatch: (n) => n.startsWith('teclado'),
    },
    {
      key: 'mouse',
      label: 'Incluye mouse',
      subcategoriaMatch: (n) => n === 'mouse' || n.startsWith('mouse'),
    },
    {
      key: 'monitor',
      label: 'Incluye monitor',
      subcategoriaMatch: (n) => n.startsWith('monitor'),
    },
  ],
  notebook: [
    {
      key: 'cargador_notebook',
      label: 'Incluye cargador de notebook',
      subcategoriaMatch: (n) => n.includes('cargador') && n.includes('notebook'),
    },
  ],
  tablet: [
    {
      key: 'cargador',
      label: 'Incluye cargador',
      subcategoriaMatch: (n) =>
        (n === 'cargadores' || n === 'cargador' || n.startsWith('cargador')) &&
        !n.includes('notebook'),
    },
  ],
  celular: [
    {
      key: 'cargador',
      label: 'Incluye cargador',
      subcategoriaMatch: (n) =>
        (n === 'cargadores' || n === 'cargador' || n.startsWith('cargador')) &&
        !n.includes('notebook'),
    },
  ],
  cable: [],
  cargador: [],
  teclado: [],
  mouse: [],
  bodega: [],
};

const CONDICION_CAMPOS: { key: string; label: string; hint: string; placeholder: string }[] = [
  {
    key: 'condiciones_fisicas',
    label: 'Condiciones físicas',
    hint: 'Anota golpes, roturas o piezas sueltas que se vean a simple vista. Si no hay daños, déjalo vacío: se guarda como «No aplica».',
    placeholder: 'Ej. golpe en esquina, pantalla rota…',
  },
  {
    key: 'condiciones_esteticas',
    label: 'Condiciones estéticas',
    hint: 'Describe rayones, decoloración o desgaste visual. No uses este campo para fallas de uso. Vacío = «No aplica».',
    placeholder: 'Ej. rayado en tapa, desgaste en borde…',
  },
  {
    key: 'condiciones_funcionales',
    label: 'Condiciones funcionales',
    hint: 'Indica qué falla en el uso diario (teclas, sistema, puertos, trackpad). Sé concreto: qué pasa y en qué parte. Vacío = «No aplica».',
    placeholder: 'Ej. trackpad falla, tecla no responde…',
  },
  {
    key: 'fallas_internas',
    label: 'Fallas internas',
    hint: 'Úsalo si un componente interno no funciona o el artículo no lo tiene (Wi‑Fi, cámara, altavoz). Vacío = «No aplica».',
    placeholder: 'Ej. Wi‑Fi interno no funciona…',
  },
];

function normTxt(value: string): string {
  return value
    .trim()
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase();
}

/** Guarda siempre en minúsculas; vacío → no aplica. */
function toStorageText(value: string): string {
  const t = value.trim().toLowerCase();
  return t || NO_APLICA;
}

/** Muestra capitalizado a partir del valor en BD. */
function toDisplayText(value: string | null | undefined): string {
  if (!value || value.trim().toLowerCase() === NO_APLICA) return '';
  const t = value.trim();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

@Component({
  selector: 'app-articulo-form-modal',
  standalone: true,
  imports: [FormsModule, UiSelectComponent],
  templateUrl: './articulo-form-modal.component.html',
  styleUrl: './articulo-form-modal.component.scss',
})
export class ArticuloFormModalComponent implements OnChanges, OnDestroy {
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly categoriaApi = inject(CategoriaApiService);
  private readonly estadoApi = inject(EstadoApiService);
  private readonly estadoInicialApi = inject(EstadoInicialApiService);

  @Input({ transform: booleanAttribute }) open = false;
  @Input() contexto: ArticuloFormContext | null = null;
  @Input() articulo: Articulo | null = null;
  @Output() closed = new EventEmitter<void>();
  @Output() articuloCreado = new EventEmitter<Articulo>();
  @Output() articuloActualizado = new EventEmitter<Articulo>();

  drawerVisible = false;
  drawerOpen = false;
  private closing = false;
  private closeTimer: ReturnType<typeof setTimeout> | null = null;

  guardando = false;
  cargandoCatalogos = false;
  cargandoIncluidos = false;
  error: string | null = null;

  /** Vista previa (URL existente o data URL nueva). */
  imagenPreview: string | null = null;
  /** Usuario cambió la foto (nueva o quitó). */
  imagenDirty = false;
  /** Data URL nueva; null si se quitó o no hay. */
  imagenNueva: string | null = null;
  readonly maxBytesImagen = 2.5 * 1024 * 1024;

  modoCategoriaFija = false;
  agenciaNombre = '';
  categoriaNombreFija = '';
  categorias: Categoria[] = [];
  subcategorias: Subcategoria[] = [];
  bodegasArbol: ArbolBodegaOption[] = [];
  estados: Estado[] = [];
  estadosIniciales: EstadoInicialArticulo[] = [];

  private agenciaUuid = '';
  private subcategoriasAgencia: Subcategoria[] = [];
  /** Detalle completo en edición (ficha JSON + nombres). */
  private articuloDetalle: Articulo | null = null;

  readonly condicionCampos = CONDICION_CAMPOS;
  readonly hintSeccionFicha =
    'Los textos se guardan en minúsculas. Si dejas un campo vacío, se registra como «No aplica».';
  readonly hintSeccionCondiciones =
    'Estas condiciones aplican a cualquier artículo. Si dejas un campo vacío, se registra como «No aplica».';
  readonly hintSeccionCondicionesBodega =
    'En Bodega solo se registran condiciones físicas y estéticas. Vacío = «No aplica».';
  hintAbierta: string | null = null;

  /** Opciones de select por slot de incluido (artículos del tenant). */
  incluidoOptionsBySlot: Partial<Record<IncluidoSlot, UiSelectOption[]>> = {};

  form = this.formVacio();

  get modoEdicion(): boolean {
    return this.articulo !== null;
  }

  get tituloModal(): string {
    return this.modoEdicion ? 'Editar artículo' : 'Nuevo artículo';
  }

  get puedeElegirCategoria(): boolean {
    return !this.modoCategoriaFija && !this.cargandoCatalogos && this.categorias.length > 0;
  }

  get puedeElegirSubcategoria(): boolean {
    return (
      !this.cargandoCatalogos &&
      !!this.categoriaUuidActiva() &&
      this.subcategorias.length > 0
    );
  }

  get puedeElegirBodega(): boolean {
    return !this.cargandoCatalogos && this.bodegasArbol.length > 0;
  }

  get puedeElegirEstado(): boolean {
    return !this.cargandoCatalogos && this.estados.length > 0;
  }

  get puedeElegirEstadoInicial(): boolean {
    return !this.cargandoCatalogos && this.estadosIniciales.length > 0;
  }

  get fichaPerfil(): FichaPerfil {
    return this.resolverPerfil(
      this.nombreCategoriaActiva(),
      this.nombreSubcategoriaActiva(),
    );
  }

  get mostrarFicha(): boolean {
    return this.fichaPerfil !== null;
  }

  get esPerfilBodega(): boolean {
    return this.fichaPerfil === 'bodega';
  }

  get esPerfilCable(): boolean {
    return this.fichaPerfil === 'cable';
  }

  get esFichaAccesorio(): boolean {
    const p = this.fichaPerfil;
    return p === 'cable' || p === 'cargador' || p === 'teclado' || p === 'mouse';
  }

  get esEntradaAlimentacion(): boolean {
    const sub = normTxt(this.nombreSubcategoriaActiva());
    return (
      (sub.includes('cable') && sub.includes('aliment')) ||
      (sub.includes('cargador') && sub.includes('notebook'))
    );
  }

  get mostrarAnio(): boolean {
    return this.mostrarFicha && !this.esFichaAccesorio && !this.esPerfilBodega;
  }

  get mostrarModelo(): boolean {
    return this.mostrarFicha && !this.esPerfilBodega;
  }

  get condicionCamposVisibles(): typeof CONDICION_CAMPOS {
    if (this.esPerfilBodega) {
      return CONDICION_CAMPOS.filter(
        (c) =>
          c.key === 'condiciones_fisicas' || c.key === 'condiciones_esteticas',
      );
    }
    return CONDICION_CAMPOS;
  }

  get hintCondicionesActiva(): string {
    return this.esPerfilBodega
      ? this.hintSeccionCondicionesBodega
      : this.hintSeccionCondiciones;
  }

  get tituloFicha(): string {
    if (this.esPerfilBodega) return 'Datos del artículo';
    if (this.fichaPerfil === 'cargador') return 'Información del cargador';
    if (this.fichaPerfil === 'teclado') return 'Información del teclado';
    if (this.fichaPerfil === 'mouse') return 'Información del mouse';
    if (this.esPerfilCable) return 'Información del cable';
    return 'Ficha del equipo';
  }

  get labelModelo(): string {
    return this.esPerfilCable || this.fichaPerfil === 'cargador' ? 'Entrada' : 'Modelo';
  }

  get placeholderModelo(): string {
    if (this.esEntradaAlimentacion) return 'USB-C, Lightning, DC…';
    if (this.esPerfilCable) return 'HDMI, USB-C, DisplayPort…';
    if (this.fichaPerfil === 'teclado') return 'MX Keys…';
    if (this.fichaPerfil === 'mouse') return 'M185…';
    return '';
  }

  get placeholderMarca(): string {
    if (this.esPerfilBodega) return 'Genérico, marca propia…';
    if (this.fichaPerfil === 'cargador') return 'Apple, Anker…';
    if (this.esPerfilCable) return 'Belkin, genérico…';
    if (this.fichaPerfil === 'teclado' || this.fichaPerfil === 'mouse') {
      return 'Logitech, genérico…';
    }
    return 'Dell, HP…';
  }

  get mostrarComponentes(): boolean {
    const p = this.fichaPerfil;
    return p === 'aio' || p === 'pc' || p === 'notebook';
  }

  get incluidoSlots(): IncluidoSlotDef[] {
    const p = this.fichaPerfil;
    return p ? INCLUIDOS_POR_PERFIL[p] : [];
  }

  get categoriaOptions(): UiSelectOption[] {
    return [
      { value: '', label: 'Seleccionar…' },
      ...this.categorias.map((c) => ({ value: c.uuid, label: c.nombre })),
    ];
  }

  get subcategoriaOptions(): UiSelectOption[] {
    return [
      { value: '', label: 'Seleccionar…' },
      ...this.subcategorias.map((s) => ({ value: s.uuid, label: s.nombre })),
    ];
  }

  get bodegaOptions(): UiSelectOption[] {
    return [
      { value: '', label: 'Seleccionar…' },
      ...this.bodegasArbol.map((b) => ({ value: b.bodegaUuid, label: b.nombre })),
    ];
  }

  get estadoOptions(): UiSelectOption[] {
    return [
      { value: '', label: 'Seleccionar…' },
      ...this.estados.map((e) => ({ value: e.uuid, label: e.estado })),
    ];
  }

  get estadoInicialOptions(): UiSelectOption[] {
    return [
      { value: '', label: 'Seleccionar…' },
      ...this.estadosIniciales.map((e) => ({
        value: e.uuid,
        label: labelEstadoInicial(e.nombre),
      })),
    ];
  }

  get formularioCompleto(): boolean {
    return (
      !!this.categoriaUuidActiva() &&
      !!this.form.subcategoria_uuid &&
      !!this.form.bodega_uuid &&
      !!this.form.uuid_estado &&
      !!this.form.uuid_estado_inicial_articulo &&
      !!this.form.nombre.trim() &&
      !!this.form.numero_serie.trim()
    );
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
      this.hintAbierta = null;
      this.resetForm();
      this.prepararDesdeContexto();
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

  onCategoriaChange(): void {
    this.form.subcategoria_uuid = '';
    this.subcategorias = [];
    this.resetFichaCampos();
    this.incluidoOptionsBySlot = {};
    const categoriaUuid = this.form.categoria_uuid;
    if (categoriaUuid && this.agenciaUuid) {
      this.cargarSubcategorias(categoriaUuid);
    }
  }

  onSubcategoriaChange(): void {
    this.hintAbierta = null;
    this.resetIncluidosVals();
    this.cargarOpcionesIncluidos();
  }

  toggleHint(key: string, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    this.hintAbierta = this.hintAbierta === key ? null : key;
  }

  cerrarHint(): void {
    this.hintAbierta = null;
  }

  onImagenChange(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      this.error = 'Selecciona un archivo de imagen (jpeg, png, webp o gif).';
      return;
    }
    if (file.size > this.maxBytesImagen) {
      this.error = `La imagen debe pesar menos de ${Math.round(this.maxBytesImagen / 1024 / 1024)} MB.`;
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result ?? '');
      if (!dataUrl) return;
      this.imagenNueva = dataUrl;
      this.imagenPreview = dataUrl;
      this.imagenDirty = true;
      this.error = null;
    };
    reader.readAsDataURL(file);
  }

  quitarImagen(): void {
    this.imagenPreview = null;
    this.imagenNueva = null;
    this.imagenDirty = true;
  }

  opcionesIncluido(slot: IncluidoSlot): UiSelectOption[] {
    return (
      this.incluidoOptionsBySlot[slot] ?? [
        { value: NO_APLICA, label: 'No aplica' },
      ]
    );
  }

  enviar(): void {
    if (this.guardando) return;
    this.error = null;

    const nombre = this.form.nombre.trim();
    const numeroSerie = this.form.numero_serie.trim();

    if (!this.categoriaUuidActiva()) {
      this.error = 'Selecciona una categoría.';
      return;
    }
    if (!this.form.subcategoria_uuid) {
      this.error = 'Selecciona una subcategoría.';
      return;
    }
    if (!this.form.bodega_uuid) {
      this.error = 'Selecciona una bodega.';
      return;
    }
    if (!this.form.uuid_estado) {
      this.error = 'Selecciona un estado de inventario.';
      return;
    }
    if (!this.form.uuid_estado_inicial_articulo) {
      this.error = 'Selecciona el estado inicial del artículo.';
      return;
    }
    if (!nombre) {
      this.error = 'Ingresa el nombre del artículo.';
      return;
    }
    if (!numeroSerie) {
      this.error = 'Ingresa el número de serie físico del artículo.';
      return;
    }

    this.guardando = true;
    const ficha = this.construirFichaPayload();

    if (this.modoEdicion && this.articulo) {
      const payload: ArticuloUpdatePayload = {
        nombre,
        subcategoria_uuid: this.form.subcategoria_uuid,
        bodega_uuid: this.form.bodega_uuid,
        agencia_uuid: this.agenciaUuid,
        uuid_estado: this.form.uuid_estado,
        uuid_estado_inicial_articulo: this.form.uuid_estado_inicial_articulo,
        ...ficha,
      };
      if (this.imagenDirty) {
        payload.imagen = this.imagenNueva ?? '';
      }
      this.articuloApi
        .actualizar(this.articulo.uuid, payload)
        .pipe(finalize(() => (this.guardando = false)))
        .subscribe({
          next: (actualizado) => this.articuloActualizado.emit(actualizado),
          error: (err) => (this.error = this.parseApiError(err)),
        });
      return;
    }

    const payload: ArticuloCreatePayload = {
      nombre,
      numero_serie: numeroSerie,
      subcategoria_uuid: this.form.subcategoria_uuid,
      bodega_uuid: this.form.bodega_uuid,
      agencia_uuid: this.agenciaUuid,
      uuid_estado: this.form.uuid_estado,
      uuid_estado_inicial_articulo: this.form.uuid_estado_inicial_articulo,
      ...ficha,
    };
    if (this.imagenNueva) {
      payload.imagen = this.imagenNueva;
    }

    this.articuloApi
      .crear(payload)
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (creado) => this.articuloCreado.emit(creado),
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private resolverPerfil(categoria: string, subcategoria: string): FichaPerfil {
    const cat = normTxt(categoria);
    const sub = normTxt(subcategoria);
    if (!sub) return null;

    // Categoría Bodega / Stands: ficha corta (marca + color), sin specs/incluidos.
    if (cat.startsWith('bodega') || cat.startsWith('stand')) {
      return 'bodega';
    }

    if (sub.includes('cable')) return 'cable';
    if (sub.includes('cargador') && sub.includes('notebook')) return 'cargador';
    if (sub.startsWith('teclado')) return 'teclado';
    if (sub === 'mouse' || sub.startsWith('mouse')) return 'mouse';
    if (!cat) return null;

    if (cat.startsWith('equipo')) {
      if (sub.includes('all') && sub.includes('one')) return 'aio';
      if (sub.startsWith('pc')) return 'pc';
      if (sub.startsWith('notebook')) return 'notebook';
      if (sub.startsWith('tablet')) return 'tablet';
      return null;
    }

    if (cat.startsWith('film') && sub.startsWith('celular')) {
      return 'celular';
    }

    return null;
  }

  private construirFichaPayload(): Pick<
    ArticuloCreatePayload,
    'marca' | 'modelo' | 'anio' | 'color' | 'especificacion' | 'condiciones' | 'incluidos'
  > {
    const condiciones: ArticuloJsonMap = {};
    for (const c of CONDICION_CAMPOS) {
      condiciones[c.key] = toStorageText(this.form.condiciones[c.key] ?? '');
    }

    if (!this.mostrarFicha) {
      return {
        marca: NO_APLICA,
        modelo: NO_APLICA,
        anio: null,
        color: NO_APLICA,
        especificacion: {
          procesador: NO_APLICA,
          ram: NO_APLICA,
          almacenamiento: NO_APLICA,
          grafica: NO_APLICA,
        },
        condiciones,
        incluidos: {},
      };
    }

    if (this.esPerfilBodega) {
      return {
        marca: toStorageText(this.form.marca),
        modelo: NO_APLICA,
        anio: null,
        color: toStorageText(this.form.color),
        especificacion: {
          procesador: NO_APLICA,
          ram: NO_APLICA,
          almacenamiento: NO_APLICA,
          grafica: NO_APLICA,
        },
        condiciones: {
          condiciones_fisicas: toStorageText(
            this.form.condiciones['condiciones_fisicas'] ?? '',
          ),
          condiciones_esteticas: toStorageText(
            this.form.condiciones['condiciones_esteticas'] ?? '',
          ),
          condiciones_funcionales: NO_APLICA,
          fallas_internas: NO_APLICA,
        },
        incluidos: {},
      };
    }

    const especificacion: ArticuloJsonMap = this.mostrarComponentes
      ? {
          procesador: toStorageText(this.form.procesador),
          ram: toStorageText(this.form.ram),
          almacenamiento: toStorageText(this.form.almacenamiento),
          grafica: toStorageText(this.form.grafica),
        }
      : {
          procesador: NO_APLICA,
          ram: NO_APLICA,
          almacenamiento: NO_APLICA,
          grafica: NO_APLICA,
        };

    const incluidos: ArticuloJsonMap = {};
    for (const slot of this.incluidoSlots) {
      const raw = (this.form.incluidos[slot.key] ?? '').trim().toLowerCase();
      incluidos[slot.key] = raw || NO_APLICA;
    }

    return {
      marca: toStorageText(this.form.marca),
      modelo: toStorageText(this.form.modelo),
      anio: this.esFichaAccesorio ? null : this.anioAFecha(this.form.anio),
      color: toStorageText(this.form.color),
      especificacion,
      condiciones,
      incluidos,
    };
  }

  private anioAFecha(raw: string | number | null | undefined): string | null {
    const year = String(raw ?? '').trim();
    if (!year) return null;
    const n = Number(year);
    if (!Number.isInteger(n) || n < 1990 || n > 2100) return null;
    return `${n}-01-01`;
  }

  private prepararDesdeContexto(): void {
    if (!this.contexto) {
      this.error = 'No hay contexto de agencia para el artículo.';
      return;
    }

    this.agenciaUuid = this.contexto.agenciaUuid;
    this.agenciaNombre = this.contexto.agenciaNombre;

    if (this.modoEdicion) {
      this.modoCategoriaFija = false;
      this.categoriaNombreFija = '';
      this.categorias = this.contexto.categoriasDisponibles ?? [];
    } else if (this.contexto.categoriaUuid) {
      this.modoCategoriaFija = true;
      this.categoriaNombreFija = this.contexto.categoriaNombre ?? '';
      this.form.categoria_uuid = this.contexto.categoriaUuid;
      this.categorias = [];
    } else {
      this.modoCategoriaFija = false;
      this.categoriaNombreFija = '';
      this.categorias = this.contexto.categoriasDisponibles ?? [];
    }

    this.cargandoCatalogos = true;
    forkJoin({
      arbol: this.categoriaApi.obtenerArbol(this.agenciaUuid),
      estados: this.estadoApi.listar(),
      estadosIniciales: this.estadoInicialApi.listar(),
      subcategorias: this.categoriaApi.listarSubcategorias({
        agenciaUuid: this.agenciaUuid,
      }),
      categorias: this.categoriaApi.listarCategorias({
        agenciaUuid: this.agenciaUuid,
      }),
    }).subscribe({
      next: ({ arbol, estados, estadosIniciales, subcategorias, categorias }) => {
        this.estados = estados;
        this.estadosIniciales = estadosIniciales;
        this.subcategoriasAgencia = subcategorias;
        this.bodegasArbol = (arbol.bodegas ?? []).map((b) => ({
          nombre: b.bodegas,
          bodegaUuid: b.bodega_uuid,
        }));
        if (categorias.length) {
          this.categorias = categorias;
        } else if (!this.modoCategoriaFija) {
          this.categorias = this.contexto?.categoriasDisponibles ?? [];
        }

        if (this.modoEdicion && this.articulo) {
          this.cargarDetalleParaEdicion(this.articulo.uuid);
          return;
        }

        if (this.modoCategoriaFija && this.contexto?.categoriaUuid) {
          this.categoriaApi
            .listarSubcategorias({
              categoriaUuid: this.contexto.categoriaUuid,
              agenciaUuid: this.agenciaUuid,
            })
            .pipe(finalize(() => (this.cargandoCatalogos = false)))
            .subscribe({
              next: (items) => {
                this.subcategorias = items;
                this.cargarOpcionesIncluidos();
              },
              error: (err) => (this.error = this.parseApiError(err)),
            });
        } else {
          this.cargandoCatalogos = false;
        }
      },
      error: (err) => {
        this.cargandoCatalogos = false;
        this.error = this.parseApiError(err);
      },
    });
  }

  private cargarDetalleParaEdicion(articuloUuid: string): void {
    this.articuloApi
      .obtener(articuloUuid)
      .pipe(
        catchError(() => of(this.articulo)),
        finalize(() => {
          this.cargandoCatalogos = false;
        }),
      )
      .subscribe({
        next: (full) => {
          const detalle = full ?? this.articulo;
          if (!detalle) return;
          this.articuloDetalle = detalle;
          this.aplicarArticuloEnFormulario(detalle);
          this.cargarOpcionesIncluidos();
        },
      });
  }

  private aplicarArticuloEnFormulario(articulo: Articulo): void {
    const sub = this.subcategoriasAgencia.find((s) => s.uuid === articulo.subcategoria_uuid);
    const categoriaUuid =
      sub?.categoria_uuid ||
      this.categorias.find((c) => c.nombre === articulo.categoria_nombre)?.uuid ||
      '';

    const especificacion = this.asJsonMap(articulo.especificacion);
    const condiciones = this.asJsonMap(articulo.condiciones);
    const incluidosRaw = this.asJsonMap(articulo.incluidos);

    this.form.codigo = articulo.codigo;
    this.form.nombre = articulo.nombre;
    this.form.numero_serie = articulo.numero_serie ?? '';
    this.form.bodega_uuid = articulo.bodega_uuid;
    this.form.uuid_estado = articulo.uuid_estado;
    this.form.uuid_estado_inicial_articulo = articulo.uuid_estado_inicial_articulo ?? '';
    this.form.categoria_uuid = categoriaUuid;
    this.form.subcategoria_uuid = articulo.subcategoria_uuid;
    this.form.marca = toDisplayText(articulo.marca);
    this.form.modelo = toDisplayText(articulo.modelo);
    this.form.anio = this.anioDesdeFecha(articulo.anio);
    this.form.color = toDisplayText(articulo.color);
    this.form.procesador = toDisplayText(this.jsonTexto(especificacion, 'procesador'));
    this.form.ram = toDisplayText(this.jsonTexto(especificacion, 'ram'));
    this.form.almacenamiento = toDisplayText(
      this.jsonTexto(especificacion, 'almacenamiento'),
    );
    this.form.grafica = toDisplayText(
      this.jsonTexto(especificacion, 'grafica') ||
        this.jsonTexto(especificacion, 'tarjeta_video'),
    );

    for (const c of CONDICION_CAMPOS) {
      const raw = this.jsonTexto(condiciones, c.key);
      // En edición mostramos «No aplica» explícito para que se vea lo guardado.
      this.form.condiciones[c.key] =
        !raw || raw.toLowerCase() === NO_APLICA
          ? 'No aplica'
          : toDisplayText(raw);
    }

    this.form.incluidos = {};
    for (const [k, v] of Object.entries(incluidosRaw)) {
      const key = k.trim().toLowerCase().replace(/ /g, '_');
      this.form.incluidos[key] =
        !v || String(v).trim().toLowerCase() === NO_APLICA
          ? NO_APLICA
          : String(v).trim().toLowerCase();
    }
    for (const slot of this.incluidoSlots) {
      if (!this.form.incluidos[slot.key]) {
        this.form.incluidos[slot.key] = NO_APLICA;
      }
    }

    if (categoriaUuid) {
      this.subcategorias = this.subcategoriasAgencia.filter(
        (s) => s.categoria_uuid === categoriaUuid,
      );
    } else if (articulo.subcategoria_uuid) {
      const actual = this.subcategoriasAgencia.find(
        (s) => s.uuid === articulo.subcategoria_uuid,
      );
      this.subcategorias = actual ? [actual] : [];
    }

    const imagenUrl = articulo.imagen_url?.trim() || null;
    if (!imagenUrl) {
      this.imagenPreview = null;
    } else if (imagenUrl.startsWith('data:') || imagenUrl.includes('?')) {
      this.imagenPreview = imagenUrl;
    } else {
      // Evita caché de 404 si la foto se subió con ng serve ya levantado.
      this.imagenPreview = `${imagenUrl}?t=${Date.now()}`;
    }
    this.imagenNueva = null;
    this.imagenDirty = false;
  }

  /** Acepta dict o JSON string (asyncpg / proxies a veces entregan texto). */
  private asJsonMap(value: unknown): ArticuloJsonMap {
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      return value as ArticuloJsonMap;
    }
    if (typeof value === 'string' && value.trim()) {
      try {
        const parsed = JSON.parse(value) as unknown;
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
          return parsed as ArticuloJsonMap;
        }
      } catch {
        return {};
      }
    }
    return {};
  }

  private anioDesdeFecha(value: string | null | undefined): string {
    if (!value) return '';
    const match = /^(\d{4})/.exec(value);
    return match?.[1] ?? '';
  }

  private jsonTexto(map: ArticuloJsonMap | undefined, key: string): string {
    const raw = map?.[key];
    if (raw == null) return '';
    return String(raw).trim();
  }

  private cargarSubcategorias(categoriaUuid: string): void {
    this.categoriaApi
      .listarSubcategorias({
        categoriaUuid,
        agenciaUuid: this.agenciaUuid,
      })
      .subscribe({
        next: (items) => (this.subcategorias = items),
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private cargarOpcionesIncluidos(): void {
    const slots = this.incluidoSlots;
    this.incluidoOptionsBySlot = {};
    if (!slots.length || !this.agenciaUuid) {
      this.cargandoIncluidos = false;
      return;
    }

    this.cargandoIncluidos = true;
    let pending = slots.length;
    for (const slot of slots) {
      const sub = this.subcategoriasAgencia.find((s) =>
        slot.subcategoriaMatch(normTxt(s.nombre)),
      );
      const base: UiSelectOption[] = [{ value: NO_APLICA, label: 'No aplica' }];
      if (!sub) {
        this.incluidoOptionsBySlot[slot.key] = base;
        if (!this.form.incluidos[slot.key]) {
          this.form.incluidos[slot.key] = NO_APLICA;
        }
        pending -= 1;
        if (pending <= 0) this.cargandoIncluidos = false;
        continue;
      }
      this.articuloApi
        .listar({ agenciaUuid: this.agenciaUuid, subcategoriaUuid: sub.uuid })
        .pipe(
          catchError(() => of([] as Articulo[])),
          finalize(() => {
            pending -= 1;
            if (pending <= 0) this.cargandoIncluidos = false;
          }),
        )
        .subscribe({
          next: (arts) => {
            const exclude = this.articuloDetalle?.uuid ?? this.articulo?.uuid;
            const current = (this.form.incluidos[slot.key] ?? '').trim().toLowerCase();
            const opts: UiSelectOption[] = [
              ...base,
              ...arts
                .filter((a) => a.uuid !== exclude)
                .map((a) => ({
                  value: a.uuid.toLowerCase(),
                  label: `${a.numero_serie || a.codigo} — ${a.nombre}`,
                })),
            ];
            // Si el valor guardado no vino en el listado, conservarlo visible.
            if (
              current &&
              current !== NO_APLICA &&
              !opts.some((o) => o.value === current)
            ) {
              opts.push({
                value: current,
                label: `Incluido actual (${current.slice(0, 8)}…)`,
              });
            }
            this.incluidoOptionsBySlot = {
              ...this.incluidoOptionsBySlot,
              [slot.key]: opts,
            };
            // Forzar refresh del CVA aunque el UUID no cambie.
            const keep = current || NO_APLICA;
            this.form.incluidos[slot.key] = '';
            queueMicrotask(() => {
              this.form.incluidos[slot.key] = keep;
            });
          },
        });
    }
  }

  private categoriaUuidActiva(): string {
    if (this.modoCategoriaFija) {
      return this.contexto?.categoriaUuid ?? '';
    }
    return this.form.categoria_uuid;
  }

  private nombreCategoriaActiva(): string {
    if (this.modoCategoriaFija) {
      return this.categoriaNombreFija || this.contexto?.categoriaNombre || '';
    }
    const uuid = this.form.categoria_uuid;
    if (uuid) {
      const fromList = this.categorias.find((c) => c.uuid === uuid)?.nombre;
      if (fromList) return fromList;
    }
    return (
      this.articuloDetalle?.categoria_nombre ||
      this.articulo?.categoria_nombre ||
      ''
    );
  }

  private nombreSubcategoriaActiva(): string {
    const uuid = this.form.subcategoria_uuid;
    if (uuid) {
      const fromList =
        this.subcategorias.find((s) => s.uuid === uuid)?.nombre ||
        this.subcategoriasAgencia.find((s) => s.uuid === uuid)?.nombre;
      if (fromList) return fromList;
    }
    return (
      this.articuloDetalle?.subcategoria_nombre ||
      this.articulo?.subcategoria_nombre ||
      ''
    );
  }

  private formVacio() {
    return {
      categoria_uuid: '',
      subcategoria_uuid: '',
      bodega_uuid: '',
      uuid_estado: '',
      uuid_estado_inicial_articulo: '',
      codigo: '',
      nombre: '',
      numero_serie: '',
      marca: '',
      modelo: '',
      anio: '',
      color: '',
      procesador: '',
      ram: '',
      almacenamiento: '',
      grafica: '',
      condiciones: {
        condiciones_fisicas: '',
        condiciones_esteticas: '',
        condiciones_funcionales: '',
        fallas_internas: '',
      } as Record<string, string>,
      incluidos: {} as Record<string, string>,
    };
  }

  private resetFichaCampos(): void {
    this.form.marca = '';
    this.form.modelo = '';
    this.form.anio = '';
    this.form.color = '';
    this.form.procesador = '';
    this.form.ram = '';
    this.form.almacenamiento = '';
    this.form.grafica = '';
    this.resetIncluidosVals();
  }

  private resetIncluidosVals(): void {
    this.form.incluidos = {};
    for (const slot of this.incluidoSlots) {
      this.form.incluidos[slot.key] = NO_APLICA;
    }
  }

  private resetForm(): void {
    this.form = this.formVacio();
    this.incluidoOptionsBySlot = {};
    this.modoCategoriaFija = false;
    this.agenciaNombre = '';
    this.categoriaNombreFija = '';
    this.agenciaUuid = '';
    this.categorias = [];
    this.subcategorias = [];
    this.subcategoriasAgencia = [];
    this.bodegasArbol = [];
    this.estados = [];
    this.estadosIniciales = [];
    this.articuloDetalle = null;
    this.imagenPreview = null;
    this.imagenNueva = null;
    this.imagenDirty = false;
  }

  private parseApiError(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const body = error.error as { detail?: string; code?: string } | null;
      if (body?.code === 'ARTICULO_AGENCIA_INVALIDA') {
        return (
          body.detail ??
          'La agencia de la bodega no coincide con la de la categoría del artículo.'
        );
      }
      if (body?.code === 'ARTICULO_DUPLICADO') {
        return body.detail ?? 'Ya existe un artículo con el mismo código o número de serie.';
      }
      if (typeof body?.detail === 'string') return body.detail;
      if (error.status === 403) return 'No tienes permiso para realizar esta acción.';
      if (error.status === 422) return 'Revisa los datos del formulario.';
    }
    return 'No fue posible completar la operación.';
  }
}
