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
import { catchError, finalize, map, of, switchMap } from 'rxjs';
import { UsuarioApi } from '../../../core/models/usuario-admin.model';
import { AgenciaApiService } from '../../../core/services/agencia-api.service';
import { LiderApiService } from '../../../core/services/lider-api.service';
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

/**
 * Rol cuyo alta implica además habilitar al usuario como líder.
 *
 * Ser líder no es el rol: es una ficha aparte. Sin ella, la cuenta entra,
 * el guard la echa de «Mi equipo» y pedir un equipo devuelve 403 — sin decir
 * qué falta. Encadenarlo aquí evita ese limbo y el segundo viaje a otra
 * pantalla.
 */
const ROL_LIDER = 'team_leader';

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
  private readonly liderApi = inject(LiderApiService);

  @Input({ transform: booleanAttribute }) open = false;
  @Input() usuario: UsuarioApi | null = null;
  @Output() closed = new EventEmitter<void>();
  @Output() usuarioCreado = new EventEmitter<UsuarioApi>();
  @Output() usuarioActualizado = new EventEmitter<UsuarioApi>();
  /** La cuenta se creó pero el enlace como líder falló. La pantalla lo avisa. */
  @Output() liderNoHabilitado = new EventEmitter<string>();

  drawerVisible = false;
  drawerOpen = false;
  private closing = false;
  private closeTimer: ReturnType<typeof setTimeout> | null = null;

  guardando = false;
  error: string | null = null;

  agenciasApi: AgenciaFormOption[] = [];
  rolesApi: RolFormOption[] = [];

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
  };

  get esEdicion(): boolean {
    return !!this.usuario;
  }

  /**
   * El rol elegido convierte al usuario en líder, así que el formulario pide
   * también su primera cuadrilla. Solo al crear: a un usuario que ya existe se
   * le habilita desde Líderes y cuadrillas, donde se ve lo que ya dirige.
   */
  get pideCuadrilla(): boolean {
    if (this.esEdicion) return false;
    return (
      this.rolesApi.find((r) => r.uuid === this.form.rol_uuid)?.codigo === ROL_LIDER
    );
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

    const cuadrillaNombre = this.form.cuadrilla_nombre.trim();
    if (this.pideCuadrilla && !cuadrillaNombre) {
      this.error =
        'Escribe el nombre de su primer equipo. Un líder sin equipo no puede hacer nada.';
      return;
    }

    this.guardando = true;

    if (this.esEdicion && this.usuario) {
      this.usuarioApi
        .actualizar(this.usuario.uuid, {
          nombre,
          correo,
          rol_uuid: rol.uuid,
          agencia_uuid: this.form.agencia_uuid,
          activo: this.form.activo,
        })
        .pipe(finalize(() => (this.guardando = false)))
        .subscribe({
          next: (actualizado) => {
            this.usuarioActualizado.emit(actualizado);
            this.iniciarCierre(true);
          },
          error: (err) => (this.error = this.parseApiError(err)),
        });
      return;
    }

    this.usuarioApi
      .crear({
        nombre,
        correo,
        password,
        rol_uuid: rol.uuid,
        agencia_uuid: this.form.agencia_uuid,
      })
      .pipe(
        // Si es líder, se encadena habilitarlo con su cuadrilla. El backend crea
        // ficha y cuadrilla en una transacción, así que ese paso no se queda a
        // medias; lo que sí puede fallar es el enlace entre los dos, y por eso
        // el `catchError` avisa en vez de tragárselo: la cuenta ya existe y hay
        // que decirle al admin que le falta habilitarla.
        switchMap((creado) => {
          if (!this.pideCuadrilla) return of({ creado, aviso: null as string | null });
          return this.liderApi
            .crear({ usuario_uuid: creado.uuid, cuadrilla_nombre: cuadrillaNombre })
            .pipe(
              map(() => ({ creado, aviso: null as string | null })),
              catchError((err) =>
                of({
                  creado,
                  aviso:
                    `La cuenta de ${creado.nombre} se creó, pero no se pudo habilitarla ` +
                    `como líder: ${this.parseApiError(err)} Hazlo desde Líderes y equipos.`,
                }),
              ),
            );
        }),
        finalize(() => (this.guardando = false)),
      )
      .subscribe({
        next: ({ creado, aviso }) => {
          this.usuarioCreado.emit(creado);
          if (aviso) this.liderNoHabilitado.emit(aviso);
          this.iniciarCierre(true);
        },
        error: (err) => (this.error = this.parseApiError(err)),
      });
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
