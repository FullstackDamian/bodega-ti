import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { Bodega } from '../models/bodega.model';

@Injectable({ providedIn: 'root' })
export class BodegaApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/bodegas`;

  listar(): Observable<Bodega[]> {
    return this.http.get<Bodega[]>(this.baseUrl, { withCredentials: true });
  }

  crear(payload: {
    nombre: string;
    agencia_uuid: string;
    activa?: boolean;
    direccion?: string | null;
  }): Observable<Bodega> {
    return this.http.post<Bodega>(this.baseUrl, payload, { withCredentials: true });
  }

  actualizar(
    uuid: string,
    payload: {
      nombre: string;
      agencia_uuid: string;
      activa: boolean;
      direccion?: string | null;
    }
  ): Observable<Bodega> {
    return this.http.put<Bodega>(`${this.baseUrl}/${uuid}`, payload, { withCredentials: true });
  }
}
