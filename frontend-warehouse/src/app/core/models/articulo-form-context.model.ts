import { Categoria } from './categoria.model';

/** Contexto que el padre resuelve una vez y el modal consume — sin re-preguntar tenant. */
export interface ArticuloFormContext {
  agenciaUuid: string;
  agenciaNombre: string;
  /** Caso A: categoría fijada por sección del sidebar. */
  categoriaUuid?: string;
  categoriaNombre?: string;
  /** Caso B: lista ya cargada para el sidebar (sin HTTP extra). */
  categoriasDisponibles?: Categoria[];
}
