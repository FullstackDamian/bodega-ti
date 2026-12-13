export type EstadoSolicitud =
  | 'pendiente'
  | 'aprobada'
  | 'rechazada'
  | 'entregada'
  | 'extension_solicitada'
  | 'devolucion_solicitada'
  | 'devuelta'
  | 'cancelada';

export interface Solicitud {
  id: string;
  equipoId: string;
  solicitante: string;
  correo: string;
  departamento: string;
  motivo: string;
  fechaSolicitud: string;
  /** Null en asignaciones permanentes: no tienen «hasta cuándo». */
  fechaNecesaria: string | null;
  fechaEntrega?: string;
  fechaDevolucionPrevista?: string;
  fechaDevolucionReal?: string;
  estado: EstadoSolicitud;
  entregadoA?: string;
  observaciones?: string;
  referencia?: string;
  /** Datos de la solicitud de devolución del colaborador. */
  motivoDevolucion?: string;
  comentariosDevolucion?: string;
  /** Previews en data URL (mock local hasta API de adjuntos). */
  imagenesDevolucion?: string[];
  devolucionSolicitadaEn?: string;
  /** Se marcó alerta de atraso (campanita + correo). */
  atrasoNotificadoEn?: string;
  creadoEn: string;
  actualizadoEn: string;
}

export interface SolicitudDevolucionPayload {
  motivoDevolucion: string;
  comentariosDevolucion?: string;
  imagenesDevolucion: string[];
}

export const ESTADOS_SOLICITUD: { value: EstadoSolicitud; label: string }[] = [
  { value: 'pendiente', label: 'Pendiente' },
  { value: 'aprobada', label: 'Aprobada' },
  { value: 'rechazada', label: 'Rechazada' },
  { value: 'entregada', label: 'En préstamo' },
  { value: 'extension_solicitada', label: 'Prórroga solicitada' },
  { value: 'devolucion_solicitada', label: 'Devolución solicitada' },
  { value: 'devuelta', label: 'Devuelta' },
  { value: 'cancelada', label: 'Cancelada' },
];

export const MOTIVOS_DEVOLUCION: ReadonlyArray<{ value: string; label: string }> = [
  { value: 'fin_periodo', label: 'Fin del período de uso asignado' },
  { value: 'ya_no_necesario', label: 'Ya no se requiere el equipo' },
  { value: 'falla', label: 'Equipo con falla o daño' },
  { value: 'cambio_proyecto', label: 'Cambio de proyecto / asignación' },
  { value: 'otro', label: 'Otro motivo' },
];
