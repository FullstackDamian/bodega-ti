import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { LiderApi, LiderCreatePayload } from '../models/lider.model';

/**
 * Líderes: quién está habilitado para recibir equipos y repartirlos.
 *
 * Habilitar y desactivar son **solo del admin**. El bodeguero puede leer la
 * lista —necesita saber a quién le presta— pero no organiza: la composición
 * de un equipo no es una decisión de bodega.
 */
@Injectable({ providedIn: 'root' })
export class LiderApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/lideres`;

  /**
   * `soloActivos` es para los selectores: ofrecer un líder apagado en «crear
   * cuadrilla» es enseñar una opción que el backend rechaza. La pantalla de
   * administración, en cambio, los quiere todos para poder reactivarlos.
   */
  listar(opts: { agenciaUuid?: string; soloActivos?: boolean } = {}): Observable<LiderApi[]> {
    let params = new HttpParams();
    if (opts.agenciaUuid) params = params.set('agencia_uuid', opts.agenciaUuid);
    if (opts.soloActivos) params = params.set('solo_activos', 'true');
    return this.http.get<LiderApi[]>(this.baseUrl, {
      params,
      withCredentials: true,
    });
  }

  /**
   * Habilita —o reactiva— a un usuario como líder. El backend crea la ficha y
   * su primera cuadrilla en la misma transacción: o queda operativo, o no
   * queda nada a medias.
   */
  crear(payload: LiderCreatePayload): Observable<LiderApi> {
    return this.http.post<LiderApi>(this.baseUrl, payload, {
      withCredentials: true,
    });
  }

  /**
   * Baja lógica; nunca se borra. Devuelve 409 si alguna de sus cuadrillas
   * todavía tiene integrantes: hay que traspasarlas primero, o sus equipos
   * quedarían sin nadie que pueda moverlos.
   */
  desactivar(uuid: string): Observable<{ detail: string }> {
    return this.http.post<{ detail: string }>(
      `${this.baseUrl}/${uuid}/desactivar`,
      {},
      { withCredentials: true }
    );
  }
}
