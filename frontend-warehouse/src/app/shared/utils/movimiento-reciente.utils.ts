import { MovimientoRecienteApi } from '../../core/models/movimiento-reciente.model';
import { etiquetaSerie, tituloArticuloSolicitud } from './articulo-display.utils';

export interface MovimientoRecienteView {
  id: string;
  solicitudUuid: string;
  referencia: string;
  articuloCodigo: string;
  articuloNumeroSerie: string;
  articuloNombre: string;
  usuarioNombre: string;
  estadoNombre: string;
  fechaMovimiento: string;
  fechaSolicitud: string | null;
  fechaEvaluacion: string | null;
  fechaEntrega: string | null;
  fechaDevolucionReal: string | null;
  /** Etiqueta del campo fecha según estado (aprobación, rechazo, etc.). */
  fechaLabel: string;
  /** ISO de la fecha relevante al estado actual. */
  fechaDetalle: string | null;
  titulo: string;
  subtitulo: string;
  tiempo: string;
  monto: string;
  positivo: boolean;
  icono: 'entrega' | 'devolucion' | 'solicitud';
}

export function mapearMovimientoReciente(m: MovimientoRecienteApi): MovimientoRecienteView {
  const estado = m.estado_nombre.trim().toLowerCase();
  const titulo = tituloArticuloSolicitud(
    m.articulo_nombre?.trim() || 'Equipo',
    m.articulo_numero_serie,
  );
  const { label: fechaLabel, iso: fechaDetalle } = resolverFechaDetalle(m);
  const tiempo = tiempoRelativo(fechaDetalle || m.fecha_movimiento);
  const base = {
    id: m.uuid,
    solicitudUuid: m.solicitud_uuid,
    referencia: m.referencia,
    articuloCodigo: m.articulo_codigo,
    articuloNumeroSerie: etiquetaSerie(m.articulo_numero_serie),
    articuloNombre: m.articulo_nombre,
    usuarioNombre: m.usuario_nombre,
    estadoNombre: m.estado_nombre,
    fechaMovimiento: m.fecha_movimiento,
    fechaSolicitud: m.fecha_solicitud ?? null,
    fechaEvaluacion: m.fecha_evaluacion ?? null,
    fechaEntrega: m.fecha_entrega ?? null,
    fechaDevolucionReal: m.fecha_devolucion_real ?? null,
    fechaLabel,
    fechaDetalle,
    titulo,
    tiempo,
  };

  if (estado === 'entregada') {
    return {
      ...base,
      subtitulo: `Entrega · ${m.usuario_nombre}`,
      monto: 'En uso',
      positivo: false,
      icono: 'entrega',
    };
  }
  if (estado === 'devuelta') {
    return {
      ...base,
      subtitulo: `Devolución · ${m.usuario_nombre}`,
      monto: 'Devuelto',
      positivo: true,
      icono: 'devolucion',
    };
  }
  if (estado === 'aprobada') {
    return {
      ...base,
      subtitulo: `${m.usuario_nombre}`,
      monto: 'Aprobada',
      positivo: true,
      icono: 'solicitud',
    };
  }
  if (estado === 'rechazada') {
    return {
      ...base,
      subtitulo: `${m.usuario_nombre}`,
      monto: 'Rechazada',
      positivo: false,
      icono: 'solicitud',
    };
  }
  if (estado === 'devolucion_solicitada') {
    return {
      ...base,
      subtitulo: `Devolución pedida · ${m.usuario_nombre}`,
      monto: 'Por recibir',
      positivo: false,
      icono: 'devolucion',
    };
  }
  return {
    ...base,
    subtitulo: m.usuario_nombre,
    monto: estado === 'pendiente' ? 'Pendiente' : capitalizarEstado(m.estado_nombre),
    positivo: false,
    icono: 'solicitud',
  };
}

/** Fecha y etiqueta según el estado del movimiento. */
export function resolverFechaDetalle(m: MovimientoRecienteApi): {
  label: string;
  iso: string | null;
} {
  const estado = m.estado_nombre.trim().toLowerCase();
  switch (estado) {
    case 'aprobada':
      return {
        label: 'Fecha de aprobación',
        iso: m.fecha_evaluacion ?? m.fecha_movimiento ?? null,
      };
    case 'rechazada':
      return {
        label: 'Fecha de rechazo',
        iso: m.fecha_evaluacion ?? m.fecha_movimiento ?? null,
      };
    case 'entregada':
      return {
        label: 'Fecha de entrega',
        iso: m.fecha_entrega ?? m.fecha_movimiento ?? null,
      };
    case 'devuelta':
      return {
        label: 'Fecha de devolución',
        iso: m.fecha_devolucion_real ?? m.fecha_movimiento ?? null,
      };
    case 'devolucion_solicitada':
      return {
        label: 'Fecha de entrega',
        iso: m.fecha_entrega ?? m.fecha_movimiento ?? null,
      };
    case 'pendiente':
      return {
        label: 'Fecha de solicitud',
        iso: m.fecha_solicitud ?? m.fecha_movimiento ?? null,
      };
    default:
      return {
        label: 'Fecha',
        iso: m.fecha_movimiento ?? m.fecha_evaluacion ?? m.fecha_solicitud ?? null,
      };
  }
}

export function capitalizarEstado(estado: string): string {
  const t = estado.trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1).replace(/_/g, ' ') : estado;
}

export function tiempoRelativo(iso: string): string {
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) return '—';
  const diffMs = Date.now() - fecha.getTime();
  const min = Math.floor(diffMs / 60_000);
  if (min < 1) return 'Hace un momento';
  if (min < 60) return min === 1 ? 'Hace 1 min' : `Hace ${min} min`;
  const horas = Math.floor(min / 60);
  if (horas < 24) return horas === 1 ? 'Hace 1 h' : `Hace ${horas} h`;
  const dias = Math.floor(horas / 24);
  if (dias === 1) return 'Ayer';
  if (dias < 7) return `Hace ${dias} días`;
  return fecha.toLocaleDateString('es-CL', { day: 'numeric', month: 'short' });
}

export function fechaMovimientoAbsoluta(iso: string | null | undefined): string {
  if (!iso) return '—';
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) return '—';
  return fecha.toLocaleString('es-CL', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/** dd/MM/yyyy en zona local (solo fecha; evita shift UTC en `YYYY-MM-DD`). */
export function formatFechaDmY(value: string | null | undefined): string {
  if (!value) return '—';
  const trimmed = value.trim();
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(trimmed);
  if (dateOnly) {
    const [, y, m, d] = dateOnly;
    return `${d}/${m}/${y}`;
  }
  const fecha = new Date(trimmed);
  if (Number.isNaN(fecha.getTime())) return '—';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${pad(fecha.getDate())}/${pad(fecha.getMonth() + 1)}/${fecha.getFullYear()}`;
}

/** dd/MM/yyyy hh:mm a. m./p. m. en zona local. */
export function formatFechaHoraDmY(value: string | null | undefined): string {
  if (!value) return '—';
  const trimmed = value.trim();
  // Si viene solo fecha (sin hora), no inventar 00:00.
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) {
    return formatFechaDmY(trimmed);
  }
  const fecha = new Date(trimmed);
  if (Number.isNaN(fecha.getTime())) return '—';
  const pad = (n: number) => String(n).padStart(2, '0');
  const horas24 = fecha.getHours();
  const ampm = horas24 >= 12 ? 'PM' : 'AM';
  const horas12 = horas24 % 12 || 12;
  return (
    `${pad(fecha.getDate())}/${pad(fecha.getMonth() + 1)}/${fecha.getFullYear()}` +
    ` ${horas12}:${pad(fecha.getMinutes())} ${ampm}`
  );
}

export function detalleMovimientoReciente(m: MovimientoRecienteView): string {
  switch (m.estadoNombre.trim().toLowerCase()) {
    case 'pendiente':
      return 'Solicitud en cola de revisión por bodega.';
    case 'aprobada':
      return 'Solicitud aprobada. Pendiente de entrega física del equipo.';
    case 'rechazada':
      return 'Solicitud rechazada. El movimiento quedó cerrado.';
    case 'entregada':
      return 'Equipo entregado y en circulación.';
    case 'devolucion_solicitada':
      return 'El colaborador pidió devolución; pendiente de recepción en bodega.';
    case 'devuelta':
      return 'Devolución confirmada. Movimiento cerrado.';
    case 'vencida':
      return 'Préstamo vencido registrado en el historial.';
    default:
      return `Estado actual: ${capitalizarEstado(m.estadoNombre)}.`;
  }
}
