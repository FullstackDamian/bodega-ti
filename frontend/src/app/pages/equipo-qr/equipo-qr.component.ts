import { DatePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Observable, forkJoin, of, throwError } from 'rxjs';
import { catchError, finalize, map, switchMap } from 'rxjs/operators';
import { Articulo, ArticuloJsonMap } from '../../core/models/articulo.model';
import { labelEstadoInicial } from '../../core/models/estado-inicial.model';
import { ArticuloApiService } from '../../core/services/articulo-api.service';
import { AuthSessionService } from '../../core/services/auth-session.service';
import {
  MSG_AGENCIA_SIN_ACCESO,
} from '../../core/utils/articulo-qr.utils';
import { EstadoCatalogoService } from '../../core/services/estado-catalogo.service';
import { BadgeEstadoView } from '../../core/utils/estado-colores.utils';
import { esCodigoBodega, esCodigoDisponible, codigoDeEstado } from '../../core/utils/catalogo.utils';
import { clearAuthReturnUrl, saveAuthReturnUrl } from '../../core/utils/auth-return-url.utils';
import { StatusBadgeComponent } from '../../shared/components/status-badge/status-badge.component';

const NO_APLICA = 'no aplica';
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const INCLUIDO_LABELS: Record<string, string> = {
  cable_alimentacion: 'Cable de alimentación',
  teclado: 'Teclado',
  mouse: 'Mouse',
  monitor: 'Monitor',
  cargador_notebook: 'Cargador notebook',
  cargador: 'Cargador',
};

export interface IncluidoEntry {
  key: string;
  label: string;
  value: string;
}

@Component({
  selector: 'app-equipo-qr',
  standalone: true,
  imports: [DatePipe, RouterLink, StatusBadgeComponent],
  templateUrl: './equipo-qr.component.html',
  styleUrl: './equipo-qr.component.scss',
})
export class EquipoQrComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly articuloApi = inject(ArticuloApiService);
  private readonly estadoCatalogo = inject(EstadoCatalogoService);
  readonly auth = inject(AuthSessionService);
  readonly labelEstadoInicial = labelEstadoInicial;

  readonly cargando = signal(true);
  readonly error = signal<string | null>(null);
  readonly articulo = signal<Articulo | null>(null);
  /** uuid → "serie — nombre" para slots de incluidos. */
  readonly nombresIncluidos = signal<Record<string, string>>({});

  readonly puedeSolicitar = computed(() => {
    const session = this.auth.session();
    if (!session || esCodigoBodega(session.backendRole)) return false;
    const art = this.articulo();
    return !!art && esCodigoDisponible(codigoDeEstado(art));
  });

  readonly esStaff = computed(() => {
    const role = this.auth.backendRole();
    return role === 'admin' || role === 'bodeguero';
  });

  readonly badgeEstado = computed((): BadgeEstadoView => {
    const art = this.articulo();
    return this.estadoCatalogo.badgeInventario({
      estado_nombre: art?.estado_nombre ?? '',
      estado_codigo: art?.estado_codigo,
      uuid_estado: art?.uuid_estado,
      estado_color: art?.estado_color,
      estado_texto_color: art?.estado_texto_color,
    });
  });

  readonly badgeInicial = computed((): BadgeEstadoView | null => {
    const art = this.articulo();
    if (!art) return null;
    return this.estadoCatalogo.badgeInicial({
      estado_inicial_nombre: art.estado_inicial_nombre,
      uuid_estado_inicial_articulo: art.uuid_estado_inicial_articulo,
      estado_inicial_color: art.estado_inicial_color,
      estado_inicial_texto_color: art.estado_inicial_texto_color,
    });
  });

  readonly incluidosEntries = computed(() => {
    const art = this.articulo();
    if (!art) return [] as IncluidoEntry[];
    return this.buildIncluidosEntries(art.incluidos, this.nombresIncluidos());
  });

  ngOnInit(): void {
    this.estadoCatalogo.cargar().subscribe();
    const uuid = this.route.snapshot.paramMap.get('uuid')?.trim() ?? '';
    if (!uuid) {
      this.cargando.set(false);
      this.error.set('El enlace del QR no incluye un equipo válido.');
      return;
    }

    const returnUrl = `/equipo/${uuid}`;
    // Persistir antes del probe /me: el interceptor no debe perder el deep-link.
    saveAuthReturnUrl(returnUrl);

    this.auth.refreshSession().subscribe((session) => {
      if (!session) {
        void this.router.navigate(['/'], {
          queryParams: { returnUrl },
          replaceUrl: true,
        });
        return;
      }
      this.cargarArticulo(uuid);
    });
  }

  solicitar(): void {
    const art = this.articulo();
    if (!art || !this.puedeSolicitar()) return;
    void this.router.navigate(['/portal/solicitud'], {
      queryParams: { articulo: art.uuid },
    });
  }

  volver(): void {
    if (this.esStaff()) {
      const art = this.articulo();
      if (art) {
        void this.router.navigate(['/admin/inventario'], {
          queryParams: { articulo: art.uuid, agencia: art.agencia_uuid },
        });
        return;
      }
      void this.router.navigateByUrl('/admin/inventario');
      return;
    }
    void this.router.navigateByUrl('/portal/bodega');
  }

  private cargarArticulo(uuid: string): void {
    this.cargando.set(true);
    this.error.set(null);
    this.nombresIncluidos.set({});
    this.articuloApi
      .obtener(uuid)
      .pipe(
        switchMap((art) => {
          if (!this.auth.isAdmin()) {
            const propia = this.auth.agenciaUuid();
            if (!propia || art.agencia_uuid !== propia) {
              return throwError(
                () =>
                  new HttpErrorResponse({
                    status: 403,
                    error: { detail: MSG_AGENCIA_SIN_ACCESO },
                  }),
              );
            }
          }
          return this.cargarNombresIncluidos$(art).pipe(
            map((nombres) => ({ art, nombres })),
          );
        }),
        finalize(() => this.cargando.set(false)),
      )
      .subscribe({
        next: ({ art, nombres }) => {
          clearAuthReturnUrl();
          this.articulo.set(art);
          this.nombresIncluidos.set(nombres);
        },
        error: (err: unknown) => {
          this.articulo.set(null);
          this.nombresIncluidos.set({});
          if (err instanceof HttpErrorResponse && err.status === 404) {
            this.error.set('No existe un equipo con este código QR.');
            return;
          }
          if (err instanceof HttpErrorResponse && err.status === 403) {
            const detail = (err.error as { detail?: string } | null)?.detail;
            this.error.set(
              typeof detail === 'string' ? detail : MSG_AGENCIA_SIN_ACCESO,
            );
            return;
          }
          this.error.set('No fue posible cargar la información del equipo.');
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

  private buildIncluidosEntries(
    incluidos: ArticuloJsonMap | undefined,
    nombres: Record<string, string>,
  ): IncluidoEntry[] {
    const raw = incluidos ?? {};
    return Object.entries(raw)
      .map(([key, value]) => {
        const text = String(value ?? '').trim();
        const lower = text.toLowerCase();
        if (!text || lower === NO_APLICA) return null;
        const label = INCLUIDO_LABELS[key] ?? this.humanizeKey(key);
        if (UUID_RE.test(lower)) {
          return {
            key,
            label,
            value: nombres[lower] || 'Equipo vinculado',
          };
        }
        return { key, label, value: this.textoFicha(text) };
      })
      .filter((x): x is IncluidoEntry => x !== null);
  }

  private humanizeKey(key: string): string {
    const text = key.replace(/_/g, ' ').trim();
    if (!text) return key;
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  private textoFicha(value: string): string {
    const text = value.trim();
    if (!text || text.toLowerCase() === NO_APLICA) return '—';
    return text.charAt(0).toUpperCase() + text.slice(1);
  }
}
