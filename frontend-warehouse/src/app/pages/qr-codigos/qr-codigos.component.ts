import {
  Component,
  OnDestroy,
  OnInit,
  ElementRef,
  Input,
  computed,
  inject,
  signal,
  effect,
  viewChild,
} from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import QRCode from 'qrcode';
import { Html5Qrcode, Html5QrcodeScannerState } from 'html5-qrcode';
import { finalize, forkJoin } from 'rxjs';
import { Articulo } from '../../core/models/articulo.model';
import { Categoria, Subcategoria } from '../../core/models/categoria.model';
import { AgenciaApi } from '../../core/models/usuario-admin.model';
import { AgenciaApiService } from '../../core/services/agencia-api.service';
import { ArticuloApiService } from '../../core/services/articulo-api.service';
import { AuthSessionService } from '../../core/services/auth-session.service';
import { CategoriaApiService } from '../../core/services/categoria-api.service';
import { EstadoCatalogoService } from '../../core/services/estado-catalogo.service';
import { BadgeEstadoView } from '../../core/utils/estado-colores.utils';
import {
  buildArticuloQrUrl,
  extractArticuloUuidFromQr,
  getQrPublicOrigin,
  isLoopbackOrigin,
  mensajeErrorCamara,
  MSG_AGENCIA_SIN_ACCESO,
  setQrPublicOrigin,
} from '../../core/utils/articulo-qr.utils';
import { StatusBadgeComponent } from '../../shared/components/status-badge/status-badge.component';
import { UiSelectComponent } from '../../shared/components/ui-select/ui-select.component';
import { UiSelectOption } from '../../shared/components/ui-select/ui-select.model';

type ModoPagina = 'generar' | 'leer';

interface SugerenciaEquipo {
  uuid: string;
  codigo: string;
  nombre: string;
  subtitulo: string;
}

interface FilaEquipoQr {
  articulo: Articulo;
  categoria: string;
  subcategoria: string;
}

@Component({
  selector: 'app-qr-codigos',
  standalone: true,
  imports: [FormsModule, StatusBadgeComponent, UiSelectComponent],
  templateUrl: './qr-codigos.component.html',
  styleUrl: './qr-codigos.component.scss',
})
export class QrCodigosComponent implements OnInit, OnDestroy {
  /** Embebido dentro de Configuración (sin hero propio). */
  @Input() embedded = false;

  private readonly articuloApi = inject(ArticuloApiService);
  private readonly categoriaApi = inject(CategoriaApiService);
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly auth = inject(AuthSessionService);
  private readonly router = inject(Router);
  private readonly estadoCatalogo = inject(EstadoCatalogoService);

  readonly scannerHost = viewChild<ElementRef<HTMLDivElement>>('scannerHost');

  modo = signal<ModoPagina>('generar');
  equipoSeleccionadoId = signal('');
  busqueda = signal('');
  filtroAgencia = signal('');
  filtroCategoria = signal('');
  filtroSubcategoria = signal('');
  sugerenciasAbiertas = signal(false);
  origenPublico = signal(getQrPublicOrigin());
  qrDataUrl = signal<string | null>(null);
  qrContenido = signal('');
  errorGeneracion = signal<string | null>(null);
  avisoOrigen = signal<string | null>(null);
  enlaceCopiado = signal(false);

  escaneando = signal(false);
  errorEscaneo = signal<string | null>(null);
  ultimoEscaneo = signal<string | null>(null);

  readonly agencias = signal<AgenciaApi[]>([]);
  readonly articulos = signal<Articulo[]>([]);
  readonly categorias = signal<Categoria[]>([]);
  readonly subcategorias = signal<Subcategoria[]>([]);
  readonly cargandoArticulos = signal(false);
  readonly errorCatalogo = signal<string | null>(null);
  readonly articuloDetectado = signal<Articulo | null>(null);
  readonly cargandoDetectado = signal(false);

  private scanner: Html5Qrcode | null = null;

  readonly badgeDetectado = computed((): BadgeEstadoView => {
    const art = this.articuloDetectado();
    return this.estadoCatalogo.badgeInventario({
      estado_nombre: art?.estado_nombre ?? '',
      estado_codigo: art?.estado_codigo,
      uuid_estado: art?.uuid_estado,
      estado_color: art?.estado_color,
      estado_texto_color: art?.estado_texto_color,
    });
  });

  badgeArticulo(art: Articulo): BadgeEstadoView {
    return this.estadoCatalogo.badgeInventario({
      estado_nombre: art.estado_nombre,
      estado_codigo: art.estado_codigo,
      uuid_estado: art.uuid_estado,
      estado_color: art.estado_color,
      estado_texto_color: art.estado_texto_color,
    });
  }
  readonly agenciaBloqueada = computed(() => !this.auth.isAdmin() && !!this.auth.agenciaUuid());

  private readonly subByUuid = computed(() => {
    const map = new Map<string, Subcategoria>();
    for (const s of this.subcategorias()) map.set(s.uuid, s);
    return map;
  });

  private readonly catByUuid = computed(() => {
    const map = new Map<string, Categoria>();
    for (const c of this.categorias()) map.set(c.uuid, c);
    return map;
  });

  readonly agenciaOptions = computed<UiSelectOption[]>(() => [
    { value: '', label: 'Selecciona una agencia…' },
    ...this.agencias()
      .slice()
      .sort((a, b) => a.nombre.localeCompare(b.nombre))
      .map((a) => ({
        value: a.uuid,
        label: a.codigo ? `${a.codigo} — ${a.nombre}` : a.nombre,
      })),
  ]);

  readonly categoriaOptions = computed<UiSelectOption[]>(() => {
    if (!this.filtroAgencia()) {
      return [{ value: '', label: 'Primero selecciona una agencia' }];
    }
    return [
      { value: '', label: 'Selecciona una categoría…' },
      ...this.categorias()
        .slice()
        .sort((a, b) => a.nombre.localeCompare(b.nombre))
        .map((c) => ({ value: c.uuid, label: c.nombre })),
    ];
  });

  readonly subcategoriaOptions = computed<UiSelectOption[]>(() => {
    const cat = this.filtroCategoria();
    if (!this.filtroAgencia()) {
      return [{ value: '', label: 'Primero selecciona una agencia' }];
    }
    if (!cat) {
      return [{ value: '', label: 'Primero selecciona una categoría' }];
    }
    const lista = this.subcategorias()
      .filter((s) => s.categoria_uuid === cat)
      .slice()
      .sort((a, b) => a.nombre.localeCompare(b.nombre));
    return [
      { value: '', label: 'Todas las subcategorías' },
      ...lista.map((s) => ({ value: s.uuid, label: s.nombre })),
    ];
  });

  readonly filasTabla = computed((): FilaEquipoQr[] => {
    if (!this.filtroAgencia()) return [];

    const q = this.busqueda().trim().toLowerCase();
    const cat = this.filtroCategoria();
    const sub = this.filtroSubcategoria();
    const subMap = this.subByUuid();
    const catMap = this.catByUuid();

    return this.articulos()
      .filter((a) => {
        const subcat = subMap.get(a.subcategoria_uuid);
        if (cat && subcat?.categoria_uuid !== cat) return false;
        if (sub && a.subcategoria_uuid !== sub) return false;
        if (!q) return true;
        const catNombre = subcat ? catMap.get(subcat.categoria_uuid)?.nombre ?? '' : '';
        const subNombre = subcat?.nombre ?? a.subcategoria_nombre ?? '';
        return (
          a.codigo.toLowerCase().includes(q) ||
          a.nombre.toLowerCase().includes(q) ||
          (a.numero_serie ?? '').toLowerCase().includes(q) ||
          catNombre.toLowerCase().includes(q) ||
          subNombre.toLowerCase().includes(q)
        );
      })
      .map((a) => {
        const subcat = subMap.get(a.subcategoria_uuid);
        const catNombre = subcat ? catMap.get(subcat.categoria_uuid)?.nombre ?? '—' : '—';
        return {
          articulo: a,
          categoria: catNombre,
          subcategoria: subcat?.nombre ?? a.subcategoria_nombre ?? '—',
        };
      })
      .sort((a, b) => a.articulo.codigo.localeCompare(b.articulo.codigo));
  });

  /** Paginación móvil: máximo 4 cards por página. */
  readonly pageSizeMovil = 4;
  readonly paginaMovil = signal(1);

  readonly totalPaginasMovil = computed(() => {
    const total = this.filasTabla().length;
    return Math.max(1, Math.ceil(total / this.pageSizeMovil));
  });

  readonly filasMovilPaginadas = computed((): FilaEquipoQr[] => {
    const page = Math.min(this.paginaMovil(), this.totalPaginasMovil());
    const start = (page - 1) * this.pageSizeMovil;
    return this.filasTabla().slice(start, start + this.pageSizeMovil);
  });

  readonly labelPaginadorMovil = computed(() => {
    const total = this.filasTabla().length;
    if (total === 0) return '0 equipos';
    const page = Math.min(this.paginaMovil(), this.totalPaginasMovil());
    const start = (page - 1) * this.pageSizeMovil + 1;
    const end = Math.min(page * this.pageSizeMovil, total);
    return `${start}–${end} de ${total}`;
  });

  readonly sugerenciasBusqueda = computed((): SugerenciaEquipo[] => {
    const q = this.busqueda().trim().toLowerCase();
    if (q.length < 1) return [];
    return this.filasTabla()
      .slice(0, 8)
      .map((f) => ({
        uuid: f.articulo.uuid,
        codigo: f.articulo.codigo,
        nombre: f.articulo.nombre,
        subtitulo: `${f.categoria} · ${f.subcategoria}`,
      }));
  });

  readonly equipoSeleccionado = computed(() => {
    const id = this.equipoSeleccionadoId();
    return id ? this.articulos().find((a) => a.uuid === id) : undefined;
  });

  readonly metaEquipoSeleccionado = computed(() => {
    const eq = this.equipoSeleccionado();
    if (!eq) return { categoria: '—', subcategoria: '—' };
    const sub = this.subByUuid().get(eq.subcategoria_uuid);
    const cat = sub ? this.catByUuid().get(sub.categoria_uuid) : undefined;
    return {
      categoria: eq.categoria_nombre || cat?.nombre || '—',
      subcategoria: eq.subcategoria_nombre || sub?.nombre || '—',
    };
  });

  readonly labelAgenciaSeleccionada = computed(() => {
    const eq = this.equipoSeleccionado();
    if (eq?.agencia_nombre) return eq.agencia_nombre;
    const uuid = this.filtroAgencia() || eq?.agencia_uuid;
    const ag = this.agencias().find((a) => a.uuid === uuid);
    return ag?.nombre || '—';
  });

  readonly puedeGenerar = computed(() => !!this.equipoSeleccionadoId());

  constructor() {
    effect(() => {
      if (this.modo() !== 'leer') {
        void this.detenerEscaneo();
      }
    });

    effect(() => {
      // Reinicia / clampea página móvil al filtrar o cambiar catálogo.
      const totalPages = this.totalPaginasMovil();
      const current = this.paginaMovil();
      if (current > totalPages) {
        this.paginaMovil.set(totalPages);
      }
    });
  }

  ngOnInit(): void {
    this.estadoCatalogo.cargar().subscribe();
    this.cargarAgencias();
    this.validarOrigenPublico();
  }

  ngOnDestroy(): void {
    void this.detenerEscaneo();
  }

  setModo(m: ModoPagina): void {
    this.modo.set(m);
    if (m === 'generar') {
      void this.detenerEscaneo();
    }
  }

  onBusquedaChange(value: string): void {
    this.busqueda.set(value);
    this.sugerenciasAbiertas.set(value.trim().length > 0);
    this.paginaMovil.set(1);
  }

  onBusquedaFocus(): void {
    if (this.busqueda().trim().length > 0) {
      this.sugerenciasAbiertas.set(true);
    }
  }

  onBusquedaBlur(): void {
    window.setTimeout(() => this.sugerenciasAbiertas.set(false), 160);
  }

  seleccionarSugerencia(s: SugerenciaEquipo): void {
    this.busqueda.set(s.codigo);
    this.sugerenciasAbiertas.set(false);
    this.paginaMovil.set(1);
    this.seleccionarEquipo(s.uuid);
  }

  onFiltroAgencia(value: string): void {
    if (this.agenciaBloqueada()) return;
    this.filtroAgencia.set(value);
    this.filtroCategoria.set('');
    this.filtroSubcategoria.set('');
    this.equipoSeleccionadoId.set('');
    this.qrDataUrl.set(null);
    this.busqueda.set('');
    this.paginaMovil.set(1);
    if (value) {
      this.cargarCatalogoPorAgencia(value);
    } else {
      this.articulos.set([]);
      this.categorias.set([]);
      this.subcategorias.set([]);
      this.errorCatalogo.set(null);
    }
  }

  onFiltroCategoria(value: string): void {
    this.filtroCategoria.set(value);
    this.filtroSubcategoria.set('');
    this.paginaMovil.set(1);
  }

  onFiltroSubcategoria(value: string): void {
    this.filtroSubcategoria.set(value);
    this.paginaMovil.set(1);
  }

  paginaAnteriorMovil(): void {
    this.paginaMovil.update((p) => Math.max(1, p - 1));
  }

  paginaSiguienteMovil(): void {
    this.paginaMovil.update((p) => Math.min(this.totalPaginasMovil(), p + 1));
  }

  seleccionarEquipo(uuid: string): void {
    this.equipoSeleccionadoId.set(uuid);
    this.qrDataUrl.set(null);
    this.errorGeneracion.set(null);
  }

  cargarAgencias(): void {
    this.cargandoArticulos.set(true);
    this.errorCatalogo.set(null);
    this.agenciaApi
      .listar()
      .pipe(finalize(() => this.cargandoArticulos.set(false)))
      .subscribe({
        next: (ags) => {
          const activas = ags.filter((a) => a.activa !== false);
          this.agencias.set(activas.length ? activas : ags);

          const propia = this.auth.agenciaUuid();
          if (propia && (this.agenciaBloqueada() || activas.some((a) => a.uuid === propia))) {
            this.filtroAgencia.set(propia);
            this.cargarCatalogoPorAgencia(propia);
          }
        },
        error: () => {
          this.agencias.set([]);
          this.errorCatalogo.set('No fue posible cargar las agencias.');
        },
      });
  }

  cargarCatalogo(): void {
    const agenciaUuid = this.filtroAgencia();
    if (!agenciaUuid) {
      this.cargarAgencias();
      return;
    }
    this.cargarCatalogoPorAgencia(agenciaUuid);
  }

  private cargarCatalogoPorAgencia(agenciaUuid: string): void {
    this.cargandoArticulos.set(true);
    this.errorCatalogo.set(null);

    forkJoin({
      articulos: this.articuloApi.listar({ agenciaUuid }),
      categorias: this.categoriaApi.listarCategorias({ agenciaUuid, unicas: true }),
      subcategorias: this.categoriaApi.listarSubcategorias({ agenciaUuid }),
    })
      .pipe(finalize(() => this.cargandoArticulos.set(false)))
      .subscribe({
        next: ({ articulos, categorias, subcategorias }) => {
          this.articulos.set(articulos);
          this.categorias.set(categorias);
          this.subcategorias.set(subcategorias);
        },
        error: () => {
          this.articulos.set([]);
          this.categorias.set([]);
          this.subcategorias.set([]);
          this.errorCatalogo.set('No fue posible cargar el inventario de esta agencia.');
        },
      });
  }

  onOrigenPublicoChange(value: string): void {
    this.origenPublico.set(value.trim());
    this.qrDataUrl.set(null);
    this.validarOrigenPublico();
  }

  guardarOrigenPublico(): void {
    const origin = this.origenPublico().trim().replace(/\/$/, '');
    if (!origin) {
      this.errorGeneracion.set('Indica un origen válido, por ejemplo https://192.168.1.20:8443');
      return;
    }
    try {
      new URL(origin);
    } catch {
      this.errorGeneracion.set('URL inválida. Usa el formato https://IP:8443');
      return;
    }
    setQrPublicOrigin(origin);
    this.origenPublico.set(origin);
    this.qrDataUrl.set(null);
    this.errorGeneracion.set(null);
    this.validarOrigenPublico();
  }

  usarOrigenActual(): void {
    const origin = window.location.origin;
    this.origenPublico.set(origin);
    setQrPublicOrigin(origin);
    this.qrDataUrl.set(null);
    this.validarOrigenPublico();
  }

  private validarOrigenPublico(): void {
    const origin = this.origenPublico().trim() || getQrPublicOrigin();
    if (isLoopbackOrigin(origin)) {
      this.avisoOrigen.set(
        'Este origen es localhost: el teléfono no podrá abrirlo. Pon la IP de tu PC con HTTPS, ej. https://192.168.x.x:8443 (README, sección «Códigos QR»).'
      );
      return;
    }
    if (origin.startsWith('http://') && !isLoopbackOrigin(origin)) {
      this.avisoOrigen.set(
        'Con HTTP en IP de red el navegador del teléfono bloqueará la cámara. Usa HTTPS (README, sección «Códigos QR»).'
      );
      return;
    }
    this.avisoOrigen.set(null);
  }

  async generarQr(): Promise<void> {
    this.errorGeneracion.set(null);
    const equipo = this.equipoSeleccionado();
    if (!equipo) {
      this.errorGeneracion.set('Selecciona un equipo de la tabla.');
      return;
    }

    const origin = (this.origenPublico().trim() || getQrPublicOrigin()).replace(/\/$/, '');
    if (!origin) {
      this.errorGeneracion.set('Configura el origen público del QR.');
      return;
    }
    try {
      new URL(origin);
    } catch {
      this.errorGeneracion.set('Origen público inválido.');
      return;
    }

    setQrPublicOrigin(origin);
    this.origenPublico.set(origin);
    this.validarOrigenPublico();

    if (isLoopbackOrigin(origin)) {
      this.errorGeneracion.set(
        'No generes el QR con localhost si lo vas a escanear desde el teléfono. Usa la IP de tu red con HTTPS.'
      );
      return;
    }

    const contenido = buildArticuloQrUrl(equipo.uuid, origin);

    try {
      const dataUrl = await QRCode.toDataURL(contenido, {
        width: 280,
        margin: 2,
        color: { dark: '#1c1c68', light: '#ffffff' },
        errorCorrectionLevel: 'M',
      });
      this.qrContenido.set(contenido);
      this.qrDataUrl.set(dataUrl);
    } catch {
      this.errorGeneracion.set('No se pudo generar el código QR.');
      this.qrDataUrl.set(null);
    }
  }

  descargarQr(): void {
    const dataUrl = this.qrDataUrl();
    const equipo = this.equipoSeleccionado();
    if (!dataUrl) return;

    const nombre = equipo ? `qr-${equipo.codigo}.png` : 'qr-equipo.png';
    const enlace = document.createElement('a');
    enlace.href = dataUrl;
    enlace.download = nombre;
    enlace.click();
  }

  async copiarContenido(): Promise<void> {
    const texto = this.qrContenido();
    if (!texto) return;
    try {
      await navigator.clipboard.writeText(texto);
      this.enlaceCopiado.set(true);
      window.setTimeout(() => this.enlaceCopiado.set(false), 1800);
    } catch {
      /* ignore */
    }
  }

  abrirFichaDetectada(): void {
    const art = this.articuloDetectado();
    if (!art) return;
    void this.router.navigate(['/equipo', art.uuid]);
  }

  async iniciarEscaneo(): Promise<void> {
    const host = this.scannerHost()?.nativeElement;
    if (!host || this.escaneando()) return;

    this.errorEscaneo.set(null);
    this.ultimoEscaneo.set(null);
    this.articuloDetectado.set(null);
    host.innerHTML = '';

    const scannerId = 'qr-reader-viewport';
    const viewport = document.createElement('div');
    viewport.id = scannerId;
    host.appendChild(viewport);

    this.scanner = new Html5Qrcode(scannerId);

    try {
      await this.scanner.start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 240, height: 240 } },
        (decoded) => this.onQrLeido(decoded),
        () => undefined
      );
      this.escaneando.set(true);
    } catch {
      host.innerHTML = '';
      this.scanner = null;
      this.errorEscaneo.set(mensajeErrorCamara());
    }
  }

  async detenerEscaneo(): Promise<void> {
    if (!this.scanner) {
      this.escaneando.set(false);
      return;
    }

    try {
      const state = this.scanner.getState();
      if (state === Html5QrcodeScannerState.SCANNING) {
        await this.scanner.stop();
      }
      this.scanner.clear();
    } catch {
      /* ignore */
    }

    this.scanner = null;
    this.escaneando.set(false);

    const host = this.scannerHost()?.nativeElement;
    if (host) {
      host.innerHTML = '';
    }
  }

  async escanearArchivo(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const archivo = input.files?.[0];
    input.value = '';
    if (!archivo) return;

    await this.detenerEscaneo();
    this.errorEscaneo.set(null);

    const scanner = new Html5Qrcode('qr-file-scanner-temp');
    try {
      const resultado = await scanner.scanFile(archivo, false);
      this.onQrLeido(resultado);
    } catch {
      this.errorEscaneo.set('No se detectó ningún código QR en la imagen.');
    } finally {
      try {
        scanner.clear();
      } catch {
        /* noop */
      }
    }
  }

  private onQrLeido(contenido: string): void {
    if (this.ultimoEscaneo() === contenido) return;
    this.ultimoEscaneo.set(contenido);
    this.errorEscaneo.set(null);
    this.resolverArticuloDesdeQr(contenido);
  }

  private puedeLeerQrDeArticulo(art: Articulo): boolean {
    if (this.auth.isAdmin()) return true;
    const propia = this.auth.agenciaUuid();
    return !!propia && art.agencia_uuid === propia;
  }

  private rechazarQrAgenciaAjena(): void {
    this.articuloDetectado.set(null);
    this.errorEscaneo.set(MSG_AGENCIA_SIN_ACCESO);
  }

  private resolverArticuloDesdeQr(contenido: string): void {
    const uuid = extractArticuloUuidFromQr(contenido);
    if (!uuid) {
      this.articuloDetectado.set(null);
      this.errorEscaneo.set('El QR no corresponde a un equipo del inventario.');
      return;
    }

    const local = this.articulos().find((a) => a.uuid === uuid);
    if (local) {
      if (!this.puedeLeerQrDeArticulo(local)) {
        this.rechazarQrAgenciaAjena();
        return;
      }
      this.articuloDetectado.set(local);
      return;
    }

    this.cargandoDetectado.set(true);
    this.articuloApi
      .obtener(uuid)
      .pipe(finalize(() => this.cargandoDetectado.set(false)))
      .subscribe({
        next: (art) => {
          if (!this.puedeLeerQrDeArticulo(art)) {
            this.rechazarQrAgenciaAjena();
            return;
          }
          this.articuloDetectado.set(art);
        },
        error: (err: unknown) => {
          this.articuloDetectado.set(null);
          if (err instanceof HttpErrorResponse && err.status === 403) {
            const detail = (err.error as { detail?: string } | null)?.detail;
            this.errorEscaneo.set(
              typeof detail === 'string' ? detail : MSG_AGENCIA_SIN_ACCESO,
            );
            return;
          }
          this.errorEscaneo.set('No se encontró el equipo asociado a este QR.');
        },
      });
  }
}
