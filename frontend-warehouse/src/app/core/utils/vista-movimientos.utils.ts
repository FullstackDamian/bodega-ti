/** Las cinco pestañas de «Mis movimientos». */
export type VistaMovimientos =
  | 'pendientes'
  | 'aprobadas'
  | 'rechazadas'
  | 'activas'
  | 'historial';

export const VISTAS_MOVIMIENTOS: readonly VistaMovimientos[] = [
  'pendientes',
  'aprobadas',
  'rechazadas',
  'activas',
  'historial',
];

/**
 * En qué pestaña vive cada estado. Una sola tabla, leída en las dos
 * direcciones.
 *
 * HACIA ADELANTE la usan los cinco filtros de la pantalla: cada pestaña es
 * «las líneas cuyo estado cae aquí», en vez de cinco listas de estados
 * escritas a mano.
 *
 * HACIA ATRÁS la usa la campana. Al pulsar un aviso hay que abrir la tarjeta
 * de esa línea, y para eso primero hay que estar en la pestaña que la contiene:
 * se conoce el estado y se necesita la pestaña.
 *
 * Con dos listas separadas —una para pintar, otra para navegar— un estado
 * nuevo entraría en una y no en la otra, y el aviso llevaría a una pestaña
 * donde su línea no está. Es el mismo fallo que `cola-bodega.utils.ts` vino a
 * cerrar, y por eso aquí se escribe una sola vez.
 *
 * Lo que NO aparece aquí no sale en ninguna pestaña, y es deliberado: un
 * estado desconocido se queda fuera en vez de colarse en «historial» por
 * descarte y ensuciar la cuenta.
 */
const VISTA_DE_ESTADO: Readonly<Record<string, VistaMovimientos>> = {
  pendiente: 'pendientes',
  aprobada: 'aprobadas',
  rechazada: 'rechazadas',
  entregada: 'activas',
  devolucion_solicitada: 'activas',
  extension_solicitada: 'activas',
  devuelta: 'historial',
  vencida: 'historial',
};

/** La pestaña donde se ve una línea con ese estado, o `null` si no se ve. */
export function vistaDeEstado(
  estado: string | null | undefined,
): VistaMovimientos | null {
  return VISTA_DE_ESTADO[(estado ?? '').toLowerCase()] ?? null;
}

/** ¿Es `v` una de las cinco pestañas? Para validar lo que llega por la URL. */
export function esVistaMovimientos(v: string | null): v is VistaMovimientos {
  return v !== null && (VISTAS_MOVIMIENTOS as readonly string[]).includes(v);
}
