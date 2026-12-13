export interface Categoria {
  uuid: string;
  nombre: string;
  /** Icono que le hayan subido. Sin él se usa el que sale de su nombre. */
  icono_url?: string | null;
}

export interface Subcategoria {
  uuid: string;
  nombre: string;
  categoria_uuid: string;
  agencia_uuid: string | null;
}
