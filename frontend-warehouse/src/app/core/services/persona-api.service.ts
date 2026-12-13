import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  ArticuloDelLiderApi,
  AsignacionApi,
  PersonaApi,
  TipoAsignacionApi,
} from '../models/persona.model';

/**
 * Integrantes de cuadrilla y modalidades de asignación.
 *
 * El backend ya acota por líder: un líder solo recibe su propia gente, sin
 * necesidad de mandar ningún filtro. Por eso `listar()` no lleva parámetros.
 */
@Injectable({ providedIn: 'root' })
export class PersonaApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/personas`;

  /**
   * Sin parámetros, un líder recibe su propia gente. El admin, que ve todas
   * las cuadrillas, sí necesita acotar por cuál está mirando — y ver las bajas
   * para poder reactivarlas en vez de chocar contra el RUT único.
   */
  listar(
    opts: {
      cuadrillaUuid?: string;
      liderUuid?: string;
      agenciaUuid?: string;
      incluirInactivas?: boolean;
    } = {}
  ): Observable<PersonaApi[]> {
    let params = new HttpParams();
    if (opts.cuadrillaUuid) params = params.set('cuadrilla_uuid', opts.cuadrillaUuid);
    if (opts.liderUuid) params = params.set('lider_uuid', opts.liderUuid);
    if (opts.agenciaUuid) params = params.set('agencia_uuid', opts.agenciaUuid);
    if (opts.incluirInactivas) params = params.set('incluir_inactivas', 'true');
    return this.http.get<PersonaApi[]>(this.baseUrl, {
      params,
      withCredentials: true,
    });
  }

  crear(payload: {
    cuadrilla_uuid: string;
    nombre: string;
    rut?: string | null;
    correo?: string | null;
    cargo?: string | null;
  }): Observable<PersonaApi> {
    return this.http.post<PersonaApi>(this.baseUrl, payload, {
      withCredentials: true,
    });
  }

  actualizar(
    uuid: string,
    payload: {
      cuadrilla_uuid: string;
      nombre: string;
      rut?: string | null;
      correo?: string | null;
      cargo?: string | null;
    }
  ): Observable<PersonaApi> {
    return this.http.put<PersonaApi>(`${this.baseUrl}/${uuid}`, payload, {
      withCredentials: true,
    });
  }

  /** Baja lógica: la ficha se conserva porque el historial la referencia. */
  desactivar(uuid: string): Observable<{ detail: string }> {
    return this.http.post<{ detail: string }>(
      `${this.baseUrl}/${uuid}/desactivar`,
      {},
      { withCredentials: true }
    );
  }

  /**
   * Desvincula al integrante: los equipos que tenga vuelven a manos del líder
   * y la ficha queda de baja. Falla con 409 si hay equipos en camino.
   */
  desvincular(
    uuid: string,
    payload: {
      destino_equipos?: 'devolver' | 'reasignar' | null;
      persona_receptora_uuid?: string | null;
    } = {},
  ): Observable<{ detail: string; equipos: string[] }> {
    return this.http.post<{ detail: string; equipos: string[] }>(
      `${this.baseUrl}/${uuid}/desvincular`,
      payload,
      { withCredentials: true },
    );
  }

  reactivar(uuid: string): Observable<PersonaApi> {
    return this.http.post<PersonaApi>(
      `${this.baseUrl}/${uuid}/reactivar`,
      {},
      { withCredentials: true }
    );
  }

  /**
   * Equipos que tiene un integrante.
   *
   * Por defecto solo los que tiene ahora: es lo que el líder necesita ver y lo
   * que hay que resolver antes de darlo de baja. El backend acota por líder.
   */
  listarAsignaciones(uuid: string, soloActivas = true): Observable<AsignacionApi[]> {
    return this.http.get<AsignacionApi[]>(`${this.baseUrl}/${uuid}/asignaciones`, {
      params: { solo_activas: soloActivas },
      withCredentials: true,
    });
  }

  /**
   * Equipos que tiene el propio líder: los que pidió para sí y los que le
   * volvieron de un integrante. El backend los deriva de las líneas entregadas
   * sin custodia activa.
   */
  listarMisArticulos(): Observable<ArticuloDelLiderApi[]> {
    return this.http.get<ArticuloDelLiderApi[]>(
      `${environment.apiUrl}/v1/lideres/mis-articulos`,
      { withCredentials: true },
    );
  }

  listarTipos(): Observable<TipoAsignacionApi[]> {
    return this.http.get<TipoAsignacionApi[]>(
      `${environment.apiUrl}/v1/tipos-asignacion`,
      { withCredentials: true }
    );
  }
}
