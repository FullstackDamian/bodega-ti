import { HttpClient } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { Observable } from "rxjs";
import { environment } from "../../../environments/environment";
import { EstadoInicialArticulo } from "../models/estado-inicial.model";

@Injectable({ providedIn: "root" })
export class EstadoInicialApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/estados-iniciales`;

  listar(): Observable<EstadoInicialArticulo[]> {
    return this.http.get<EstadoInicialArticulo[]>(this.baseUrl, {
      withCredentials: true,
    });
  }
}
