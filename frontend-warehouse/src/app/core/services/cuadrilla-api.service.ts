import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { CuadrillaApi } from '../models/cuadrilla.model';

/**
 * Cuadrillas. El backend acota por líder y por agencia, así que un líder
 * recibe solo las suyas sin mandar filtro alguno.
 *
 * Crear y editar es solo del admin: la composición de la organización no la
 * decide el propio líder.
 */
@Injectable({ providedIn: 'root' })
export class CuadrillaApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/cuadrillas`;

  listar(
    opts: { liderUuid?: string; agenciaUuid?: string; soloActivas?: boolean } = {}
  ): Observable<CuadrillaApi[]> {
    let params = new HttpParams();
    if (opts.liderUuid) params = params.set('lider_uuid', opts.liderUuid);
    if (opts.agenciaUuid) params = params.set('agencia_uuid', opts.agenciaUuid);
    if (opts.soloActivas) params = params.set('solo_activas', 'true');
    return this.http.get<CuadrillaApi[]>(this.baseUrl, {
      params,
      withCredentials: true,
    });
  }

  crear(payload: { lider_uuid: string; nombre: string }): Observable<CuadrillaApi> {
    return this.http.post<CuadrillaApi>(this.baseUrl, payload, {
      withCredentials: true,
    });
  }

  actualizar(
    uuid: string,
    payload: { nombre: string; activa: boolean }
  ): Observable<CuadrillaApi> {
    return this.http.put<CuadrillaApi>(`${this.baseUrl}/${uuid}`, payload, {
      withCredentials: true,
    });
  }

  /**
   * Otro líder pasa a dirigirla. No mueve personas ni asignaciones: cuelgan de
   * la cuadrilla, no del líder. El backend rechaza con 409 si el destino es de
   * otra agencia o está desactivado.
   */
  traspasar(uuid: string, liderUuid: string): Observable<CuadrillaApi> {
    return this.http.post<CuadrillaApi>(
      `${this.baseUrl}/${uuid}/traspasar`,
      { lider_uuid: liderUuid },
      { withCredentials: true }
    );
  }
}
