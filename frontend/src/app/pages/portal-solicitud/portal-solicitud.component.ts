import { HttpErrorResponse } from '@angular/common/http';
import { NgTemplateOutlet } from '@angular/common';
import {
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  computed,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { Html5Qrcode, Html5QrcodeScannerState } from 'html5-qrcode';
import { Articulo } from '../../core/models/articulo.model';
import { Categoria, Subcategoria } from '../../core/models/categoria.model';
import { AgenciaApi } from '../../core/models/usuario-admin.model';
import { PersonaApiService } from '../../core/services/persona-api.service';
import {
  PersonaApi,
  TipoAsignacion,
  etiquetaPersona,
} from '../../core/models/persona.model';
import { AgenciaApiService } from '../../core/services/agencia-api.service';
import { ArticuloApiService } from '../../core/services/articulo-api.service';
import { AuthSessionService } from '../../core/services/auth-session.service';
import { CategoriaApiService } from '../../core/services/categoria-api.service';
import { MobileNavIcon, MobileShellService } from '../../core/services/mobile-shell.service';
import { SolicitudApiService } from '../../core/services/solicitud-api.service';
import {
  extractArticuloUuidFromQr,
  mensajeErrorCamara,
  MSG_AGENCIA_SIN_ACCESO,
} from '../../core/utils/articulo-qr.utils';
import {
  articulosVisiblesEnPortal,
  esAccesorioKit as articuloEsAccesorioKit,
  esChatarra,
  esPadreKit as articuloEsPadreKit,
  padreDelKit as articuloPadreDelKit,
  raizKit,
  unidadesSeleccion,
  uuidsDeIncluidos,
  uuidsKitSolicitud,
} from '../../core/utils/portal-articulo.utils';
import { codigoDeEstado, esCodigoDisponible } from '../../core/utils/catalogo.utils';

type PasoSolicitud = 'seleccion' | 'formulario' | 'exito';

function fechaHoyLocal(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

interface TabCategoria {
  id: string | 'todos';
  label: string;
}

interface RailCategoriaTab {
  id: string;
  label: string;
  icon: string;
}

const RAIL_CATEGORIA_ICON_ORDER: readonly string[] = [
  'equipos',
  'perifericos',
  'audio',
  'filmacion',
  'stands',
];

function categoriaNombreARailIconSlug(nombreReal: string): string {
  const trimmed = nombreReal.trim();
  const n = trimmed
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase();
  if (n.startsWith('equipo')) return 'equipos';
  if (n.startsWith('perifer')) return 'perifericos';
  if (n.startsWith('audio')) return 'audio';
  if (n.startsWith('film')) return 'filmacion';
  if (n.startsWith('stand') || n.startsWith('bodega')) return 'stands';
  return 'otro';
}

@Component({
  selector: 'app-portal-solicitud',
  standalone: true,
  imports: [FormsModule, NgTemplateOutlet],
  templateUrl: './portal-solicitud.component.html',
  styleUrl: './portal-solicitud.component.scss',
})
export class PortalSolicitudComponent implements OnInit, OnDestroy {
  private readonly solicitudApi = inject(SolicitudApiService);
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly categoriaApi = inject(CategoriaApiService);
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly personaApi = inject(PersonaApiService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly mobileShell = inject(MobileShellService);
  readonly auth = inject(AuthSessionService);

  paso = signal<PasoSolicitud>('seleccion');

  /** Modalidad elegida en el paso 2. Define el tab activo. */
  tipoAsignacion = signal<TipoAsignacion>('por_tiempo');
  /** Integrantes de las cuadrillas del líder. Vacío = pide solo para él. */
  integrantes = signal<PersonaApi[]>([]);
  /** A quién va dirigido. Tres valores posibles:
   *    null  — todavía sin elegir, y el envío se bloquea
   *    'mi'  — para el propio líder
   *    uuid  — para ese integrante
   *
   *  NO arranca en «para mí». Lo hizo durante un tiempo y era una trampa: el
   *  valor por defecto era el caso EXCEPCIONAL —un líder con equipo tiene
   *  integrantes, y casi siempre pide para ellos—, el selector vive debajo de
   *  las pestañas de modalidad y nada preguntaba antes de enviar. El equipo
   *  acababa a nombre del líder sin que nadie lo hubiera decidido. */
  integranteUuid = signal<string | null>(null);
  /** Marca para «para mí», que ya no puede ser la cadena vacía: esa es ahora
   *  «sin elegir» y son cosas distintas. */
  readonly PARA_MI = 'mi';
  readonly etiquetaPersona = etiquetaPersona;
  busqueda = signal('');
  filtroCategoria = signal<string | 'todos'>('todos');
  seleccionados = signal<string[]>([]);
  error = signal<string | null>(null);
  enviando = signal(false);
  solicitudRef = signal('');
  /** UUID preseleccionado desde QR (`?articulo=`). */
  private articuloQrPendiente: string | null = null;

  readonly scannerHost = viewChild<ElementRef<HTMLDivElement>>('portalQrScanner');
  readonly scannerAbierto = signal(false);
  readonly escaneandoQr = signal(false);
  readonly errorScan = signal<string | null>(null);
  readonly mensajeQr = signal<string | null>(null);
  private scanner: Html5Qrcode | null = null;
  private ultimoQrProcesado = '';

  readonly articulos = signal<Articulo[]>([]);
  readonly categorias = signal<Categoria[]>([]);
  readonly subcategorias = signal<Subcategoria[]>([]);
  readonly agenciaActual = signal<AgenciaApi | null>(null);
  readonly maxEquiposPorSolicitud = signal(3);
  readonly cargando = signal(true);

  seleccionarTipo(tipo: TipoAsignacion): void {
    this.tipoAsignacion.set(tipo);
    this.error.set(null);
  }

  form = {
    solicitante: '',
    departamento: '',
    motivo: '',
    notas: '',
    fechaSolicitud: fechaHoyLocal(),
    fechaNecesaria: '',
  };

  constructor() {
    effect(() => {
      const agenciaUuid = this.auth.agenciaUuid();
      if (!agenciaUuid) {
        this.articulos.set([]);
        this.categorias.set([]);
        this.subcategorias.set([]);
        this.agenciaActual.set(null);
        this.cargando.set(false);
        return;
      }
      this.cargarCatalogo(agenciaUuid);
    });

    effect(() => {
      const paso = this.paso();
      const catActiva = this.filtroCategoria();
      const tabs = this.tabCategorias();

      this.mobileShell.setContext({
        sectionKey: 'solicitar',
        viewTitle:
          paso === 'exito'
            ? 'Enviada'
            : paso === 'formulario'
              ? 'Formulario'
              : (tabs.find((t) => t.id === catActiva)?.label ?? 'Solicitar'),
        sectionTitle: 'Solicitar',
        items: tabs.map((tab) => ({
          id: String(tab.id),
          label: tab.label,
          icon: this.iconoNavCategoria(tab.id, tab.label),
          active: paso === 'seleccion' && catActiva === tab.id,
          run: () => this.setCategoria(tab.id),
        })),
      });
    });
  }

  ngOnDestroy(): void {
    void this.cerrarScanner();
    this.mobileShell.clearContextIfOwner('solicitar');
  }

  logout(): void {
    this.auth.logoutAndRedirect(this.router);
  }

  /** Icono del rail / bottom-nav según categoría. */
  iconoCategoria(id: string | 'todos', label: string): string {
    if (id === 'todos') return 'panel';
    return categoriaNombreARailIconSlug(label);
  }

  private iconoNavCategoria(
    id: string | 'todos',
    label: string,
  ): MobileNavIcon {
    const slug = this.iconoCategoria(id, label);
    switch (slug) {
      case 'panel':
        return 'panel';
      case 'equipos':
        return 'equipos';
      case 'perifericos':
        return 'perifericos';
      case 'audio':
        return 'audio';
      case 'filmacion':
        return 'filmacion';
      case 'stands':
        return 'bodega';
      default:
        return 'default';
    }
  }

  ngOnInit(): void {
    // El backend ya acota por líder: solo llegan los integrantes propios.
    // Si falla o viene vacío, el líder simplemente pide para él.
    this.personaApi.listar().subscribe({
      next: (lista) => this.integrantes.set(lista.filter((p) => p.activo)),
      error: () => this.integrantes.set([]),
    });
    this.auth.refreshSession().subscribe();
    const nombre = this.auth.displayNombre();
    if (nombre && nombre !== 'Usuario') {
      this.form.solicitante = nombre;
    }

    const fromQuery = this.route.snapshot.queryParamMap.get('articulo')?.trim() ?? '';
    if (fromQuery) {
      this.articuloQrPendiente = fromQuery;
      this.paso.set('seleccion');
      if (this.articulos().length > 0) {
        this.aplicarArticuloDesdeQr();
      }
    }
  }

  readonly tabCategorias = computed((): TabCategoria[] => [
    { id: 'todos', label: 'Todos' },
    ...this.railCategorias().map((c) => ({ id: c.id, label: c.label })),
  ]);

  /** Categorías del rail en el mismo orden que Existencias. */
  readonly railCategorias = computed((): RailCategoriaTab[] => {
    const items = this.categorias().map((cat) => ({
      id: cat.uuid,
      label: labelCategoriaRail(cat.nombre),
      icon: categoriaNombreARailIconSlug(cat.nombre),
    }));

    return items.sort((a, b) => {
      const ia = RAIL_CATEGORIA_ICON_ORDER.indexOf(a.icon);
      const ib = RAIL_CATEGORIA_ICON_ORDER.indexOf(b.icon);
      return (ia === -1 ? RAIL_CATEGORIA_ICON_ORDER.length : ia)
        - (ib === -1 ? RAIL_CATEGORIA_ICON_ORDER.length : ib);
    });
  });

  readonly labelAgenciaVista = computed(() => {
    const ag = this.agenciaActual();
    if (!ag) return this.auth.agenciaLabel() || 'Sin agencia';
    return ag.nombre;
  });

  private readonly subByUuid = computed(() => {
    const map = new Map<string, Subcategoria>();
    for (const s of this.subcategorias()) map.set(s.uuid, s);
    return map;
  });

  private readonly catByUuid = computed(() => {
    const map = new Map<string, string>();
    for (const c of this.categorias()) map.set(c.uuid, labelCategoriaRail(c.nombre));
    return map;
  });

  readonly totalDisponibles = computed(
    () => this.articulos().filter((a) => esCodigoDisponible(codigoDeEstado(a))).length
  );

  readonly articulosFiltrados = computed(() => {
    const cat = this.filtroCategoria();
    const q = this.busqueda().trim().toLowerCase();
    let lista = [...this.articulos()];

    if (cat !== 'todos') {
      const subUuids = new Set(
        this.subcategorias()
          .filter((s) => s.categoria_uuid === cat)
          .map((s) => s.uuid)
      );
      lista = lista.filter((a) => subUuids.has(a.subcategoria_uuid));
    }

    if (q) {
      lista = lista.filter((a) => {
        const sub = this.subByUuid().get(a.subcategoria_uuid);
        const catNombre = sub ? this.catByUuid().get(sub.categoria_uuid) ?? '' : '';
        const subNombre = sub?.nombre ?? '';
        return (
          a.codigo.toLowerCase().includes(q) ||
          a.nombre.toLowerCase().includes(q) ||
          catNombre.toLowerCase().includes(q) ||
          subNombre.toLowerCase().includes(q)
        );
      });
    }

    return lista.sort((a, b) => {
      const aDisp = esCodigoDisponible(codigoDeEstado(a)) ? 0 : 1;
      const bDisp = esCodigoDisponible(codigoDeEstado(b)) ? 0 : 1;
      return aDisp - bDisp || a.nombre.localeCompare(b.nombre);
    });
  });

  readonly articulosSeleccionados = computed(() => {
    const ids = new Set(this.seleccionados());
    return this.articulos().filter((a) => ids.has(a.uuid));
  });

  readonly gruposCarrito = computed(() => {
    const catalogo = this.articulos();
    const ids = new Set(this.seleccionados());
    const vistos = new Set<string>();
    const grupos: { padre: Articulo; incluidos: Articulo[] }[] = [];
    for (const art of catalogo) {
      if (!ids.has(art.uuid)) continue;
      const raiz = raizKit(art, catalogo);
      if (vistos.has(raiz.uuid)) continue;
      vistos.add(raiz.uuid);
      grupos.push({
        padre: raiz,
        incluidos: uuidsDeIncluidos(raiz.incluidos)
          .map((id) => catalogo.find((a) => a.uuid === id) ?? null)
          .filter((a): a is Articulo => a !== null),
      });
    }
    return grupos;
  });

  setCategoria(cat: string | 'todos'): void {
    this.filtroCategoria.set(cat);
    if (this.paso() !== 'seleccion') {
      this.volverSeleccion();
    }
  }

  estaSeleccionado(id: string): boolean {
    return this.seleccionados().includes(id);
  }

  esAccesorioKit(art: Articulo): boolean {
    return articuloEsAccesorioKit(art);
  }

  esPadreKit(art: Articulo): boolean {
    return articuloEsPadreKit(art);
  }

  padreDelKit(art: Articulo): Articulo | null {
    return articuloPadreDelKit(art, this.articulos());
  }

  incluidosDe(art: Articulo): Articulo[] {
    return uuidsDeIncluidos(art.incluidos)
      .map((id) => this.articulos().find((a) => a.uuid === id) ?? null)
      .filter((a): a is Articulo => a !== null);
  }

  toggleArticulo(art: Articulo): void {
    if (!this.puedeSeleccionar(art)) return;

    const catalogo = this.articulos();
    const kitIds = uuidsKitSolicitud(art, catalogo);
    const yaEnCarrito = kitIds.every((id) => this.seleccionados().includes(id));

    if (yaEnCarrito) {
      this.seleccionados.update((ids) => ids.filter((id) => !kitIds.includes(id)));
      this.error.set(null);
      this.mensajeQr.set(null);
      return;
    }

    const incompleto = this.mensajeKitIncompleto(art);
    if (incompleto) {
      this.error.set(incompleto);
      return;
    }

    const idsSinEste = this.seleccionados().filter((id) => !kitIds.includes(id));
    const unidades = unidadesSeleccion(idsSinEste, catalogo) + 1;
    const max = this.maxEquiposPorSolicitud();
    if (unidades > max) {
      this.error.set(
        max === 1
          ? 'Tu agencia solo permite 1 equipo por solicitud.'
          : `Tu agencia permite máximo ${max} equipos por solicitud.`
      );
      return;
    }

    this.seleccionados.update((ids) => [...ids.filter((id) => !kitIds.includes(id)), ...kitIds]);
    this.error.set(null);
    this.mensajeQr.set(null);
  }

  /** Abre el escáner QR (solo se muestra el FAB en responsive). */
  async abrirScanner(): Promise<void> {
    if (this.paso() !== 'seleccion') return;
    this.errorScan.set(null);
    this.mensajeQr.set(null);
    this.ultimoQrProcesado = '';
    this.scannerAbierto.set(true);

    // Esperar a que el host exista en el DOM.
    await new Promise((r) => setTimeout(r, 50));
    const host = this.scannerHost()?.nativeElement;
    if (!host) {
      this.errorScan.set('No se pudo iniciar la cámara.');
      return;
    }

    host.innerHTML = '';
    const scannerId = 'portal-qr-reader';
    const viewport = document.createElement('div');
    viewport.id = scannerId;
    host.appendChild(viewport);

    this.scanner = new Html5Qrcode(scannerId);
    try {
      await this.scanner.start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (decoded) => void this.onQrEscaneado(decoded),
        () => undefined
      );
      this.escaneandoQr.set(true);
    } catch {
      this.scanner = null;
      host.innerHTML = '';
      this.errorScan.set(mensajeErrorCamara());
    }
  }

  async cerrarScanner(): Promise<void> {
    if (this.scanner) {
      try {
        const state = this.scanner.getState();
        if (state === Html5QrcodeScannerState.SCANNING) {
          await this.scanner.stop();
        }
        this.scanner.clear();
      } catch {
        /* noop */
      }
      this.scanner = null;
    }
    this.escaneandoQr.set(false);
    this.scannerAbierto.set(false);
    this.errorScan.set(null);
    const host = this.scannerHost()?.nativeElement;
    if (host) host.innerHTML = '';
  }

  private async onQrEscaneado(contenido: string): Promise<void> {
    if (!contenido || contenido === this.ultimoQrProcesado) return;
    this.ultimoQrProcesado = contenido;

    const uuid = extractArticuloUuidFromQr(contenido);
    if (!uuid) {
      this.errorScan.set('El QR no corresponde a un equipo del inventario.');
      return;
    }

    let art = this.articulos().find((a) => a.uuid === uuid) ?? null;
    if (!art) {
      try {
        art = await new Promise<Articulo | null>((resolve) => {
          this.articuloApi.obtener(uuid).subscribe({
            next: (a) => resolve(a),
            error: (err: unknown) => {
              if (err instanceof HttpErrorResponse && err.status === 403) {
                this.errorScan.set(MSG_AGENCIA_SIN_ACCESO);
              }
              resolve(null);
            },
          });
        });
      } catch {
        art = null;
      }
    }

    if (!art) {
      if (!this.errorScan()) {
        this.errorScan.set('No se encontró el equipo de este QR en tu agencia.');
      }
      return;
    }

    const resultado = this.agregarArticuloAlResumen(art);
    if (resultado.ok) {
      this.mensajeQr.set(resultado.mensaje);
      this.error.set(null);
      await this.cerrarScanner();
    } else {
      this.errorScan.set(resultado.mensaje);
    }
  }

  /** Agrega el equipo escaneado a la selección (resumen). */
  private agregarArticuloAlResumen(art: Articulo): { ok: boolean; mensaje: string } {
    if (art.agencia_uuid && art.agencia_uuid !== this.auth.agenciaUuid()) {
      return { ok: false, mensaje: MSG_AGENCIA_SIN_ACCESO };
    }
    if (!this.articulos().some((a) => a.uuid === art.uuid)) {
      this.articulos.update((lista) => articulosVisiblesEnPortal([...lista, art]));
    }

    const catalogo = this.articulos();
    const kitIds = uuidsKitSolicitud(art, catalogo);
    if (kitIds.every((id) => this.seleccionados().includes(id))) {
      const raiz = raizKit(art, catalogo);
      return { ok: true, mensaje: `${this.etiquetaSerie(raiz)} ya está en el resumen.` };
    }

    const incompleto = this.mensajeKitIncompleto(art);
    if (incompleto) {
      return { ok: false, mensaje: incompleto };
    }

    const idsSinEste = this.seleccionados().filter((id) => !kitIds.includes(id));
    const max = this.maxEquiposPorSolicitud();
    if (unidadesSeleccion(idsSinEste, catalogo) + 1 > max) {
      return {
        ok: false,
        mensaje:
          max === 1
            ? 'Tu agencia solo permite 1 equipo por solicitud.'
            : `Ya alcanzaste el máximo de ${max} equipos por solicitud.`,
      };
    }

    this.seleccionados.update((ids) => [...ids.filter((id) => !kitIds.includes(id)), ...kitIds]);
    const raiz = raizKit(art, catalogo);
    this.busqueda.set(raiz.numero_serie || raiz.codigo);
    this.paso.set('seleccion');
    const extras = kitIds.length - 1;
    return {
      ok: true,
      mensaje:
        extras > 0
          ? `${raiz.nombre} agregado con ${extras} accesorio(s).`
          : `${this.etiquetaSerie(raiz)} agregado al resumen.`,
    };
  }

  continuar(): void {
    if (this.seleccionados().length === 0) {
      this.error.set('Selecciona al menos un equipo disponible para continuar.');
      return;
    }
    this.error.set(null);
    this.form.fechaSolicitud = fechaHoyLocal();
    this.paso.set('formulario');
  }

  volverSeleccion(): void {
    this.paso.set('seleccion');
    this.error.set(null);
  }

  cancelar(): void {
    this.seleccionados.set([]);
    this.paso.set('seleccion');
    this.error.set(null);
  }

  enviarSolicitud(): void {
    const articulos = this.articulosSeleccionados();

    if (!this.auth.email()) {
      this.error.set('No hay sesión activa. Vuelve a iniciar sesión.');
      return;
    }

    // La fecha solo se exige en préstamos por tiempo: una asignación
    // permanente no tiene «hasta cuándo», y el campo ni siquiera se muestra.
    const esPermanente = this.tipoAsignacion() === 'permanente';
    if (this.integranteUuid() === null) {
      this.error.set(
        'Indica para quién es: para ti o para uno de tus integrantes.',
      );
      return;
    }
    if (!this.form.motivo.trim()) {
      this.error.set('Completa el motivo de la solicitud.');
      return;
    }
    if (!esPermanente && !this.form.fechaNecesaria) {
      this.error.set('Indica la fecha de entrega estimada.');
      return;
    }

    if (articulos.length === 0) {
      this.error.set('Selecciona al menos un equipo disponible.');
      return;
    }

    this.enviando.set(true);
    this.error.set(null);

    this.solicitudApi
      .crear({
        fecha_necesaria: esPermanente ? null : this.form.fechaNecesaria,
        motivo: this.form.motivo.trim() || null,
        departamento: this.form.departamento.trim() || null,
        notas_adicionales: this.form.notas.trim() || null,
        // El formulario recoge integrante y modalidad una sola vez y los
        // propaga a cada línea: bodega entrega línea por línea y un kit se
        // expande a varias, así que el dato tiene que viajar en cada una.
        articulos: articulos.map((a) => ({
          articulo_uuid: a.uuid,
          subcategoria_uuid: a.subcategoria_uuid,
          persona_uuid:
            this.integranteUuid() === this.PARA_MI ? null : this.integranteUuid(),
          tipo_asignacion: this.tipoAsignacion(),
        })),
      })
      .subscribe({
        next: (res) => {
          this.solicitudRef.set(res.referencia);
          this.paso.set('exito');
          this.seleccionados.set([]);
          this.enviando.set(false);
          // Refrescar catálogo: los ítems ya no están Disponibles.
          const agenciaUuid = this.auth.agenciaUuid();
          if (agenciaUuid) this.cargarCatalogo(agenciaUuid);
        },
        error: (err) => {
          this.enviando.set(false);
          const detail = err?.error?.detail as string | undefined;
          const code = err?.error?.code as string | undefined;
          if (
            code === 'ARTICULO_NO_DISPONIBLE' ||
            code === 'ARTICULO_RELACION_INVALIDA' ||
            err?.status === 409
          ) {
            this.error.set(
              detail ||
                'Uno o más equipos ya no están disponibles. Revisa tu selección e inténtalo de nuevo.'
            );
            this.paso.set('seleccion');
            const agenciaUuid = this.auth.agenciaUuid();
            if (agenciaUuid) this.cargarCatalogo(agenciaUuid);
            return;
          }
          this.error.set(detail || 'No fue posible crear la solicitud. Intenta de nuevo.');
        },
      });
  }

  irMovimientos(): void {
    this.router.navigateByUrl('/portal/movimientos');
  }

  irBodega(): void {
    this.router.navigateByUrl('/portal/bodega');
  }

  etiquetaSerie(art: Articulo): string {
    const serie = art.numero_serie?.trim();
    return serie || 'Sin serie';
  }

  subtituloArticulo(art: Articulo): string {
    const sub = this.subByUuid().get(art.subcategoria_uuid);
    if (!sub) return this.etiquetaSerie(art);
    const catNombre = this.catByUuid().get(sub.categoria_uuid);
    return catNombre ? `${catNombre} · ${sub.nombre}` : sub.nombre;
  }

  estadoArticulo(art: Articulo): { label: string; tipo: 'disponible' | 'asignado' | 'otro' } {
    const c = codigoDeEstado(art);
    if (c === 'disponibles') return { label: art.estado_nombre || 'Disponible', tipo: 'disponible' };
    if (c === 'en_uso') return { label: art.estado_nombre || 'Asignado', tipo: 'asignado' };
    if (c === 'en_mantencion') return { label: art.estado_nombre || 'Mantención', tipo: 'otro' };
    if (c === 'reservado') return { label: art.estado_nombre || 'Reservado', tipo: 'otro' };
    return { label: art.estado_nombre || 'No disponible', tipo: 'otro' };
  }

  puedeSeleccionar(art: Articulo): boolean {
    const catalogo = this.articulos();
    const kitIds = uuidsKitSolicitud(art, catalogo);
    if (kitIds.every((id) => this.seleccionados().includes(id))) return true;
    if (this.mensajeKitIncompleto(art)) return false;
    const idsSinEste = this.seleccionados().filter((id) => !kitIds.includes(id));
    return unidadesSeleccion(idsSinEste, catalogo) + 1 <= this.maxEquiposPorSolicitud();
  }

  private mensajeKitIncompleto(art: Articulo): string | null {
    const catalogo = this.articulos();
    const raiz = raizKit(art, catalogo);
    const kitIds = uuidsKitSolicitud(art, catalogo);
    for (const id of kitIds) {
      const miembro = catalogo.find((a) => a.uuid === id);
      if (!miembro || !esCodigoDisponible(codigoDeEstado(miembro)) || esChatarra(miembro.estado_nombre)) {
        const nombre = miembro?.nombre ?? id;
        return `No se puede solicitar «${raiz.nombre}»: «${nombre}» no está disponible.`;
      }
    }
    return null;
  }

  private cargarCatalogo(agenciaUuid: string): void {
    this.cargando.set(true);

    this.agenciaApi.listar().subscribe({
      next: (ags) => this.agenciaActual.set(ags.find((a) => a.uuid === agenciaUuid) ?? null),
      error: () => this.agenciaActual.set(null),
    });

    this.agenciaApi.obtenerConfig(agenciaUuid).subscribe({
      next: (cfg) => this.maxEquiposPorSolicitud.set(cfg.max_equipos_por_solicitud),
      error: () => this.maxEquiposPorSolicitud.set(3),
    });

    this.categoriaApi.listarCategorias({ agenciaUuid }).subscribe({
      next: (cats) => this.categorias.set(cats),
      error: () => this.categorias.set([]),
    });

    this.categoriaApi.listarSubcategorias({ agenciaUuid }).subscribe({
      next: (subs) => this.subcategorias.set(subs),
      error: () => this.subcategorias.set([]),
    });

    this.articuloApi.listar({ agenciaUuid }).subscribe({
      next: (items) => {
        this.articulos.set(articulosVisiblesEnPortal(items));
        this.cargando.set(false);
        this.aplicarArticuloDesdeQr();
      },
      error: () => {
        this.articulos.set([]);
        this.cargando.set(false);
        this.error.set('No fue posible cargar los equipos de tu agencia.');
      },
    });
  }

  /** Preselecciona el equipo del QR en el paso 1 y limpia el query param. */
  private aplicarArticuloDesdeQr(): void {
    const uuid = this.articuloQrPendiente;
    if (!uuid) return;

    const art = this.articulos().find((a) => a.uuid === uuid);
    this.articuloQrPendiente = null;

    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { articulo: null },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });

    if (!art) {
      this.error.set('El equipo del QR no está disponible en tu agencia.');
      return;
    }

    const resultado = this.agregarArticuloAlResumen(art);
    if (!resultado.ok) {
      this.error.set(resultado.mensaje);
      return;
    }
    this.paso.set('seleccion');
    this.error.set(null);
  }
}

function labelCategoriaRail(nombreReal: string): string {
  const trimmed = nombreReal.trim();
  if (trimmed === 'Stands' || trimmed === 'Stands publicitarios' || trimmed === 'Bodega') {
    return 'Bodega';
  }
  return trimmed;
}
