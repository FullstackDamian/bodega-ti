import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { AgenciaApi, AgenciaConfigApi, AgenciaConfigUpdatePayload } from '../models/usuario-admin.model';

@Injectable({ providedIn: 'root' })
export class AgenciaApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/agencias`;

  listar(): Observable<AgenciaApi[]> {
    return this.http.get<AgenciaApi[]>(this.baseUrl, { withCredentials: true });
  }

  crear(payload: { nombre: string; codigo: string; activa?: boolean }): Observable<AgenciaApi> {
    return this.http.post<AgenciaApi>(this.baseUrl, payload, { withCredentials: true });
  }

  actualizar(
    uuid: string,
    payload: { nombre: string; codigo: string; activa: boolean }
  ): Observable<AgenciaApi> {
    return this.http.put<AgenciaApi>(`${this.baseUrl}/${uuid}`, payload, { withCredentials: true });
  }

  obtenerConfig(agenciaUuid: string): Observable<AgenciaConfigApi> {
    return this.http.get<AgenciaConfigApi>(`${this.baseUrl}/${agenciaUuid}/config`, {
      withCredentials: true,
    });
  }

  actualizarConfig(
    agenciaUuid: string,
    payload: AgenciaConfigUpdatePayload
  ): Observable<AgenciaConfigApi> {
    return this.http.put<AgenciaConfigApi>(`${this.baseUrl}/${agenciaUuid}/config`, payload, {
      withCredentials: true,
    });
  }
}
