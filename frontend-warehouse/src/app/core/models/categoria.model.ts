export interface Categoria {
  uuid: string;
  nombre: string;
}

export interface Subcategoria {
  uuid: string;
  nombre: string;
  categoria_uuid: string;
  agencia_uuid: string | null;
}
