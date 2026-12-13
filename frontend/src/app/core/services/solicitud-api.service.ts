import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { MovimientoRecienteApi } from '../models/movimiento-reciente.model';
import {
  DevolverLineaApi,
  EntregarLineaApi,
  LineaColaApi,
  ProrrogarLineaApi,
  ResumenSolicitudesApi,
  SolicitudApi,
  SolicitudCreateApi,
} from '../models/solicitud-api.model';

@Injectable({ providedIn: 'root' })
export class SolicitudApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/solicitudes`;

  crear(payload: SolicitudCreateApi): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(this.baseUrl, payload, { withCredentials: true });
  }

  listarMias(): Observable<LineaColaApi[]> {
    return this.http.get<LineaColaApi[]>(`${this.baseUrl}/mias`, { withCredentials: true });
  }

  listarCola(opts: { agenciaUuid: string; estados?: string[] }): Observable<LineaColaApi[]> {
    let params = new HttpParams().set('agencia_uuid', opts.agenciaUuid);
    for (const e of opts.estados ?? []) {
      params = params.append('estado', e);
    }
    return this.http.get<LineaColaApi[]>(`${this.baseUrl}/cola`, {
      params,
      withCredentials: true,
    });
  }

  /** KPIs del Resumen de Movimientos (activas, por vencer, vencidas, devueltas).
   * Sin `agenciaUuid` → resumen global de toda la plataforma. */
  listarResumen(opts?: { agenciaUuid?: string }): Observable<ResumenSolicitudesApi> {
    let params = new HttpParams();
    if (opts?.agenciaUuid) {
      params = params.set('agencia_uuid', opts.agenciaUuid);
    }
    return this.http.get<ResumenSolicitudesApi>(`${this.baseUrl}/resumen`, {
      params,
      withCredentials: true,
    });
  }

  obtener(solicitudUuid: string): Observable<SolicitudApi> {
    return this.http.get<SolicitudApi>(`${this.baseUrl}/${solicitudUuid}`, {
      withCredentials: true,
    });
  }

  aprobarLinea(solicitudUuid: string, lineaUuid: string): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/aprobar`,
      {},
      { withCredentials: true }
    );
  }

  rechazarLinea(solicitudUuid: string, lineaUuid: string): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/rechazar`,
      {},
      { withCredentials: true }
    );
  }

  entregarLinea(
    solicitudUuid: string,
    lineaUuid: string,
    payload: EntregarLineaApi
  ): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/entregar`,
      payload,
      { withCredentials: true }
    );
  }

  /** Extiende el plazo: calcula dias_prorroga desde la prevista base. */
  prorrogarLinea(
    solicitudUuid: string,
    lineaUuid: string,
    payload: ProrrogarLineaApi
  ): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/prorrogar`,
      payload,
      { withCredentials: true }
    );
  }

  confirmarProrrogaLinea(solicitudUuid: string, lineaUuid: string): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/confirmar-prorroga`,
      {},
      { withCredentials: true }
    );
  }

  rechazarProrrogaLinea(solicitudUuid: string, lineaUuid: string): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/rechazar-prorroga`,
      {},
      { withCredentials: true }
    );
  }

  /** Colaborador solicita devolución: la línea pasa a devolucion_solicitada. */
  solicitarDevolucionLinea(
    solicitudUuid: string,
    lineaUuid: string,
    payload: DevolverLineaApi
  ): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/devolver`,
      payload,
      { withCredentials: true }
    );
  }

  /** Bodega confirma recepción física: cierra el préstamo y libera el artículo. */
  confirmarDevolucionLinea(solicitudUuid: string, lineaUuid: string): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/confirmar-devolucion`,
      {},
      { withCredentials: true }
    );
  }

  /** Bodega rechaza la devolución: la línea vuelve a entregada (En uso). */
  rechazarDevolucionLinea(solicitudUuid: string, lineaUuid: string): Observable<SolicitudApi> {
    return this.http.post<SolicitudApi>(
      `${this.baseUrl}/${solicitudUuid}/lineas/${lineaUuid}/rechazar-devolucion`,
      {},
      { withCredentials: true }
    );
  }

  listarMovimientosRecientes(opts: {
    agenciaUuid: string;
    limit?: number;
  }): Observable<MovimientoRecienteApi[]> {
    const params: Record<string, string> = {
      agencia_uuid: opts.agenciaUuid,
    };
    if (opts.limit != null) {
      params['limit'] = String(opts.limit);
    }
    return this.http.get<MovimientoRecienteApi[]>(`${this.baseUrl}/movimientos-recientes`, {
      params,
      withCredentials: true,
    });
  }

  /** Descarga el documento PDF de una solicitud (registra auditoría en backend). */
  descargarDocumento(solicitudUuid: string): Observable<Blob> {
    return this.http.get(`${this.baseUrl}/${solicitudUuid}/documento`, {
      responseType: 'blob',
      withCredentials: true,
    });
  }

  /** Reporte global PDF de movimientos (filtros opcionales de agencia/estado). */
  descargarReporte(opts?: {
    agenciaUuid?: string | null;
    estados?: string[] | null;
  }): Observable<Blob> {
    let params = new HttpParams();
    const agencia = opts?.agenciaUuid?.trim();
    if (agencia) {
      params = params.set('agencia_uuid', agencia);
    }
    for (const estado of opts?.estados ?? []) {
      const e = estado?.trim();
      if (e) {
        params = params.append('estado', e);
      }
    }
    return this.http.get(`${this.baseUrl}/reporte`, {
      params,
      responseType: 'blob',
      withCredentials: true,
    });
  }
}
