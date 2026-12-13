export type LoginRole = "bodeguero" | "usuario";

export type BackendRole = string;

export interface AuthCookieResponse {
  token_type: string;
  detail: string;
}

export interface UsuarioMe {
  uuid: string;
  nombre: string;
  correo: string;
  /** Algunos endpoints devuelven `rol`, otros `rol_nombre`. */
  rol?: string;
  rol_nombre?: string;
  rol_codigo?: string;
  agencia_uuid: string | null;
  /** Nombre real de la agencia asignada (viene de /me vía BD). */
  agencia_nombre?: string | null;
  agencia_codigo?: string | null;
  bodega_uuid: string | null;
  debe_cambiar_password?: boolean;
  /** Ficha de líder activa. Null/ausente = no dirige ninguna cuadrilla. */
  lider_uuid?: string | null;
}

export interface JwtAccessPayload {
  sub: string;
  rol: BackendRole;
  exp: number;
  type: "access";
}

/** Cambio de contraseña del usuario autenticado (la actual nunca sale del servidor). */
export interface ChangePasswordPayload {
  password_actual: string;
  password_nueva: string;
}

/** Nombre y correo que el usuario puede editar en Configuración → Perfil. */
export interface PerfilUpdatePayload {
  nombre: string;
  correo: string;
}
