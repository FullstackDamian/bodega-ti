import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { UsuarioApi, UsuarioCreatePayload, UsuarioUpdatePayload } from '../models/usuario-admin.model';

@Injectable({ providedIn: 'root' })
export class UsuarioApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/usuarios`;

  listar(): Observable<UsuarioApi[]> {
    return this.http.get<UsuarioApi[]>(this.baseUrl, { withCredentials: true });
  }

  obtener(uuid: string): Observable<UsuarioApi> {
    return this.http.get<UsuarioApi>(`${this.baseUrl}/${uuid}`, { withCredentials: true });
  }

  crear(payload: UsuarioCreatePayload): Observable<UsuarioApi> {
    return this.http.post<UsuarioApi>(this.baseUrl, payload, { withCredentials: true });
  }

  actualizar(uuid: string, payload: UsuarioUpdatePayload): Observable<UsuarioApi> {
    return this.http.put<UsuarioApi>(`${this.baseUrl}/${uuid}`, payload, { withCredentials: true });
  }
}
