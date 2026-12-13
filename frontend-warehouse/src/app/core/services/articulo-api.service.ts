import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  Articulo,
  ArticuloBusqueda,
  ArticuloCreatePayload,
  ArticuloUpdatePayload,
} from '../models/articulo.model';

@Injectable({ providedIn: 'root' })
export class ArticuloApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/articulos`;

  listar(opts?: {
    agenciaUuid?: string;
    subcategoriaUuid?: string;
    bodegaUuid?: string;
  }): Observable<Articulo[]> {
    const params: Record<string, string> = {};
    if (opts?.agenciaUuid) params['agencia_uuid'] = opts.agenciaUuid;
    if (opts?.subcategoriaUuid) params['subcategoria_uuid'] = opts.subcategoriaUuid;
    if (opts?.bodegaUuid) params['bodega_uuid'] = opts.bodegaUuid;
    return this.http.get<Articulo[]>(this.baseUrl, {
      params,
      withCredentials: true,
    });
  }

  /** Listado enriquecido desde v_articulo_busqueda. */
  buscar(opts?: {
    agenciaUuid?: string;
    marca?: string;
    bodegaUuid?: string;
    categoriaUuid?: string;
    subcategoriaUuid?: string;
    uuidEstado?: string;
  }): Observable<ArticuloBusqueda[]> {
    let params = new HttpParams();
    if (opts?.agenciaUuid) params = params.set('agencia_uuid', opts.agenciaUuid);
    if (opts?.marca?.trim()) params = params.set('marca', opts.marca.trim());
    if (opts?.bodegaUuid) params = params.set('bodega_uuid', opts.bodegaUuid);
    if (opts?.categoriaUuid) params = params.set('categoria_uuid', opts.categoriaUuid);
    if (opts?.subcategoriaUuid) params = params.set('subcategoria_uuid', opts.subcategoriaUuid);
    if (opts?.uuidEstado) params = params.set('uuid_estado', opts.uuidEstado);
    return this.http.get<ArticuloBusqueda[]>(`${this.baseUrl}/busqueda`, {
      params,
      withCredentials: true,
    });
  }

  /** PDF de inventario de una agencia. */
  descargarReporteInventario(agenciaUuid: string): Observable<Blob> {
    const params = new HttpParams().set('agencia_uuid', agenciaUuid);
    return this.http.get(`${this.baseUrl}/reporte`, {
      params,
      responseType: 'blob',
      withCredentials: true,
    });
  }

  obtener(articuloUuid: string): Observable<Articulo> {
    return this.http.get<Articulo>(`${this.baseUrl}/${articuloUuid}`, {
      withCredentials: true,
    });
  }

  crear(payload: ArticuloCreatePayload): Observable<Articulo> {
    return this.http.post<Articulo>(this.baseUrl, payload, { withCredentials: true });
  }

  actualizar(articuloUuid: string, payload: ArticuloUpdatePayload): Observable<Articulo> {
    return this.http.put<Articulo>(`${this.baseUrl}/${articuloUuid}`, payload, {
      withCredentials: true,
    });
  }
}
