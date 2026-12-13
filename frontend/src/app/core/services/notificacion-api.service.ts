import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';

/**
 * Un aviso tal y como lo guarda el servidor.
 *
 * **No trae el texto**, y es deliberado: trae el `tipo` y los datos con los
 * que la pantalla compone la frase. Guardar la redacción en la base
 * congelaría el vocabulario del día en que se escribió la fila — y este
 * proyecto ya renombró «cuadrilla» a «equipo» una vez.
 */
export interface NotificacionApi {
  uuid: string;
  tipo:
    | 'aprobacion'
    | 'rechazo'
    | 'recordatorio_devolucion'
    | 'vencimiento'
    | 'prorroga_aprobada'
    | 'prorroga_rechazada'
    | 'devolucion_rechazada'
    | 'devolucion_confirmada'
    | 'traspaso_aprobado'
    | 'traspaso_rechazado';
  fecha_envio: string;
  /** null = sin leer. Es lo que cuenta la burbuja. */
  fecha_leida: string | null;
  solicitud_detalle_uuid: string;
  solicitud_uuid: string;
  referencia: string | null;
  articulo_codigo: string | null;
  articulo_nombre: string | null;
  /** Dónde está la línea AHORA. El aviso cuenta lo que pasó; esto dice si
   *  sigue siendo actual. */
  estado_actual: string | null;
}

export interface ResumenNotificaciones {
  sin_leer: number;
  items: NotificacionApi[];
}

/**
 * La campana, contra el servidor.
 *
 * Cada usuario ve solo la suya: ninguna ruta acepta un `usuario_uuid`, el
 * backend lo toma de la sesión. Por eso aquí no hay nada que filtrar ni que
 * poder pedir mal.
 */
@Injectable({ providedIn: 'root' })
export class NotificacionApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/notificaciones`;

  listar(opts: { incluirLeidas?: boolean; limite?: number } = {}): Observable<ResumenNotificaciones> {
    let params = new HttpParams();
    if (opts.incluirLeidas === false) params = params.set('incluir_leidas', 'false');
    if (opts.limite) params = params.set('limite', String(opts.limite));
    return this.http.get<ResumenNotificaciones>(this.baseUrl, { params });
  }

  marcarLeida(uuid: string): Observable<{ detail: string }> {
    return this.http.post<{ detail: string }>(`${this.baseUrl}/${uuid}/leida`, {});
  }

  marcarTodasLeidas(): Observable<{ detail: string; cambiadas: number }> {
    return this.http.post<{ detail: string; cambiadas: number }>(
      `${this.baseUrl}/leidas`,
      {},
    );
  }
}
