/**
 * Traspaso de un equipo entre integrantes de una cuadrilla.
 *
 * Es lo mismo que hace una renovación con destino «reasignar», pero sin equipo
 * nuevo de por medio: aparece al desvincular a alguien y pasar sus equipos a
 * otra persona. Como no hay línea de solicitud que aprobar, la petición viaja
 * en su propia tabla y bodega la evalúa aparte.
 */
export interface ReasignacionApi {
  uuid: string;
  solicitud_detalle_uuid: string;
  persona_origen_uuid: string;
  persona_destino_uuid: string;
  asignacion_origen_uuid: string;
  /** Custodia que nace al aprobar. Null mientras esté pendiente o si se rechazó. */
  asignacion_destino_uuid?: string | null;
  motivo?: string | null;
  fecha_solicitud: string;
  /** Las fechas SON el estado: sin ninguna de las dos, está pendiente. */
  fecha_aprobacion?: string | null;
  fecha_rechazo?: string | null;
  bodeguero_uuid?: string | null;
  comentario_bodega?: string | null;

  persona_origen_nombre?: string | null;
  persona_destino_nombre?: string | null;
  persona_destino_cargo?: string | null;
  /**
   * Equipos que el destinatario tiene YA. Es el dato con el que bodega decide:
   * si no tiene nada, el traspaso cubre una necesidad; si ya tiene, lo probable
   * es que el equipo deba volver a bodega.
   */
  persona_destino_equipos?: number;
  articulo_uuid?: string | null;
  articulo_codigo?: string | null;
  articulo_nombre?: string | null;
  articulo_numero_serie?: string | null;
  solicitud_referencia?: string | null;
  cuadrilla_nombre?: string | null;
  lider_uuid?: string | null;
  lider_nombre?: string | null;
  solicitud_uuid?: string | null;
  /** Accesorio de kit: se resuelve con el equipo principal, nunca por separado. */
  es_accesorio_kit?: boolean;
  agencia_uuid?: string | null;
}

/** Mismo criterio que el backend: la ausencia de fechas es «pendiente». */
export function reasignacionPendiente(r: ReasignacionApi): boolean {
  return !r.fecha_aprobacion && !r.fecha_rechazo;
}

export function estadoReasignacion(
  r: ReasignacionApi,
): 'pendiente' | 'aprobada' | 'rechazada' {
  if (r.fecha_aprobacion) return 'aprobada';
  if (r.fecha_rechazo) return 'rechazada';
  return 'pendiente';
}
