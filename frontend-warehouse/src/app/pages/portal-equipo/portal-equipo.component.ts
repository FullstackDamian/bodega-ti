import { DatePipe, NgTemplateOutlet } from '@angular/common';
import { Component, OnDestroy, OnInit, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import Swal from 'sweetalert2';

import { Articulo } from '../../core/models/articulo.model';
import { CuadrillaApi } from '../../core/models/cuadrilla.model';
import {
  ArticuloDelLiderApi,
  AsignacionApi,
  FichaEquipo,
  PersonaApi,
  fichaDeArticuloDelLider,
  fichaDeAsignacion,
} from '../../core/models/persona.model';
import { ArticuloApiService } from '../../core/services/articulo-api.service';
import { AuthSessionService } from '../../core/services/auth-session.service';
import { CuadrillaApiService } from '../../core/services/cuadrilla-api.service';
import { MobileShellService } from '../../core/services/mobile-shell.service';
import { PersonaApiService } from '../../core/services/persona-api.service';
import { SolicitudApiService } from '../../core/services/solicitud-api.service';
import { codigoDeEstado, esCodigoDisponible } from '../../core/utils/catalogo.utils';

/** Par etiqueta/valor de la ficha desplegada. */
export interface DatoArticulo {
  label: string;
  value: string;
}

interface FormIntegrante {
  nombre: string;
  rut: string;
  correo: string;
  cargo: string;
  cuadrillaUuid: string;
}

const FORM_VACIO: FormIntegrante = {
  nombre: '',
  rut: '',
  correo: '',
  cargo: '',
  cuadrillaUuid: '',
};

/**
 * «Mi equipo» — el líder gestiona las fichas de sus integrantes.
 *
 * Las cuadrillas las crea el admin y se las asigna; aquí solo se ven. Lo que el
 * líder administra son las personas, que es lo que después puede elegir al
 * solicitar un equipo.
 */
@Component({
  selector: 'app-portal-equipo',
  standalone: true,
  imports: [FormsModule, DatePipe, NgTemplateOutlet],
  templateUrl: './portal-equipo.component.html',
  styleUrl: './portal-equipo.component.scss',
})
export class PortalEquipoComponent implements OnInit, OnDestroy {
  private readonly personaApi = inject(PersonaApiService);
  private readonly cuadrillaApi = inject(CuadrillaApiService);
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly solicitudApi = inject(SolicitudApiService);
  private readonly mobileShell = inject(MobileShellService);
  private readonly router = inject(Router);
  readonly auth = inject(AuthSessionService);

  readonly cargando = signal(true);
  readonly cuadrillas = signal<CuadrillaApi[]>([]);
  readonly integrantes = signal<PersonaApi[]>([]);
  readonly error = signal<string | null>(null);
  readonly guardando = signal(false);

  constructor() {
    effect(() => {
      const puedeAlta = !this.sinCuadrilla();
      const seccion = this.vistaSeccion();
      const nBajas = this.bajas().length;
      this.mobileShell.setContext({
        sectionKey: 'equipo',
        viewTitle: seccion === 'bajas' ? 'Dados de baja' : 'Integrantes',
        sectionTitle: 'Mi equipo',
        items: [
          {
            id: 'integrantes',
            label: 'Integrantes',
            icon: 'usuarios',
            active: seccion === 'activos',
            run: () => this.setVistaSeccion('activos'),
          },
          {
            id: 'bajas',
            label: 'Dados de baja',
            icon: 'rechazadas',
            active: seccion === 'bajas',
            badge: nBajas > 0 ? nBajas : undefined,
            run: () => this.setVistaSeccion('bajas'),
          },
        ],
        fab:
          puedeAlta && seccion === 'activos'
            ? {
                ariaLabel: 'Nuevo integrante',
                run: () => this.abrirAlta(),
              }
            : null,
      });
    });
  }

  ngOnDestroy(): void {
    this.mobileShell.clearContextIfOwner('equipo');
  }

  logout(): void {
    this.auth.logoutAndRedirect(this.router);
  }

  /** Sección del rail: activos vs fichas dadas de baja. */
  readonly vistaSeccion = signal<'activos' | 'bajas'>('activos');
  /** Integrante abierto en el drawer de edición (para desvincular / reactivar). */
  readonly editandoPersona = signal<PersonaApi | null>(null);
  readonly drawerVisible = signal(false);
  readonly drawerOpen = signal(false);

  setVistaSeccion(v: 'activos' | 'bajas'): void {
    this.vistaSeccion.set(v);
    this.expandidaUuid.set(null);
    this.miFilaExpandida.set(false);
  }

  inicialesDe(nombre: string): string {
    const parts = nombre.trim().split(/\s+/).filter(Boolean);
    if (parts.length === 0) return '?';
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }

  /**
   * Fila desplegada. Solo una a la vez: el detalle de un equipo es alto y con
   * varias abiertas la tabla deja de leerse como tabla.
   */
  readonly expandidaUuid = signal<string | null>(null);
  /**
   * Caché por integrante. Se conserva al cerrar la fila para que abrir y cerrar
   * no dispare una petición cada vez; se vacía al recargar la lista.
   */
  readonly asignacionesPorPersona = signal<Record<string, AsignacionApi[]>>({});
  readonly cargandoAsignaciones = signal<string | null>(null);
  readonly errorAsignaciones = signal<Record<string, string>>({});

  // ----- Renovación -----
  /** Asignación que se está renovando; null = modal cerrado. */
  readonly renovando = signal<FichaEquipo | null>(null);
  readonly articulosDisponibles = signal<Articulo[]>([]);
  readonly cargandoDisponibles = signal(false);
  readonly enviandoRenovacion = signal(false);
  readonly errorRenovacion = signal<string | null>(null);
  formRenovacion: {
    articuloUuid: string;
    destino: 'devolver' | 'reasignar';
    receptoraUuid: string;
    fechaNecesaria: string;
  } = { articuloUuid: '', destino: 'devolver', receptoraUuid: '', fechaNecesaria: '' };

  // ----- Equipos del propio líder -----
  /**
   * Lo que el líder tiene en la mano: lo que pidió para sí y lo que le volvió
   * al desvincular a alguien o al rechazarse un traspaso.
   *
   * Va en la cabecera de la misma tabla y no en otra pantalla porque es el
   * escalón intermedio de la custodia —bodega → líder → integrante— y hasta
   * ahora era el único invisible: los equipos parecían desaparecer entre una
   * mano y otra.
   */
  readonly misArticulos = signal<ArticuloDelLiderApi[]>([]);
  readonly misArticulosCargando = signal(false);
  /** La cabecera se despliega con su propio ojo, igual que cada integrante. */
  readonly miFilaExpandida = signal(false);

  // ----- Desvinculación -----
  /** Integrante que se está desvinculando; null = modal cerrado. */
  readonly desvinculando = signal<PersonaApi | null>(null);
  readonly enviandoDesvinculacion = signal(false);
  readonly errorDesvinculacion = signal<string | null>(null);
  formDesvinculacion: {
    destino: 'devolver' | 'reasignar';
    receptoraUuid: string;
  } = { destino: 'devolver', receptoraUuid: '' };

  readonly modalAbierto = signal(false);
  /** uuid del integrante en edición; null = alta nueva. */
  readonly editandoUuid = signal<string | null>(null);
  form: FormIntegrante = { ...FORM_VACIO };
  private drawerCloseTimer: ReturnType<typeof setTimeout> | null = null;

  private abrirDrawer(): void {
    if (this.drawerCloseTimer) {
      clearTimeout(this.drawerCloseTimer);
      this.drawerCloseTimer = null;
    }
    this.drawerVisible.set(true);
    this.modalAbierto.set(true);
    requestAnimationFrame(() => {
      requestAnimationFrame(() => this.drawerOpen.set(true));
    });
  }

  /** Sin cuadrilla no hay dónde meter gente: el admin debe asignarla primero. */
  readonly sinCuadrilla = computed(
    () => !this.cargando() && this.cuadrillas().length === 0,
  );

  readonly totalConEquipos = computed(
    () => this.integrantes().filter((p) => p.asignaciones_activas > 0).length,
  );

  /**
   * Fichas dadas de baja. Van en su propia sección, plegada por defecto: se
   * consultan poco, pero tienen que ser alcanzables. Sin esto, el error de RUT
   * repetido —«búscala entre las inactivas y reactívala»— mandaba a un sitio
   * que no existía, y con el RUT ocupado tampoco se podía crear otra ficha.
   */
  readonly bajas = signal<PersonaApi[]>([]);

  ngOnInit(): void {
    this.cargar();
  }

  cargar(): void {
    this.cargando.set(true);
    this.cargarMisArticulos();
    // La caché queda obsoleta en cuanto la lista cambia (alta, baja, edición).
    this.asignacionesPorPersona.set({});
    this.errorAsignaciones.set({});
    this.expandidaUuid.set(null);
    this.cuadrillaApi.listar().subscribe({
      next: (lista) => {
        this.cuadrillas.set(lista);
        // Se piden TODAS y se reparten aquí: una sola petición, y las bajas
        // quedan en su propia lista en vez de mezclarse con quien sí trabaja.
        this.personaApi.listar({ incluirInactivas: true }).subscribe({
          next: (personas) => {
            this.integrantes.set(personas.filter((p) => p.activo));
            this.bajas.set(personas.filter((p) => !p.activo));
            this.cargando.set(false);
          },
          error: () => {
            this.integrantes.set([]);
            this.bajas.set([]);
            this.cargando.set(false);
          },
        });
      },
      error: () => {
        this.cuadrillas.set([]);
        this.cargando.set(false);
      },
    });
  }

  private cargarMisArticulos(): void {
    this.misArticulosCargando.set(true);
    this.personaApi.listarMisArticulos().subscribe({
      next: (lista) => {
        this.misArticulos.set(lista);
        this.misArticulosCargando.set(false);
      },
      error: () => {
        this.misArticulos.set([]);
        this.misArticulosCargando.set(false);
      },
    });
  }

  toggleMiFila(event?: Event): void {
    event?.stopPropagation();
    this.miFilaExpandida.update((abierta) => !abierta);
  }

  /** Fichas del líder, en el mismo formato que las de un integrante. */
  misFichas(): FichaEquipo[] {
    return this.misArticulos().map(fichaDeArticuloDelLider);
  }

  /** Fichas de un integrante, en el mismo formato que las del líder. */
  fichasDe(uuid: string): FichaEquipo[] {
    return this.asignacionesDe(uuid).map(fichaDeAsignacion);
  }

  // ---------------------------------------------------------------------
  // Detalle desplegable: qué artículos tiene cada integrante
  // ---------------------------------------------------------------------

  estaExpandida(uuid: string): boolean {
    return this.expandidaUuid() === uuid;
  }

  /**
   * Abre o cierra la ficha de artículos del integrante.
   *
   * Solo pide al servidor la primera vez. Si el integrante no tiene nada, no
   * hay nada que revelar y no se abre: la columna ya muestra un guion.
   */
  toggleDetalle(p: PersonaApi, event?: Event): void {
    event?.stopPropagation();
    if (this.expandidaUuid() === p.uuid) {
      this.expandidaUuid.set(null);
      return;
    }
    this.expandidaUuid.set(p.uuid);
    if (this.asignacionesPorPersona()[p.uuid]) return;
    this.cargarAsignaciones(p);
  }

  private cargarAsignaciones(p: PersonaApi): void {
    this.cargandoAsignaciones.set(p.uuid);
    this.errorAsignaciones.update((m) => {
      const { [p.uuid]: _descartado, ...resto } = m;
      return resto;
    });
    this.personaApi.listarAsignaciones(p.uuid).subscribe({
      next: (lista) => {
        this.asignacionesPorPersona.update((m) => ({ ...m, [p.uuid]: lista }));
        this.cargandoAsignaciones.set(null);
      },
      error: (err) => {
        this.cargandoAsignaciones.set(null);
        this.errorAsignaciones.update((m) => ({
          ...m,
          [p.uuid]:
            (err?.error?.detail as string) ??
            'No se pudieron cargar los artículos de este integrante.',
        }));
      },
    });
  }

  asignacionesDe(uuid: string): AsignacionApi[] {
    return this.asignacionesPorPersona()[uuid] ?? [];
  }

  errorDe(uuid: string): string | null {
    return this.errorAsignaciones()[uuid] ?? null;
  }

  /** `anio` es una columna date: al líder solo le interesa el año. */
  anioArticulo(a: FichaEquipo): string | null {
    const iso = a.articulo_anio;
    if (!iso) return null;
    return /^(\d{4})/.exec(iso)?.[1] ?? null;
  }

  /**
   * Ficha del equipo. Se omiten los campos vacíos en vez de pintarlos con un
   * guion: una rejilla llena de huecos hace más difícil ver lo que sí hay.
   */
  datosArticulo(a: FichaEquipo): DatoArticulo[] {
    const anio = this.anioArticulo(a);
    const candidatos: DatoArticulo[] = [
      { label: 'N.º de serie', value: a.articulo_numero_serie ?? '' },
      { label: 'Marca', value: a.articulo_marca ?? '' },
      { label: 'Modelo', value: a.articulo_modelo ?? '' },
      { label: 'Año', value: anio ?? '' },
      { label: 'Color', value: a.articulo_color ?? '' },
      {
        label: 'Categoría',
        value: [a.categoria_nombre, a.subcategoria_nombre]
          .filter((x): x is string => !!x && x.trim().length > 0)
          .join(' › '),
      },
    ];
    return candidatos.filter((d) => d.value.trim().length > 0);
  }

  /** Especificaciones (jsonb del artículo): clave técnica → valor. */
  especificaciones(a: FichaEquipo): DatoArticulo[] {
    return Object.entries(a.articulo_especificacion ?? {})
      .filter(([, v]) => typeof v === 'string' && v.trim().length > 0)
      .map(([k, v]) => ({ label: this.etiquetaSpec(k), value: v }));
  }

  private etiquetaSpec(clave: string): string {
    const limpia = clave.replace(/_/g, ' ').trim();
    return limpia.charAt(0).toUpperCase() + limpia.slice(1);
  }

  esPermanente(a: FichaEquipo): boolean {
    return a.tipo_asignacion === 'permanente';
  }

  etiquetaModalidad(a: FichaEquipo): string {
    return this.esPermanente(a) ? 'Asignación permanente' : 'Préstamo por tiempo';
  }

  /**
   * Hasta cuándo lo tiene. Una permanente no vence: decirlo explícitamente
   * evita que un hueco se lea como un dato que falta.
   */
  vigenciaArticulo(a: FichaEquipo): string | null {
    if (this.esPermanente(a)) return null;
    return a.fecha_devolucion_efectiva ?? null;
  }

  // ---------------------------------------------------------------------
  // Renovación: cambiar el equipo de un integrante por otro
  // ---------------------------------------------------------------------

  /**
   * Se renueva un equipo concreto, no una persona: por eso el botón vive en la
   * ficha del artículo y no en la fila. Si Ana tiene tres equipos, un botón en
   * la fila obligaría a preguntar «¿cuál?» justo después del clic, y el ojo ya
   * contestó esa pregunta.
   *
   * No se ofrece sobre accesorios de kit: se renuevan con el equipo principal,
   * igual que se aprueban y se devuelven con él.
   */
  /** Renueva un equipo, lo tenga un integrante o el propio líder.
   *
   *  Recibe la FICHA y no la custodia: un equipo en manos del líder no tiene
   *  ninguna, y exigirla dejaba su ficha sin botón. Lo que las dos comparten es
   *  la línea, que es lo que se manda al renovar. */
  abrirRenovacion(a: FichaEquipo): void {
    this.renovando.set(a);
    this.errorRenovacion.set(null);
    this.formRenovacion = {
      articuloUuid: '',
      destino: 'devolver',
      receptoraUuid: '',
      fechaNecesaria: '',
    };
    this.cargarDisponibles();
  }

  cerrarRenovacion(): void {
    this.renovando.set(null);
    this.errorRenovacion.set(null);
  }

  private cargarDisponibles(): void {
    const agenciaUuid = this.auth.agenciaUuid();
    if (!agenciaUuid) return;
    this.cargandoDisponibles.set(true);
    this.articuloApi.listar({ agenciaUuid }).subscribe({
      next: (lista) => {
        // Solo lo que bodega puede entregar hoy. Ofrecer un equipo prestado o
        // en mantención llevaría al líder a un rechazo seguro.
        this.articulosDisponibles.set(
          lista.filter((art) => esCodigoDisponible(codigoDeEstado(art))),
        );
        this.cargandoDisponibles.set(false);
      },
      error: () => {
        this.articulosDisponibles.set([]);
        this.cargandoDisponibles.set(false);
      },
    });
  }

  /** Otros integrantes activos: candidatos a quedarse el equipo viejo.
   *
   *  Se excluye a quien lo tiene ahora, para no ofrecer «pasárselo a sí
   *  mismo». Si el equipo está en manos del LÍDER no hay a quién excluir:
   *  todos los integrantes son destino válido. */
  candidatosReasignacion(): PersonaApi[] {
    const actual = this.renovando()?.asignacion?.persona_uuid;
    return this.integrantes().filter((p) => p.activo && p.uuid !== actual);
  }

  /**
   * La modalidad no se elige: se hereda de lo que se renueva. Si Ana tenía el
   * equipo en asignación permanente, su reemplazo también lo es. Preguntarlo
   * sería ofrecer cambiar dos cosas a la vez sin motivo.
   */
  esRenovacionPermanente(): boolean {
    return this.renovando()?.tipo_asignacion === 'permanente';
  }

  enviarRenovacion(): void {
    const ficha = this.renovando();
    if (!ficha) return;

    if (!this.formRenovacion.articuloUuid) {
      this.errorRenovacion.set('Elige el equipo que lo reemplaza.');
      return;
    }
    const reasigna = this.formRenovacion.destino === 'reasignar';
    if (reasigna && !this.formRenovacion.receptoraUuid) {
      this.errorRenovacion.set('Elige a quién le pasas el equipo actual.');
      return;
    }
    const permanente = this.esRenovacionPermanente();
    if (!permanente && !this.formRenovacion.fechaNecesaria) {
      this.errorRenovacion.set('Indica hasta cuándo necesitas el equipo nuevo.');
      return;
    }

    this.enviandoRenovacion.set(true);
    this.errorRenovacion.set(null);

    this.solicitudApi
      .crear({
        // Null en permanentes: no tienen «hasta cuándo».
        fecha_necesaria: permanente ? null : this.formRenovacion.fechaNecesaria,
        motivo: `Renovación del equipo ${ficha.articulo_codigo ?? ''}`.trim(),
        articulos: [
          {
            articulo_uuid: this.formRenovacion.articuloUuid,
            // El reemplazo es para quien tenía el equipo que se renueva.
            persona_uuid: ficha.asignacion?.persona_uuid ?? null,
            tipo_asignacion: permanente ? 'permanente' : 'por_tiempo',
            // La LÍNEA, no la custodia. `clave` es el uuid de la línea en las
            // fichas del líder, y el de la custodia en las de un integrante,
            // así que se toma del sitio correcto en cada caso.
            reemplaza_linea_uuid:
              ficha.asignacion?.solicitud_detalle_uuid ?? ficha.clave,
            destino_equipo_reemplazado: this.formRenovacion.destino,
            reasignar_a_persona_uuid: reasigna
              ? this.formRenovacion.receptoraUuid
              : null,
          },
        ],
      })
      .subscribe({
        next: (sol) => {
          this.enviandoRenovacion.set(false);
          this.cerrarRenovacion();
          this.cargar();
          void Swal.fire({
            icon: 'success',
            title: 'Renovación solicitada',
            html:
              `Bodega tiene que evaluarla. Referencia <strong>${sol.referencia}</strong>.` +
              '<br><br>Cuando te entreguen el equipo nuevo, el actual ' +
              (this.formRenovacion.destino === 'devolver'
                ? 'pasa a devolución: tendrás que llevarlo a bodega.'
                : 'queda a nombre del integrante que elegiste.'),
            confirmButtonText: 'Entendido',
          });
        },
        error: (err) => {
          this.enviandoRenovacion.set(false);
          this.errorRenovacion.set(
            (err?.error?.detail as string) ??
              'No se pudo levantar la renovación. Inténtalo de nuevo.',
          );
        },
      });
  }

  nombreCuadrilla(uuid: string): string {
    return this.cuadrillas().find((c) => c.uuid === uuid)?.nombre ?? '—';
  }

  abrirAlta(): void {
    this.editandoUuid.set(null);
    this.editandoPersona.set(null);
    this.form = { ...FORM_VACIO, cuadrillaUuid: this.cuadrillas()[0]?.uuid ?? '' };
    this.error.set(null);
    this.abrirDrawer();
  }

  abrirEdicion(p: PersonaApi): void {
    this.editandoUuid.set(p.uuid);
    this.editandoPersona.set(p);
    this.form = {
      nombre: p.nombre,
      rut: p.rut ?? '',
      correo: p.correo ?? '',
      cargo: p.cargo ?? '',
      cuadrillaUuid: p.cuadrilla_uuid,
    };
    this.error.set(null);
    this.abrirDrawer();
  }

  cerrarModal(): void {
    this.drawerOpen.set(false);
    this.error.set(null);
    this.drawerCloseTimer = setTimeout(() => {
      this.drawerVisible.set(false);
      this.modalAbierto.set(false);
      this.editandoPersona.set(null);
      this.drawerCloseTimer = null;
    }, 380);
  }

  /** Cierra el drawer de ficha y abre el flujo de desvinculación. */
  desvincularDesdeDrawer(): void {
    const p = this.editandoPersona();
    if (!p) return;
    this.cerrarModal();
    setTimeout(() => this.desvincular(p), 400);
  }

  /** Cierra el drawer y reactiva una ficha dada de baja. */
  reactivarDesdeDrawer(): void {
    const p = this.editandoPersona();
    if (!p) return;
    this.cerrarModal();
    setTimeout(() => this.reactivar(p), 400);
  }

  guardar(): void {
    const nombre = this.form.nombre.trim();
    if (!nombre) {
      this.error.set('El nombre es obligatorio.');
      return;
    }
    if (!this.form.cuadrillaUuid) {
      this.error.set('Selecciona un equipo.');
      return;
    }

    this.guardando.set(true);
    this.error.set(null);
    const payload = {
      cuadrilla_uuid: this.form.cuadrillaUuid,
      nombre,
      rut: this.form.rut.trim() || null,
      correo: this.form.correo.trim() || null,
      cargo: this.form.cargo.trim() || null,
    };

    const uuid = this.editandoUuid();
    const peticion = uuid
      ? this.personaApi.actualizar(uuid, payload)
      : this.personaApi.crear(payload);

    peticion.subscribe({
      next: () => {
        this.guardando.set(false);
        this.cerrarModal();
        this.cargar();
      },
      error: (err) => {
        this.guardando.set(false);
        this.error.set(
          (err?.error?.detail as string) ??
            'No se pudo guardar el integrante. Inténtalo de nuevo.',
        );
      },
    });
  }

  /**
   * Desvincula al integrante del equipo.
   *
   * Sustituye al antiguo «Dar de baja», que era un callejón sin salida: si la
   * persona tenía equipos avisaba y no ofrecía forma de resolverlo. Ahora los
   * equipos vuelven a manos del líder en la misma operación.
   *
   * El backend rechaza la desvinculación si hay equipos EN CAMINO (solicitudes
   * pendientes o aprobadas). Eso no se puede resolver desde aquí, así que el
   * mensaje del 409 se muestra tal cual: nombra las solicitudes concretas.
   */
  /**
   * Desvincula al integrante del equipo.
   *
   * Sustituye al antiguo «Dar de baja», que era un callejón sin salida: si la
   * persona tenía equipos avisaba y no ofrecía forma de resolverlo.
   *
   * Si tiene equipos, el destino se pregunta AQUÍ y no después. Un equipo que
   * queda «en el aire» a nombre del líder es un equipo que nadie tiene que
   * decidir dónde va nunca, y así es como se pierden.
   */
  desvincular(p: PersonaApi): void {
    if (p.asignaciones_activas > 0) {
      this.abrirDesvinculacion(p);
      return;
    }
    void this.confirmarSinEquipos(p);
  }

  private async confirmarSinEquipos(p: PersonaApi): Promise<void> {
    const r = await Swal.fire({
      icon: 'warning',
      title: `¿Desvincular a ${p.nombre}?`,
      text: 'Su ficha queda de baja, con todo su historial. No tiene equipos que resolver.',
      showCancelButton: true,
      confirmButtonText: 'Desvincular',
      cancelButtonText: 'Cancelar',
    });
    if (!r.isConfirmed) return;
    this.enviarDesvinculacion(p, {});
  }

  abrirDesvinculacion(p: PersonaApi): void {
    this.desvinculando.set(p);
    this.errorDesvinculacion.set(null);
    this.formDesvinculacion = { destino: 'devolver', receptoraUuid: '' };
    // Se muestran sus equipos para que el líder decida viéndolos, no de memoria.
    if (!this.asignacionesPorPersona()[p.uuid]) this.cargarAsignaciones(p);
  }

  cerrarDesvinculacion(): void {
    this.desvinculando.set(null);
    this.errorDesvinculacion.set(null);
  }

  /** Otros integrantes activos: candidatos a recibir sus equipos. */
  candidatosDesvinculacion(): PersonaApi[] {
    const actual = this.desvinculando()?.uuid;
    return this.integrantes().filter((x) => x.activo && x.uuid !== actual);
  }

  confirmarDesvinculacion(): void {
    const p = this.desvinculando();
    if (!p) return;
    const reasigna = this.formDesvinculacion.destino === 'reasignar';
    if (reasigna && !this.formDesvinculacion.receptoraUuid) {
      this.errorDesvinculacion.set('Elige a quién le pasas los equipos.');
      return;
    }
    this.enviarDesvinculacion(p, {
      destino_equipos: this.formDesvinculacion.destino,
      persona_receptora_uuid: reasigna
        ? this.formDesvinculacion.receptoraUuid
        : null,
    });
  }

  private enviarDesvinculacion(
    p: PersonaApi,
    payload: {
      destino_equipos?: 'devolver' | 'reasignar' | null;
      persona_receptora_uuid?: string | null;
    },
  ): void {
    this.enviandoDesvinculacion.set(true);
    this.errorDesvinculacion.set(null);
    this.personaApi.desvincular(p.uuid, payload).subscribe({
      next: (resp) => {
        this.enviandoDesvinculacion.set(false);
        this.cerrarDesvinculacion();
        this.cargar();
        void Swal.fire({
          icon: 'success',
          title: 'Integrante desvinculado',
          text: resp.detail,
          confirmButtonText: 'Entendido',
        });
      },
      error: (err) => {
        this.enviandoDesvinculacion.set(false);
        const detalle =
          (err?.error?.detail as string) ?? 'No se pudo desvincular. Inténtalo de nuevo.';
        if (this.desvinculando()) {
          this.errorDesvinculacion.set(detalle);
        } else {
          void Swal.fire({
            icon: 'error',
            title: 'No se pudo desvincular',
            text: detalle,
            confirmButtonText: 'Entendido',
          });
        }
      },
    });
  }

  async desactivar(p: PersonaApi): Promise<void> {
    // El backend rechaza la baja si tiene equipos, pero avisarlo antes evita
    // que el líder descubra el bloqueo después de confirmar.
    if (p.asignaciones_activas > 0) {
      await Swal.fire({
        icon: 'info',
        title: 'Tiene equipos en su poder',
        text: `${p.nombre} todavía tiene ${p.asignaciones_activas} equipo(s). Resuélvelos antes de darle de baja.`,
        confirmButtonText: 'Entendido',
      });
      return;
    }

    const r = await Swal.fire({
      icon: 'warning',
      title: `¿Dar de baja a ${p.nombre}?`,
      text: 'Su ficha se conserva junto con el historial de equipos que tuvo.',
      showCancelButton: true,
      confirmButtonText: 'Dar de baja',
      cancelButtonText: 'Cancelar',
    });
    if (!r.isConfirmed) return;

    this.personaApi.desactivar(p.uuid).subscribe({
      next: () => this.cargar(),
      error: (err) =>
        Swal.fire({
          icon: 'error',
          title: 'No se pudo dar de baja',
          text: (err?.error?.detail as string) ?? 'Inténtalo de nuevo.',
        }),
    });
  }

  /**
   * Devolver a alguien de su baja. Puede fallar con 409 si su cuadrilla se
   * archivó o su líder se apagó mientras estaba fuera: volvería a un sitio que
   * nadie puede gestionar. Antes esto se tragaba el error y la fila
   * simplemente no cambiaba, sin decir por qué.
   */
  reactivar(p: PersonaApi): void {
    this.personaApi.reactivar(p.uuid).subscribe({
      next: () => {
        void Swal.fire({
          toast: true,
          icon: 'success',
          title: `${p.nombre} vuelve al equipo.`,
          position: 'top-end',
          timer: 2600,
          showConfirmButton: false,
          timerProgressBar: true,
        });
        this.cargar();
      },
      error: (err) =>
        Swal.fire({
          icon: 'error',
          title: 'No se pudo reactivar',
          text: (err?.error?.detail as string) ?? 'Inténtalo de nuevo.',
        }),
    });
  }
}

