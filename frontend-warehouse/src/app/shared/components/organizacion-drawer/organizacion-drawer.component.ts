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
import { finalize } from 'rxjs';
import { CuadrillaApi } from '../../../core/models/cuadrilla.model';
import { LiderApi } from '../../../core/models/lider.model';
import { CuadrillaApiService } from '../../../core/services/cuadrilla-api.service';
import { LiderApiService } from '../../../core/services/lider-api.service';
import { UiSelectComponent } from '../ui-select/ui-select.component';
import { UiSelectOption } from '../ui-select/ui-select.model';

/** Qué se está dando de alta. En edición el tipo lo fija la entidad recibida. */
export type OrganizacionDrawerTipo = 'lider' | 'cuadrilla';

/**
 * Lo mínimo que el cajón necesita de un usuario para ofrecerlo en el selector.
 * No se pide `UsuarioApi` entero para que la pantalla pueda pasarle sus propias
 * filas sin convertirlas ni castearlas.
 */
export interface CandidatoALider {
  uuid: string;
  nombre: string;
  correo: string;
  /** Hace falta para no ofrecerle equipos de otra agencia: el backend los
   *  rechaza —un equipo no cambia de agencia— y el error llega después de
   *  rellenar el formulario entero. */
  agencia_uuid: string | null;
}

const DRAWER_MS = 380;

/**
 * Alta y edición de la estructura organizativa: quién es líder y qué
 * cuadrillas dirige.
 *
 * Solo el admin llega aquí. El bodeguero puede leer la sección —necesita saber
 * a quién le presta— pero no organiza: la composición de un equipo no es una
 * decisión de bodega.
 *
 * Habilitar un líder crea **también su primera cuadrilla**, en una sola
 * transacción del backend. Un líder sin cuadrilla no puede hacer nada, y
 * crearla es acción de admin, así que él solo no podría salir de ese estado.
 */
@Component({
  selector: 'app-organizacion-drawer',
  standalone: true,
  imports: [FormsModule, UiSelectComponent],
  templateUrl: './organizacion-drawer.component.html',
  styleUrl: './organizacion-drawer.component.scss',
})
export class OrganizacionDrawerComponent implements OnChanges, OnDestroy {
  private readonly liderApi = inject(LiderApiService);
  private readonly cuadrillaApi = inject(CuadrillaApiService);

  @Input({ transform: booleanAttribute }) open = false;
  @Input() tipoCreacion: OrganizacionDrawerTipo = 'cuadrilla';
  /** Solo en edición de cuadrilla. Los líderes no se editan, se habilitan. */
  @Input() cuadrilla: CuadrillaApi | null = null;
  /** Para el selector de «crear cuadrilla»: solo activos. */
  @Input() lideres: LiderApi[] = [];
  /** Para asignarle una que ya existe en vez de inventar otra. */
  @Input() cuadrillas: CuadrillaApi[] = [];
  /**
   * Reactivar a un líder que volvió sin ninguna cuadrilla. Tiene que recibir
   * una para poder trabajar, y lo normal es trasladarle una existente: crear
   * otra sería un equipo fantasma con los mismos integrantes.
   */
  @Input() liderAReactivar: LiderApi | null = null;
  /** Candidatos a líder: team_leader que todavía no lo son. */
  @Input() candidatos: CandidatoALider[] = [];
  @Output() closed = new EventEmitter<void>();
  @Output() liderCreado = new EventEmitter<LiderApi>();
  @Output() cuadrillaCreada = new EventEmitter<CuadrillaApi>();
  @Output() cuadrillaActualizada = new EventEmitter<CuadrillaApi>();

  drawerVisible = false;
  drawerOpen = false;
  private closing = false;
  private closeTimer: ReturnType<typeof setTimeout> | null = null;

  guardando = false;
  error: string | null = null;

  tipo: OrganizacionDrawerTipo = 'cuadrilla';

  formLider = { usuario_uuid: '', cuadrilla_nombre: '', cuadrilla_uuid: '' };
  /**
   * Cómo se le da la cuadrilla al líder nuevo. Por defecto «existente»: lo
   * normal es entrar a dirigir un equipo que ya funciona, y crear una copia
   * duplicaría a sus integrantes en la base.
   */
  origenCuadrilla: 'existente' | 'nueva' = 'existente';

  readonly origenOptions: UiSelectOption[] = [
    { value: 'existente', label: 'Asignarle un equipo que ya existe' },
    { value: 'nueva', label: 'Crearle un equipo nuevo' },
  ];
  formCuadrilla = { lider_uuid: '', nombre: '' };
  // `UiSelectOption.value` es string, así que el booleano viaja como texto y
  // se convierte al guardar. Un checkbox no serviría: «archivada» necesita
  // nombre propio en pantalla, no una casilla sin etiqueta.
  estadoCuadrilla: 'activa' | 'archivada' = 'activa';

  get tieneGente(): boolean {
    return (this.cuadrilla?.cantidad_integrantes ?? 0) > 0;
  }

  /**
   * «Archivada» desaparece de las opciones cuando la cuadrilla tiene gente: el
   * backend lo rechaza con 409, así que ofrecerlo sería enseñar una salida que
   * no existe. Archivada significa vacía.
   */
  get estadoOptions(): UiSelectOption[] {
    const opts: UiSelectOption[] = [{ value: 'activa', label: 'Activo' }];
    if (!this.tieneGente) opts.push({ value: 'archivada', label: 'Archivado' });
    return opts;
  }

  get esEdicion(): boolean {
    return !!this.cuadrilla;
  }

  get esReactivacion(): boolean {
    return !!this.liderAReactivar;
  }

  get nombreAReactivar(): string {
    return this.liderAReactivar?.usuario_nombre ?? 'este líder';
  }

  get hayCandidatos(): boolean {
    return this.candidatos.length > 0;
  }

  get hayLideresActivos(): boolean {
    return this.lideres.length > 0;
  }

  /** Los dos callejones del cajón: se explica por qué no se puede seguir y no
   *  se pinta ni un campo. El botón de guardar seguía pulsable y devolvía un
   *  error de validación sobre un formulario que el usuario nunca vio. */
  get sinSalida(): boolean {
    if (this.esEdicion || this.esReactivacion) return false;
    if (this.tipo === 'lider') return !this.hayCandidatos;
    return !this.hayLideresActivos;
  }

  get candidatoOptions(): UiSelectOption[] {
    return this.candidatos.map((u) => ({
      value: u.uuid,
      label: u.correo ? `${u.nombre} · ${u.correo}` : u.nombre,
    }));
  }

  /**
   * Cuadrillas que se le pueden asignar al líder nuevo. Solo activas: una
   * archivada el backend la rechaza. Se muestra su líder actual y cuánta gente
   * lleva, porque asignarla se la quita a otro.
   */
  /** La agencia de quien va a dirigir: el candidato elegido, o el líder que
   *  se está reactivando. Null mientras no haya ninguno de los dos. */
  private get agenciaDestino(): string | null {
    if (this.liderAReactivar) return this.liderAReactivar.agencia_uuid ?? null;
    const elegido = this.candidatos.find((c) => c.uuid === this.formLider.usuario_uuid);
    return elegido?.agencia_uuid ?? null;
  }

  /** Equipos que este líder puede recibir de verdad.
   *
   * Se filtra por agencia además de por estado. Un equipo no cambia de
   * agencia —la suya se deriva de su líder—, así que ofrecer los de otra era
   * enseñar una opción que el backend rechaza con un 409 al guardar. Mientras
   * no haya destinatario elegido no se ofrece ninguno, para no listar primero
   * todos y encogerlos después. */
  get cuadrillasAsignables(): CuadrillaApi[] {
    const agencia = this.agenciaDestino;
    if (!agencia) return [];
    return this.cuadrillas.filter((c) => c.activa && c.agencia_uuid === agencia);
  }

  get cuadrillaOptions(): UiSelectOption[] {
    return this.cuadrillasAsignables.map((c) => ({
      value: c.uuid,
      label: c.nombre,
      subtitle:
        `${c.cantidad_integrantes} integrante(s)` +
        (c.lider_nombre ? ` · hoy lo dirige ${c.lider_nombre}` : ''),
    }));
  }

  /**
   * Aviso, no bloqueo: quitarle a alguien su única cuadrilla lo deja sin
   * equipo, y eso no rompe nada —no tiene a nadie a cargo— pero conviene
   * saberlo antes. Bloquearlo haría imposible el relevo, que es el caso más
   * frecuente: el saliente siempre tiene una sola.
   */
  get avisoDejaSinCuadrilla(): string | null {
    if (this.origenCuadrilla !== 'existente' || !this.formLider.cuadrilla_uuid) {
      return null;
    }
    const elegida = this.cuadrillas.find((c) => c.uuid === this.formLider.cuadrilla_uuid);
    if (!elegida) return null;
    const duenio = this.lideres.find((l) => l.uuid === elegida.lider_uuid);
    if (!duenio || duenio.cantidad_cuadrillas_activas > 1) return null;
    return (
      `«${elegida.nombre}» es la única de ${duenio.usuario_nombre ?? 'su líder'}. ` +
      'Si se la asignas se queda sin equipo — normal si te lo llevas de relevo.'
    );
  }

  get liderOptions(): UiSelectOption[] {
    return this.lideres.map((l) => ({
      value: l.uuid,
      label: l.usuario_nombre ?? l.usuario_correo ?? l.uuid,
    }));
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
      if (this.liderAReactivar) {
        this.tipo = 'lider';
        this.formLider = {
          usuario_uuid: this.liderAReactivar.usuario_uuid,
          cuadrilla_nombre: '',
          cuadrilla_uuid: '',
        };
        this.origenCuadrilla = this.cuadrillasAsignables.length ? 'existente' : 'nueva';
      } else if (this.cuadrilla) {
        this.tipo = 'cuadrilla';
        this.formCuadrilla = {
          lider_uuid: this.cuadrilla.lider_uuid,
          nombre: this.cuadrilla.nombre,
        };
        this.estadoCuadrilla = this.cuadrilla.activa ? 'activa' : 'archivada';
      } else {
        this.tipo = this.tipoCreacion;
        this.formLider = { usuario_uuid: '', cuadrilla_nombre: '', cuadrilla_uuid: '' };
        this.formCuadrilla = { lider_uuid: '', nombre: '' };
        this.estadoCuadrilla = 'activa';
        // Sin cuadrillas que asignar, la única vía posible es crear una.
        this.origenCuadrilla = this.cuadrillasAsignables.length ? 'existente' : 'nueva';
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

  onOrigenChange(valor: string): void {
    this.origenCuadrilla = valor === 'nueva' ? 'nueva' : 'existente';
    this.error = null;
  }

  onTipoChange(valor: string): void {
    this.tipo = valor === 'lider' ? 'lider' : 'cuadrilla';
    this.error = null;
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

    if (this.esEdicion) {
      this.guardarCuadrillaEdicion();
      return;
    }
    if (this.tipo === 'lider') {
      this.habilitarLider();
      return;
    }
    this.crearCuadrilla();
  }

  private habilitarLider(): void {
    const usuarioUuid = this.formLider.usuario_uuid;
    if (!usuarioUuid) {
      this.error = 'Elige a quién quieres habilitar como líder.';
      return;
    }

    // El backend también lo exige; comprobarlo aquí evita un viaje y deja el
    // mensaje junto al campo en vez de en la cabecera.
    const nueva = this.origenCuadrilla === 'nueva';
    const nombre = this.formLider.cuadrilla_nombre.trim();
    if (nueva && !nombre) {
      this.error =
        'Escribe el nombre de su primer equipo. Un líder sin equipo no puede hacer nada.';
      return;
    }
    if (!nueva && !this.formLider.cuadrilla_uuid) {
      this.error = 'Elige qué equipo va a dirigir.';
      return;
    }

    this.guardando = true;
    this.liderApi
      .crear(
        nueva
          ? { usuario_uuid: usuarioUuid, cuadrilla_nombre: nombre }
          : { usuario_uuid: usuarioUuid, cuadrilla_uuid: this.formLider.cuadrilla_uuid },
      )
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (creado) => {
          this.liderCreado.emit(creado);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private crearCuadrilla(): void {
    const liderUuid = this.formCuadrilla.lider_uuid;
    const nombre = this.formCuadrilla.nombre.trim();
    if (!liderUuid || !nombre) {
      this.error = 'El líder y el nombre son obligatorios.';
      return;
    }

    this.guardando = true;
    this.cuadrillaApi
      .crear({ lider_uuid: liderUuid, nombre })
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (creada) => {
          this.cuadrillaCreada.emit(creada);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private guardarCuadrillaEdicion(): void {
    if (!this.cuadrilla) return;
    const nombre = this.formCuadrilla.nombre.trim();
    if (!nombre) {
      this.error = 'El nombre es obligatorio.';
      return;
    }

    this.guardando = true;
    this.cuadrillaApi
      .actualizar(this.cuadrilla.uuid, {
        nombre,
        activa: this.estadoCuadrilla === 'activa',
      })
      .pipe(finalize(() => (this.guardando = false)))
      .subscribe({
        next: (actualizada) => {
          this.cuadrillaActualizada.emit(actualizada);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
  }

  private parseApiError(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const body = error.error as { detail?: string } | null;
      if (typeof body?.detail === 'string') return body.detail;
      if (error.status === 422) return 'Revisa los datos del formulario.';
      if (error.status === 403) return 'Solo un administrador puede hacer esto.';
      if (error.status === 404) return 'El registro ya no existe.';
    }
    return 'No fue posible completar la operación.';
  }
}
