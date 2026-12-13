export type BackendUserRole = string;

export interface UsuarioApi {
  uuid: string;
  nombre: string;
  correo: string;
  rol_nombre: string;
  rol_codigo?: string;
  rol_uuid?: string;
  agencia_uuid: string | null;
  bodega_uuid: string | null;
  activo: boolean;
}

/** Alineado con UsuarioCreate del backend — activo no va en POST. */
export interface UsuarioCreatePayload {
  nombre: string;
  correo: string;
  password: string;
  rol_uuid: string;
  agencia_uuid: string;
}

export interface UsuarioUpdatePayload {
  nombre: string;
  correo: string;
  rol_uuid: string;
  agencia_uuid: string;
  activo: boolean;
}

export interface AgenciaApi {
  uuid: string;
  nombre: string;
  codigo: string;
  activa: boolean;
}

/** Parámetros operativos por agencia (plazos, límite de equipos, mail). */
export interface AgenciaConfigApi {
  agencia_uuid: string;
  plazo_maximo_dias: number;
  alerta_vencimiento_dias: number;
  max_equipos_por_solicitud: number;
  notificar_confirmacion_mail: boolean;
}

export interface AgenciaConfigUpdatePayload {
  plazo_maximo_dias: number;
  alerta_vencimiento_dias: number;
  max_equipos_por_solicitud: number;
  notificar_confirmacion_mail: boolean;
}

export interface RolApi {
  uuid: string;
  nombre: string;
  codigo?: string;
  descripcion: string | null;
}
