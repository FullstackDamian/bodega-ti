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
import { catchError, finalize, forkJoin, of } from 'rxjs';
import { CuadrillaApi } from '../../../core/models/cuadrilla.model';
import { UsuarioApi } from '../../../core/models/usuario-admin.model';
import { AgenciaApiService } from '../../../core/services/agencia-api.service';
import { CuadrillaApiService } from '../../../core/services/cuadrilla-api.service';
import { RolApiService } from '../../../core/services/rol-api.service';
import { UsuarioApiService } from '../../../core/services/usuario-api.service';
import { esCorreoValido } from '../../../core/utils/agencia-email.utils';
import { codigoDeRol } from '../../../core/utils/catalogo.utils';
import { UiSelectComponent } from '../ui-select/ui-select.component';
import { UiSelectOption } from '../ui-select/ui-select.model';

interface RolFormOption {
  uuid: string;
  nombre: string;
  codigo: string;
  label: string;
}

/** Los dos roles que trabajan en un equipo. Ninguno puede existir sin él. */
const ROL_LIDER = 'team_leader';
const ROL_MIEMBRO = 'team_member';

interface AgenciaFormOption {
  uuid: string;
  label: string;
}

const DRAWER_MS = 380;
/** Clave temporal estándar para usuarios nuevos; el backend exige cambio en primer ingreso. */
const PASSWORD_TEMPORAL_DEFAULT = 'Temporal2026';

@Component({
  selector: 'app-usuario-form-modal',
  standalone: true,
  imports: [FormsModule, UiSelectComponent],
  templateUrl: './usuario-form-modal.component.html',
  styleUrl: './usuario-form-modal.component.scss',
})
export class UsuarioFormModalComponent implements OnChanges, OnDestroy {
  private readonly usuarioApi = inject(UsuarioApiService);
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly rolApi = inject(RolApiService);
  private readonly cuadrillaApi = inject(CuadrillaApiService);

  @Input({ transform: booleanAttribute }) open = false;
  @Input() usuario: UsuarioApi | null = null;
  @Output() closed = new EventEmitter<void>();
  @Output() usuarioCreado = new EventEmitter<UsuarioApi>();
  @Output() usuarioActualizado = new EventEmitter<UsuarioApi>();

  drawerVisible = false;
  drawerOpen = false;
  private closing = false;
  private closeTimer: ReturnType<typeof setTimeout> | null = null;

  guardando = false;
  error: string | null = null;

  agenciasApi: AgenciaFormOption[] = [];
  rolesApi: RolFormOption[] = [];
  private equipos: CuadrillaApi[] = [];
  /** La cuenta que se edita, recién leída: la lista no trae siempre su equipo. */
  private actual: UsuarioApi | null = null;

  readonly origenOptions: UiSelectOption[] = [
    { value: 'nuevo', label: 'Crear un equipo nuevo' },
    { value: 'existente', label: 'Asignarle uno que ya existe' },
  ];

  get rolOptions(): UiSelectOption[] {
    return this.rolesApi.map((r) => ({ value: r.uuid, label: r.label }));
  }

  get agenciaOptions(): UiSelectOption[] {
    return [
      { value: '', label: 'Seleccionar…' },
      ...this.agenciasApi.map((a) => ({ value: a.uuid, label: a.label })),
    ];
  }

  form = {
    nombre: '',
    correo: '',
    rol_uuid: '',
    agencia_uuid: '',
    password: '',
    activo: true,
    cuadrilla_nombre: '',
    cuadrilla_uuid: '',
    origen_equipo: 'nuevo',
  };

  get esEdicion(): boolean {
    return !!this.usuario;
  }

  private get rolCodigo(): string {
    return this.rolesApi.find((r) => r.uuid === this.form.rol_uuid)?.codigo ?? '';
  }

  /** Un líder que ya dirige cambia de equipos en «Líderes y equipos». */
  get eligeEquipoLider(): boolean {
    return this.rolCodigo === ROL_LIDER && !this.actual?.lider_uuid;
  }

  get eligeEquipoMiembro(): boolean {
    return this.rolCodigo === ROL_MIEMBRO;
  }

  /**
   * Obligatorio siempre, salvo en dos ediciones: la de una cuenta apagada y la
   * de un líder al que se le quitó la ficha. A esos se les puede corregir el
   * nombre sin devolverles un equipo.
   */
  private get equipoObligatorio(): boolean {
    if (!this.esEdicion) return this.eligeEquipoLider || this.eligeEquipoMiembro;
    if (this.eligeEquipoMiembro) return this.form.activo;
    return this.eligeEquipoLider && this.usuario?.rol_uuid !== this.form.rol_uuid;
  }

  get equipoOpcional(): boolean {
    return this.eligeEquipoLider && !this.equipoObligatorio;
  }

  /** Solo los de su agencia: un equipo no sale de la suya. */
  get equipoOptions(): UiSelectOption[] {
    if (!this.form.agencia_uuid) return [];
    return this.equipos
      .filter((c) => c.activa && c.agencia_uuid === this.form.agencia_uuid)
      .map((c) => ({
        value: c.uuid,
        label: c.nombre,
        subtitle: c.lider_nombre ? `Lo dirige ${c.lider_nombre}` : undefined,
      }));
  }

  onAgenciaChange(): void {
    if (!this.equipoOptions.some((o) => o.value === this.form.cuadrilla_uuid)) {
      this.form.cuadrilla_uuid = '';
    }
  }

  readonly passwordTemporalDefault = PASSWORD_TEMPORAL_DEFAULT;

  ngOnChanges(changes: SimpleChanges): void {
    if (!changes['open']) return;

    if (this.open) {
      this.closing = false;
      if (this.closeTimer) {
        clearTimeout(this.closeTimer);
        this.closeTimer = null;
      }
      this.error = null;
      this.actual = this.usuario;
      // Se rellena de forma SÍNCRONA, antes de mostrar nada. Antes esto vivía
      // solo dentro del callback de `cargarCatalogos`, así que entre abrir el
      // cajón y responder `rolApi.listar()` se veían los datos del usuario
      // editado la vez anterior bajo el título «Nuevo usuario».
      if (this.usuario) {
        this.cargarFormularioDesdeUsuario(this.usuario);
      } else {
        this.resetForm();
      }
      // El callback solo termina de rellenar lo que depende del catálogo: el
      // rol por defecto, que hasta que no llegan los roles no se puede elegir.
      this.cargarCatalogos(() => {
        if (this.usuario) {
          this.cargarFormularioDesdeUsuario(this.usuario);
        } else {
          this.resetForm();
        }
      });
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


  enviar(): void {
    if (this.guardando) return;
    this.error = null;

    const nombre = this.form.nombre.trim();
    const correo = this.form.correo.trim();
    const password = this.form.password;

    if (!nombre) {
      this.error = 'Ingresa el nombre.';
      return;
    }
    if (!esCorreoValido(correo)) {
      this.error = 'Ingresa un correo válido.';
      return;
    }
    if (!this.esEdicion && password.length < 8) {
      this.error = 'La contraseña debe tener al menos 8 caracteres.';
      return;
    }
    if (this.esEdicion && password && password.length < 8) {
      this.error = 'La contraseña debe tener al menos 8 caracteres.';
      return;
    }
    if (!this.form.agencia_uuid) {
      this.error = 'Selecciona una agencia.';
      return;
    }

    const rol = this.rolesApi.find((r) => r.uuid === this.form.rol_uuid);
    if (!rol) {
      this.error = 'Selecciona un rol válido.';
      return;
    }

    const equipo = this.equipoElegido();
    if (this.equipoObligatorio && !equipo.cuadrilla_nombre && !this.form.cuadrilla_uuid) {
      this.error = this.eligeEquipoMiembro
        ? 'Elige su equipo. Sin él no podría recibir artículos.'
        : 'Dale un equipo: escribe el nombre de uno nuevo o elige uno que ya exista.';
      return;
    }

    this.guardando = true;
    const datos = {
      nombre,
      correo,
      rol_uuid: rol.uuid,
      agencia_uuid: this.form.agencia_uuid,
      ...equipo,
    };
    const edicion = this.usuario;
    const peticion = edicion
      ? this.usuarioApi.actualizar(edicion.uuid, { ...datos, activo: this.form.activo })
      : this.usuarioApi.crear({ ...datos, password });

    peticion.pipe(finalize(() => (this.guardando = false))).subscribe({
      next: (guardado) => {
        if (edicion) this.usuarioActualizado.emit(guardado);
        else this.usuarioCreado.emit(guardado);
        this.iniciarCierre(true);
      },
      error: (err) => (this.error = this.parseApiError(err)),
    });
  }

  /** Solo lo que cambia: sin equipo en el envío, cada uno sigue donde está. */
  private equipoElegido(): { cuadrilla_nombre?: string; cuadrilla_uuid?: string } {
    const uuid = this.form.cuadrilla_uuid;
    if (this.eligeEquipoMiembro) {
      return uuid && uuid !== this.actual?.cuadrilla_uuid ? { cuadrilla_uuid: uuid } : {};
    }
    if (!this.eligeEquipoLider) return {};
    if (this.form.origen_equipo === 'existente') return uuid ? { cuadrilla_uuid: uuid } : {};
    const nombre = this.form.cuadrilla_nombre.trim();
    return nombre ? { cuadrilla_nombre: nombre } : {};
  }

  private cargarCatalogos(onReady?: () => void): void {
    let pendientes = 0;
    const listo = () => {
      pendientes -= 1;
      if (pendientes <= 0) onReady?.();
    };

    if (this.agenciasApi.length === 0) {
      pendientes += 1;
      this.agenciaApi.listar().subscribe({
        next: (items) => {
          this.agenciasApi = items
            .filter((a) => a.activa)
            .map((a) => ({ uuid: a.uuid, label: `${a.nombre} (${a.codigo})` }));
          listo();
        },
        error: (err) => {
          this.error = this.parseApiError(err);
          listo();
        },
      });
    }

    // Los equipos se releen siempre: cambian en otra sección de esta pantalla.
    pendientes += 1;
    const editado = this.usuario;
    forkJoin({
      equipos: this.cuadrillaApi.listar({ soloActivas: true }),
      cuenta: editado ? this.usuarioApi.obtener(editado.uuid) : of(null),
    })
      .pipe(
        catchError((err) => {
          this.error = this.parseApiError(err);
          return of({ equipos: [] as CuadrillaApi[], cuenta: null });
        }),
      )
      .subscribe(({ equipos, cuenta }) => {
        if (this.usuario !== editado) return;
        this.equipos = equipos;
        this.actual = cuenta;
        listo();
      });

    pendientes += 1;
    this.rolApi.listar().subscribe({
      next: (items) => {
        this.rolesApi = items.map((r) => ({
          uuid: r.uuid,
          nombre: r.nombre,
          codigo: codigoDeRol(r),
          label: r.nombre,
        }));
        listo();
      },
      error: (err) => {
        this.error = this.parseApiError(err);
        listo();
      },
    });

    if (pendientes === 0) onReady?.();
  }

  private cargarFormularioDesdeUsuario(usuario: UsuarioApi): void {
    const rolUuid =
      usuario.rol_uuid ||
      this.rolesApi.find((r) => r.nombre === usuario.rol_nombre)?.uuid ||
      '';

    this.form = {
      nombre: usuario.nombre,
      correo: usuario.correo,
      rol_uuid: rolUuid,
      agencia_uuid: usuario.agencia_uuid ?? '',
      password: '',
      activo: usuario.activo,
      cuadrilla_nombre: '',
      cuadrilla_uuid: this.actual?.cuadrilla_uuid ?? '',
      origen_equipo: 'nuevo',
    };
  }

  private resetForm(): void {
    this.form = {
      nombre: '',
      correo: '',
      rol_uuid: this.rolesApi[0]?.uuid ?? '',
      agencia_uuid: '',
      password: PASSWORD_TEMPORAL_DEFAULT,
      activo: true,
      cuadrilla_nombre: '',
      cuadrilla_uuid: '',
      origen_equipo: 'nuevo',
    };
  }

  private parseApiError(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const body = error.error as { detail?: string } | null;
      if (typeof body?.detail === 'string') return body.detail;
      if (error.status === 409) return 'El correo ya está registrado.';
      if (error.status === 422) return 'Revisa los datos del formulario.';
      if (error.status === 403) return 'No tienes permiso para realizar esta acción.';
    }
    return 'No fue posible completar la operación.';
  }
}
