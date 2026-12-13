import { HttpClient, HttpHeaders } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { Observable } from "rxjs";
import { environment } from "../../../environments/environment";
import {
  AuthCookieResponse,
  ChangePasswordPayload,
  PerfilUpdatePayload,
  UsuarioMe,
} from "../models/auth.model";

@Injectable({ providedIn: "root" })
export class AuthApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/v1/auth`;

  login(
    correo: string,
    password: string,
    rememberSession: boolean,
  ): Observable<AuthCookieResponse> {
    const body = new URLSearchParams();
    body.set("username", correo);
    body.set("password", password);

    return this.http.post<AuthCookieResponse>(
      `${this.baseUrl}/login?remember_session=${rememberSession}`,
      body.toString(),
      {
        withCredentials: true,
        headers: new HttpHeaders({
          "Content-Type": "application/x-www-form-urlencoded",
        }),
      },
    );
  }

  refresh(): Observable<AuthCookieResponse> {
    return this.http.post<AuthCookieResponse>(
      `${this.baseUrl}/refresh`,
      {},
      { withCredentials: true },
    );
  }

  me(): Observable<UsuarioMe> {
    return this.http.get<UsuarioMe>(`${this.baseUrl}/me`, {
      withCredentials: true,
    });
  }

  logout(): Observable<{ detail: string }> {
    return this.http.post<{ detail: string }>(
      `${this.baseUrl}/logout`,
      {},
      { withCredentials: true },
    );
  }

  changePassword(
    payload: ChangePasswordPayload,
  ): Observable<{ detail: string }> {
    return this.http.post<{ detail: string }>(
      `${this.baseUrl}/change-password`,
      payload,
      { withCredentials: true },
    );
  }

  actualizarPerfil(payload: PerfilUpdatePayload): Observable<UsuarioMe> {
    return this.http.put<UsuarioMe>(`${this.baseUrl}/me`, payload, {
      withCredentials: true,
    });
  }
}
