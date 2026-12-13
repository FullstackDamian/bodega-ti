export interface CategoriaArbolSubcategoriaNode {
  sub_categoria: string;
  subcategoria_uuid: string;
}

export interface CategoriaArbolCategoriaNode {
  categoria: string;
  categoria_uuid: string;
  sub_categoria: CategoriaArbolSubcategoriaNode[];
}

export interface CategoriaArbolBodegaRow {
  bodegas: string;
  bodega_uuid: string;
}

export interface CategoriaArbolResponse {
  bodegas: CategoriaArbolBodegaRow[];
  categorias_bodegas: CategoriaArbolCategoriaNode[];
}

export interface ArbolBodegaOption {
  nombre: string;
  bodegaUuid: string;
}
