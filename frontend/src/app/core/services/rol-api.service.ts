import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';
import { RolApi } from '../models/usuario-admin.model';

@Injectable({ providedIn: 'root' })
export class RolApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/roles`;

  listar(): Observable<RolApi[]> {
    return this.http.get<RolApi[]>(this.baseUrl, { withCredentials: true });
  }
}
