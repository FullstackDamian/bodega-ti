export interface Categoria {
  uuid: string;
  nombre: string;
  /** Trazo de su icono propio. Sin él se usa el que sale de su nombre. */
  icono?: string | null;
}

export interface Subcategoria {
  uuid: string;
  nombre: string;
  categoria_uuid: string;
  agencia_uuid: string | null;
}
