import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { environment } from '../../../environments/environment';
import { ReasignacionApi } from '../models/reasignacion.model';

/**
 * Traspasos de equipo entre integrantes, evaluados por bodega.
 *
 * El backend acota solo: bodega ve los de su agencia y un líder solo los de su
 * cuadrilla, sin que el cliente tenga que filtrar nada.
 */
@Injectable({ providedIn: 'root' })
export class ReasignacionApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/reasignaciones`;

  listar(opts?: {
    agenciaUuid?: string | null;
    soloPendientes?: boolean;
  }): Observable<ReasignacionApi[]> {
    const params: Record<string, string | boolean> = {};
    if (opts?.agenciaUuid) params['agencia_uuid'] = opts.agenciaUuid;
    if (opts?.soloPendientes) params['solo_pendientes'] = true;
    return this.http.get<ReasignacionApi[]>(this.baseUrl, {
      params,
      withCredentials: true,
    });
  }

  aprobar(uuid: string, comentario?: string | null): Observable<ReasignacionApi> {
    return this.http.post<ReasignacionApi>(
      `${this.baseUrl}/${uuid}/aprobar`,
      { comentario: comentario ?? null },
      { withCredentials: true },
    );
  }

  rechazar(uuid: string, comentario?: string | null): Observable<ReasignacionApi> {
    return this.http.post<ReasignacionApi>(
      `${this.baseUrl}/${uuid}/rechazar`,
      { comentario: comentario ?? null },
      { withCredentials: true },
    );
  }
}
