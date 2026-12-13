import { Injectable, inject, signal } from '@angular/core';
import { forkJoin, Observable, of } from 'rxjs';
import { catchError, map, tap } from 'rxjs/operators';
import { Estado } from '../models/estado.model';
import { EstadoInicialArticulo, labelEstadoInicial } from '../models/estado-inicial.model';
import {
  BadgeEstadoView,
  badgeTipoDesdeEstado,
  badgeTipoDesdeEstadoInicial,
  coloresFallbackEstado,
  coloresFallbackEstadoInicial,
} from '../utils/estado-colores.utils';
import { codigoDeEstado, slugCodigo } from '../utils/catalogo.utils';
import { EstadoApiService } from './estado-api.service';
import { EstadoInicialApiService } from './estado-inicial-api.service';

@Injectable({ providedIn: 'root' })
export class EstadoCatalogoService {
  private readonly estadoApi = inject(EstadoApiService);
  private readonly estadoInicialApi = inject(EstadoInicialApiService);

  private readonly _estados = signal<Estado[]>([]);
  private readonly _estadosIniciales = signal<EstadoInicialArticulo[]>([]);
  private listo = false;

  readonly estados = this._estados.asReadonly();
  readonly estadosIniciales = this._estadosIniciales.asReadonly();

  cargar(): Observable<void> {
    if (this.listo) return of(undefined);
    return forkJoin({
      estados: this.estadoApi.listar(),
      iniciales: this.estadoInicialApi.listar(),
    }).pipe(
      tap(({ estados, iniciales }) => {
        this._estados.set(estados);
        this._estadosIniciales.set(iniciales);
        this.listo = true;
      }),
      map(() => undefined),
      catchError((err) => {
        console.error('Error cargando catálogos de estado:', err);
        this._estados.set([]);
        this._estadosIniciales.set([]);
        return of(undefined);
      }),
    );
  }

  sincronizarEstados(items: Estado[]): void {
    this._estados.set(items);
    this.listo = true;
  }

  badgeInventario(input: {
    estado_nombre: string;
    estado_codigo?: string | null;
    uuid_estado?: string | null;
    estado_color?: string | null;
    estado_texto_color?: string | null;
  }): BadgeEstadoView {
    const codigo = codigoDeEstado({
      estado_nombre: input.estado_nombre,
      estado_codigo: input.estado_codigo ?? undefined,
    });
    const cat = this._estados().find(
      (e) =>
        (input.uuid_estado && e.uuid === input.uuid_estado) ||
        codigoDeEstado({ estado_codigo: e.codigo, estado: e.estado }) === codigo,
    );
    const fallback = coloresFallbackEstado(codigo);
    return {
      tipo: badgeTipoDesdeEstado(input.estado_nombre, input.estado_codigo ?? undefined),
      label: input.estado_nombre,
      fondoColor: input.estado_color ?? cat?.color ?? fallback?.fondo ?? null,
      textoColor: input.estado_texto_color ?? cat?.texto_color ?? fallback?.texto ?? null,
    };
  }

  badgeInicial(input: {
    estado_inicial_nombre?: string | null;
    uuid_estado_inicial_articulo?: string | null;
    estado_inicial_color?: string | null;
    estado_inicial_texto_color?: string | null;
  }): BadgeEstadoView | null {
    const nombre = input.estado_inicial_nombre?.trim();
    if (!nombre) return null;
    const slug = slugCodigo(nombre);
    const cat = this._estadosIniciales().find(
      (e) =>
        (input.uuid_estado_inicial_articulo &&
          e.uuid === input.uuid_estado_inicial_articulo) ||
        slugCodigo(e.nombre) === slug,
    );
    const fallback = coloresFallbackEstadoInicial(slug);
    return {
      tipo: badgeTipoDesdeEstadoInicial(nombre),
      label: labelEstadoInicial(nombre),
      fondoColor:
        input.estado_inicial_color ?? cat?.color ?? fallback?.fondo ?? null,
      textoColor:
        input.estado_inicial_texto_color ?? cat?.texto_color ?? fallback?.texto ?? null,
    };
  }
}
