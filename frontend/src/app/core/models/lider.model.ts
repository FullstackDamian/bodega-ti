/**
 * Usuario habilitado para recibir equipos de bodega y repartirlos en su
 * cuadrilla. Es el escalón intermedio de la custodia:
 *
 *     bodega ──préstamo──▶ líder ──asignación──▶ integrante
 *
 * No es un rol: el rol vive en `usuario.rol_codigo`. Ser líder es una ficha
 * aparte, y por eso un `team_leader` puede existir sin poder hacer nada hasta
 * que el admin lo habilita.
 */
export interface LiderApi {
  uuid: string;
  usuario_uuid: string;
  activo: boolean;
  /** Resueltos por JOIN en el backend; no hace falta cruzar con usuarios. */
  usuario_nombre?: string | null;
  usuario_correo?: string | null;
  agencia_uuid?: string | null;
  agencia_codigo?: string | null;
  /** Cuántas dirige, para mostrar. Calculado con COUNT, nunca guardado. */
  cantidad_cuadrillas: number;
  /** Cuántas puede usar: una archivada no admite gente. Es el que decide si al
   *  reactivarlo hay que darle una. */
  cantidad_cuadrillas_activas: number;
}

/**
 * Alta de líder. Nace con al menos una cuadrilla, y hay **dos formas** de
 * dársela: crearle una nueva (`cuadrilla_nombre`) o trasladarle una que ya
 * existe (`cuadrilla_uuid`).
 *
 * La segunda es la normal cuando alguien entra a dirigir un equipo en marcha.
 * Sin ella habría que inventar una de relleno, traspasarle la buena y archivar
 * la inventada — tres pasos para dejar basura en la base.
 *
 * Exactamente una de las dos, y solo al crear. Al reactivar sobran ambas.
 */
export interface LiderCreatePayload {
  usuario_uuid: string;
  cuadrilla_nombre?: string | null;
  cuadrilla_uuid?: string | null;
}
