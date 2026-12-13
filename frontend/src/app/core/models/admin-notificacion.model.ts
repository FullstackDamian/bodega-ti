export type AdminNotificacionTipo = 'solicitud' | 'devolucion';

export interface AdminNotificacion {
  id: string;
  tipo: AdminNotificacionTipo;
  titulo: string;
  mensaje: string;
  solicitudUuid: string;
  lineaUuid: string;
  agenciaUuid: string;
  leida: boolean;
  creadoEn: string;
}
