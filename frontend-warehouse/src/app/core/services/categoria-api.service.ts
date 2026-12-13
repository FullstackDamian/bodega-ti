import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { Categoria, Subcategoria } from '../models/categoria.model';
import { CategoriaArbolResponse } from '../models/categoria-arbol.model';

@Injectable({ providedIn: 'root' })
export class CategoriaApiService {
  private readonly http = inject(HttpClient);
  private readonly categoriasUrl = `${environment.apiUrl}/v1/categorias`;
  private readonly subcategoriasUrl = `${environment.apiUrl}/v1/subcategorias`;

  listarCategorias(opts?: {
    agenciaUuid?: string;
    unicas?: boolean;
  }): Observable<Categoria[]> {
    const params: Record<string, string> = {};
    if (opts?.agenciaUuid) params['agencia_uuid'] = opts.agenciaUuid;
    if (opts?.unicas) params['unicas'] = 'true';
    return this.http.get<Categoria[]>(this.categoriasUrl, {
      withCredentials: true,
      params: Object.keys(params).length ? params : undefined,
    });
  }

  listarSubcategorias(opts?: {
    categoriaUuid?: string;
    agenciaUuid?: string;
  }): Observable<Subcategoria[]> {
    const params: Record<string, string> = {};
    if (opts?.categoriaUuid) params['categoria_uuid'] = opts.categoriaUuid;
    if (opts?.agenciaUuid) params['agencia_uuid'] = opts.agenciaUuid;
    return this.http.get<Subcategoria[]>(this.subcategoriasUrl, {
      withCredentials: true,
      params: Object.keys(params).length ? params : undefined,
    });
  }

  obtenerArbol(agenciaUuid: string): Observable<CategoriaArbolResponse> {
    return this.http.get<CategoriaArbolResponse>(
      `${environment.apiUrl}/v1/categorias-arbol`,
      {
        withCredentials: true,
        params: { agencia_uuid: agenciaUuid },
      }
    );
  }

  crearCategoria(payload: {
    nombre: string;
    agencia_uuid: string;
  }): Observable<Categoria> {
    return this.http.post<Categoria>(this.categoriasUrl, payload, {
      withCredentials: true,
    });
  }

  /** `imagen`: PNG como data URL. Ver `imagenAIcono`. */
  guardarIcono(uuid: string, imagen: string): Observable<Categoria> {
    return this.http.put<Categoria>(
      `${this.categoriasUrl}/${uuid}/icono`,
      { imagen },
      { withCredentials: true },
    );
  }

  quitarIcono(uuid: string): Observable<Categoria> {
    return this.http.delete<Categoria>(`${this.categoriasUrl}/${uuid}/icono`, {
      withCredentials: true,
    });
  }

  crearSubcategoria(payload: {
    nombre: string;
    categoria_uuid: string;
  }): Observable<Subcategoria> {
    return this.http.post<Subcategoria>(this.subcategoriasUrl, payload, {
      withCredentials: true,
    });
  }
}
