import { Injectable, computed, effect, inject, signal } from '@angular/core';
import { forkJoin } from 'rxjs';
import { finalize } from 'rxjs/operators';

import { AgenciaApi } from '../models/usuario-admin.model';
import { AgenciaApiService } from './agencia-api.service';
import { AuthSessionService } from './auth-session.service';
import { BodegaApiService } from './bodega-api.service';

@Injectable({ providedIn: 'root' })
export class AgenciaScopeService {
  private readonly agenciaApi = inject(AgenciaApiService);
  private readonly bodegaApi = inject(BodegaApiService);
  private readonly auth = inject(AuthSessionService);

  readonly agencias = signal<AgenciaApi[]>([]);
  readonly agenciasConBodegaActiva = signal<ReadonlySet<string>>(new Set());
  readonly cargando = signal(false);
  readonly selectedAgenciaUuid = signal<string | null>(null);

  readonly mostrarSelector = computed(
    () => this.auth.isAdmin() && this.agencias().length > 0
  );

  /**
   * Agencias cuyos datos puede pedir esta sesión: todas el admin, y los demás
   * solo la suya. Los gráficos por agencia usan esta lista, porque una agencia
   * que la API no deja ver saldría con un 0 que no es verdad.
   */
  readonly agenciasConDatos = computed(() => {
    if (this.auth.isAdmin()) return this.agencias();
    const propia = this.auth.agenciaUuid();
    return this.agencias().filter((a) => a.uuid === propia);
  });

  readonly agenciaSeleccionada = computed(() => {
    const uuid = this.selectedAgenciaUuid();
    if (!uuid) return null;
    return this.agencias().find((a) => a.uuid === uuid) ?? null;
  });

  readonly agenciaSeleccionadaTieneBodega = computed(() => {
    const uuid = this.selectedAgenciaUuid();
    return !!uuid && this.agenciasConBodegaActiva().has(uuid);
  });

  constructor() {
    // Si aún no hay tenant elegido, siempre preferir el de /me (admin y no-admin).
    // Evita depender de elegir a mano tras el login.
    effect(() => {
      const sessionUuid = this.auth.agenciaUuid();
      const selected = this.selectedAgenciaUuid();
      const activas = this.agencias();
      const isAdmin = this.auth.isAdmin();

      if (!isAdmin) {
        if (!sessionUuid) {
          if (selected !== null) this.selectedAgenciaUuid.set(null);
          return;
        }
        if (selected !== sessionUuid) {
          this.selectedAgenciaUuid.set(sessionUuid);
        }
        return;
      }

      // Admin: auto-asignar solo si todavía no hay selección.
      if (selected) return;

      if (sessionUuid && (activas.length === 0 || activas.some((a) => a.uuid === sessionUuid))) {
        this.selectedAgenciaUuid.set(sessionUuid);
        return;
      }

      if (activas.length > 0) {
        this.selectedAgenciaUuid.set(activas[0].uuid);
      }
    });
  }

  init(): void {
    if (this.cargando()) return;

    // Ya había lista: re-sincroniza por si /me llegó después de la primera carga.
    if (this.agencias().length > 0) {
      this.syncSeleccionInicial(this.agencias());
      return;
    }

    this.cargando.set(true);
    forkJoin({
      agencias: this.agenciaApi.listar(),
      bodegas: this.bodegaApi.listar(),
    })
      .pipe(finalize(() => this.cargando.set(false)))
      .subscribe({
        next: ({ agencias, bodegas }) => {
          const activas = agencias.filter((a) => a.activa);
          this.agencias.set(activas);
          this.agenciasConBodegaActiva.set(
            new Set(
              bodegas
                .filter((b) => b.activa)
                .map((b) => b.agencia_uuid)
            )
          );
          this.syncSeleccionInicial(activas);
        },
      });
  }

  setAgencia(uuid: string): void {
    if (!this.auth.isAdmin()) return;
    this.selectedAgenciaUuid.set(uuid);
  }

  /** Agencia efectiva: selección UI o la de la sesión (/me). */
  agenciaEfectivaUuid(): string | null {
    return this.selectedAgenciaUuid() ?? this.auth.agenciaUuid();
  }

  private syncSeleccionInicial(activas: AgenciaApi[]): void {
    if (activas.length === 0) {
      this.selectedAgenciaUuid.set(null);
      return;
    }

    const sessionUuid = this.auth.agenciaUuid();

    if (!this.auth.isAdmin()) {
      // Nunca default a activas[0] (antes quedaba ANDES si /me aún no había llegado).
      this.selectedAgenciaUuid.set(sessionUuid);
      return;
    }

    const actual = this.selectedAgenciaUuid();
    if (actual && activas.some((a) => a.uuid === actual)) return;

    if (sessionUuid && activas.some((a) => a.uuid === sessionUuid)) {
      this.selectedAgenciaUuid.set(sessionUuid);
      return;
    }

    this.selectedAgenciaUuid.set(activas[0].uuid);
  }
}
