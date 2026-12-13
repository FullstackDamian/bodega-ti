export interface MovimientoRecienteApi {
  uuid: string;
  solicitud_uuid: string;
  referencia: string;
  articulo_codigo: string;
  articulo_nombre: string;
  articulo_numero_serie?: string | null;
  usuario_nombre: string;
  estado_nombre: string;
  fecha_movimiento: string;
  fecha_solicitud?: string | null;
  fecha_evaluacion?: string | null;
  fecha_entrega?: string | null;
  fecha_devolucion_real?: string | null;
}
