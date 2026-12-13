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
  /** Ficha de líder activa, si la tiene. */
  lider_uuid?: string | null;
  /** Equipo del que es integrante. Nulo en un líder: puede dirigir varios. */
  cuadrilla_uuid?: string | null;
  cuadrilla_nombre?: string | null;
}

/**
 * El equipo viaja con la cuenta: el backend guarda las dos cosas o ninguna.
 * Nombre para crear uno (solo líderes) o uuid para uno que ya existe.
 */
interface EquipoDeUsuarioPayload {
  cuadrilla_nombre?: string;
  cuadrilla_uuid?: string;
}

/** Alineado con UsuarioCreate del backend — activo no va en POST. */
export interface UsuarioCreatePayload extends EquipoDeUsuarioPayload {
  nombre: string;
  correo: string;
  password: string;
  rol_uuid: string;
  agencia_uuid: string;
}

export interface UsuarioUpdatePayload extends EquipoDeUsuarioPayload {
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
