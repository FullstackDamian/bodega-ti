import { EstadoSolicitud } from '../models/solicitud.model';

/**
 * Qué significa «pendiente de bodega». Una sola definición, tres consumidores.
 *
 * POR QUÉ EXISTE ESTE FICHERO. La misma pregunta —«¿cuántas cosas esperan que
 * bodega haga algo?»— se respondía en tres sitios y daba tres números:
 *
 *     badge del carril     solo `pendiente`                        (1 estado)
 *     campana              sin `aprobada`                          (3 estados)
 *     filtro «pendientes»  los cuatro                              (4 estados)
 *
 * Quien decidía veía un número en el carril y otro en la campana sobre lo
 * mismo. Y no era la primera vez: el comentario que vivía junto a la lista de
 * la campana contaba que `extension_solicitada` ya se había quedado fuera antes
 * —el líder pedía una prórroga y bodega solo se enteraba si entraba a mirar— y
 * se arregló allí, en un sitio de los tres. `aprobada` seguía faltando en dos.
 *
 * Tres listas copiadas se desincronizan siempre; es cuestión de tiempo. Esta es
 * la misma doctrina que el proyecto aplica en el backend —derivar, no
 * duplicar— traída al frontend.
 *
 * POR QUÉ LOS CUATRO. El criterio no es «está sin terminar», es **la pelota
 * está en el tejado de bodega**:
 *
 *     pendiente              hay que aprobarla o rechazarla
 *     aprobada               está aprobada y hay que ENTREGARLA
 *     devolucion_solicitada  el equipo vuelve y hay que recibirlo
 *     extension_solicitada   hay una prórroga esperando decisión
 *
 * `aprobada` es el que se caía y el menos evidente: parece resuelto porque ya
 * se decidió, pero el equipo sigue en la estantería y alguien lo espera. El
 * endpoint que la mueve a `entregada` exige rol de bodega, así que la acción
 * pendiente es de bodega igual que las otras tres.
 *
 * Lo que NO entra: `entregada`, `devuelta` y `rechazada` ya no esperan a nadie.
 */
export const ESTADOS_PENDIENTES_DE_BODEGA: ReadonlySet<string> = new Set([
  'pendiente',
  'aprobada',
  'devolucion_solicitada',
  'extension_solicitada',
]);

/** ¿Esta línea espera que bodega haga algo? Tolera nulos y mayúsculas. */
export function esperaDecisionDeBodega(
  estado: EstadoSolicitud | string | null | undefined,
): boolean {
  return ESTADOS_PENDIENTES_DE_BODEGA.has((estado ?? '').toLowerCase());
}
