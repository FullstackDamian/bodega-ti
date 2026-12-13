export type PortalNotificacionTipo = 'atraso' | 'info' | 'devolucion';

export interface PortalNotificacion {
  id: string;
  tipo: PortalNotificacionTipo;
  titulo: string;
  mensaje: string;
  solicitudId?: string;
  /** La LÍNEA de la que habla el aviso. El API la manda desde siempre
   *  (`solicitud_detalle_uuid`) y aquí se tiraba: sin ella, pulsar el aviso
   *  solo podía llevarte a la pantalla, no a la tarjeta. */
  lineaId?: string;
  leida: boolean;
  correoEnviado: boolean;
  creadoEn: string;
}
