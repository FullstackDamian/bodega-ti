import { HttpClient, HttpParams } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { Observable, catchError, of } from "rxjs";
import { environment } from "../../../environments/environment";
import {
  SugerenciaDireccion,
  Ubicacion,
} from "../models/ubicacion.model";

@Injectable({ providedIn: "root" })
export class DireccionAutocompleteService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/ubicaciones`;

  sugerir(query: string): Observable<SugerenciaDireccion[]> {
    const q = query.trim();
    if (q.length < 3) return of([]);

    const params = new HttpParams().set("q", q);
    return this.http
      .get<SugerenciaDireccion[]>(`${this.baseUrl}/sugerencias`, {
        params,
        withCredentials: true,
      })
      .pipe(catchError(() => of([])));
  }

  /** Texto de BD → coordenadas para mapa dinámico en el frontend. */
  resolver(texto: string): Observable<Ubicacion | null> {
    const q = texto.trim();
    if (q.length < 3) return of(null);

    const params = new HttpParams().set("q", q);
    return this.http
      .get<Ubicacion | null>(`${this.baseUrl}/resolver`, {
        params,
        withCredentials: true,
      })
      .pipe(catchError(() => of(null)));
  }
}
