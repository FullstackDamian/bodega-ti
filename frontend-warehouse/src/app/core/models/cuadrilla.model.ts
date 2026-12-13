/** Grupo de personas a cargo de un líder. La crea el admin y se la asigna. */
export interface CuadrillaApi {
  uuid: string;
  lider_uuid: string;
  nombre: string;
  activa: boolean;
  /** Calculado en el backend con COUNT; nunca guardado. */
  cantidad_integrantes: number;
  lider_nombre?: string | null;
  agencia_uuid?: string | null;
}
