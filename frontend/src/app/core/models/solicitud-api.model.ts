import type { TipoAsignacion } from './persona.model';

export type EstadoSolicitudApi =
  | 'pendiente'
  | 'aprobada'
  | 'rechazada'
  | 'entregada'
  | 'devolucion_solicitada'
  | 'devuelta'
  | 'vencida'
  | string;

export interface LineaSolicitudCreateApi {
  articulo_uuid: string;
  subcategoria_uuid?: string | null;
  /**
   * Integrante para quien se pide. Ausente o null = el líder lo pide para él.
   * Va por línea, no en la cabecera: el formulario recoge el valor una vez y lo
   * propaga, pero bodega entrega línea por línea y los kits se expanden a varias.
   */
  persona_uuid?: string | null;
  /** 'por_tiempo' (préstamo con plazo) o 'permanente'. Por defecto por_tiempo. */
  tipo_asignacion?: TipoAsignacion;
  /** Renovación: qué asignación viene a reemplazar esta línea. */
  /** Qué LÍNEA reemplaza. Lo canónico: existe tanto si el equipo lo tiene un
   *  integrante como si se quedó con el líder, que no tiene custodia. */
  reemplaza_linea_uuid?: string | null;
  reemplaza_asignacion_uuid?: string | null;
  /** Qué pasa con el equipo viejo. Obligatorio si hay renovación. */
  destino_equipo_reemplazado?: 'devolver' | 'reasignar' | null;
  /** A qué integrante pasa el equipo viejo. Obligatorio si es 'reasignar'. */
  reasignar_a_persona_uuid?: string | null;
}

export interface SolicitudCreateApi {
  /** Null cuando todas las líneas son permanentes: no tienen «hasta cuándo». */
  fecha_necesaria: string | null;
  motivo?: string | null;
  departamento?: string | null;
  notas_adicionales?: string | null;
  articulos: LineaSolicitudCreateApi[];
}

export interface LineaSolicitudApi {
  uuid: string;
  articulo_uuid: string;
  articulo_codigo?: string | null;
  articulo_nombre?: string | null;
  articulo_numero_serie?: string | null;
  estado_nombre: EstadoSolicitudApi;
  fecha_evaluacion?: string | null;
  fecha_entrega?: string | null;
  fecha_devolucion_prevista?: string | null;
  fecha_devolucion_efectiva?: string | null;
  fecha_devolucion_real?: string | null;
  dias_prestamo?: number;
  dias_prorroga?: number;
  fecha_extension_solicitada?: string | null;
  motivo_extension?: string | null;
  vencida?: boolean;
  bodeguero_uuid?: string | null;
}

export interface SolicitudApi {
  uuid: string;
  referencia: string;
  usuario_uuid: string;
  usuario_nombre?: string | null;
  agencia_uuid: string;
  fecha_solicitud: string;
  fecha_necesaria: string | null;
  motivo?: string | null;
  departamento?: string | null;
  notas_adicionales?: string | null;
  lineas: LineaSolicitudApi[];
}

/** Vista plana: una card = una línea (mis movimientos / cola bodega). */
export interface LineaColaApi {
  linea_uuid: string;
  solicitud_uuid: string;
  referencia: string;
  usuario_uuid: string;
  usuario_nombre: string;
  usuario_correo: string;
  agencia_uuid: string;
  fecha_solicitud: string;
  fecha_necesaria: string | null;
  motivo?: string | null;
  departamento?: string | null;
  notas_adicionales?: string | null;
  articulo_uuid: string;
  articulo_codigo: string;
  articulo_nombre: string;
  articulo_numero_serie?: string | null;
  estado_nombre: EstadoSolicitudApi;
  fecha_evaluacion?: string | null;
  fecha_entrega?: string | null;
  fecha_devolucion_prevista?: string | null;
  fecha_devolucion_efectiva?: string | null;
  fecha_devolucion_real?: string | null;
  dias_prestamo?: number;
  dias_prorroga?: number;
  fecha_extension_solicitada?: string | null;
  motivo_extension?: string | null;
  motivo_devolucion?: string | null;
  comentarios_devolucion?: string | null;
  vencida?: boolean;
  /** 'por_tiempo' o 'permanente'. Ausente en datos antiguos = por_tiempo. */
  tipo_asignacion?: TipoAsignacion;
  /** Integrante destinatario. Null = el líder lo pidió para sí mismo. */
  persona_uuid?: string | null;
  persona_nombre?: string | null;
  /** Quién tiene el equipo AHORA, derivado de la custodia viva.
   *
   *  No es `persona_nombre`: ese dice para quién se PIDIÓ y se congela al
   *  levantar la solicitud. Tras un traspaso dejaban de coincidir y las
   *  pantallas seguían nombrando al primero.
   *
   *  null = ningún integrante lo tiene: está con el líder, o no ha salido de
   *  bodega todavía. Cuál de las dos cosas lo dice el estado de la línea. */
  poseedor_nombre?: string | null;
  /** Con valor = esta línea reemplaza un equipo que ya está fuera. */
  /** Qué LÍNEA reemplaza. Lo canónico: existe tanto si el equipo lo tiene un
   *  integrante como si se quedó con el líder, que no tiene custodia. */
  reemplaza_linea_uuid?: string | null;
  reemplaza_asignacion_uuid?: string | null;
  destino_equipo_reemplazado?: 'devolver' | 'reasignar' | null;
  reasignar_a_persona_uuid?: string | null;
  reasignar_a_persona_nombre?: string | null;
  /** Qué equipo se renueva y de quién era. */
  renueva_persona_nombre?: string | null;
  renueva_articulo_codigo?: string | null;
  renueva_articulo_nombre?: string | null;
  /** Accesorio de kit: aprobar/rechazar solo desde el padre. */
  es_accesorio_kit?: boolean;
  /** S/N del equipo padre cuando es accesorio de kit. */
  kit_padre_numero_serie?: string | null;
  /** Rutas públicas de evidencia fotográfica de devolución. */
  imagenes_devolucion?: string[];
}

/** KPIs de Movimientos (conteo de líneas por agencia). */
export interface ResumenSolicitudesApi {
  activas: number;
  por_vencer: number;
  vencidas: number;
  devueltas: number;
  /** Asignaciones permanentes vigentes. Aparte: no vencen, solo se acumulan. */
  permanentes_activas?: number;
}

export interface EntregarLineaApi {
  /** Null en permanentes: no tienen plazo. El backend rechaza la fecha ahí. */
  fecha_devolucion_prevista: string | null;
}

/** Nueva fecha destino; el backend calcula dias_prorroga. */
export interface ProrrogarLineaApi {
  fecha_extension_solicitada: string;
  motivo_extension?: string | null;
}

/** Pedido de devolución: motivo obligatorio; fotos opcionales. */
export interface DevolverLineaApi {
  imagenes: string[];
  motivo: string;
  comentarios?: string | null;
}
