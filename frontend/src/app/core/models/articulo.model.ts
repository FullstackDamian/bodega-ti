export type ArticuloJsonMap = Record<string, string | boolean | number | null>;

export interface Articulo {
  uuid: string;
  codigo: string;
  nombre: string;
  numero_serie: string | null;
  subcategoria_uuid: string;
  subcategoria_nombre?: string | null;
  categoria_nombre?: string | null;
  agencia_nombre?: string | null;
  /** Foto del equipo; null/vacío = recuadro vacío en ficha. */
  imagen_url?: string | null;
  bodega_uuid: string;
  agencia_uuid: string;
  uuid_estado: string;
  estado_nombre: string;
  estado_codigo?: string;
  estado_color?: string | null;
  estado_texto_color?: string | null;
  uuid_estado_inicial_articulo?: string | null;
  estado_inicial_nombre?: string | null;
  estado_inicial_color?: string | null;
  estado_inicial_texto_color?: string | null;
  fecha_creacion: string;
  /** Quien TIENE el equipo: el integrante si lo tiene, el líder si no. */
  asignado_a?: string | null;
  /** El líder al que bodega se lo prestó. Se conserva aparte para poder
   *  mostrar la cadena completa y para que el buscador encuentre por ambos. */
  lider_nombre?: string | null;
  /** `'por_tiempo' | 'permanente'`. Un permanente no vence: su
   *  `fecha_devolucion_prevista` es null a propósito, no por falta de dato. */
  tipo_asignacion?: string | null;
  fecha_devolucion_prevista?: string | null;
  aprobado_por?: string | null;
  marca?: string;
  modelo?: string;
  /** Fecha `YYYY-01-01` o null. */
  anio?: string | null;
  color?: string;
  especificacion?: ArticuloJsonMap;
  condiciones?: ArticuloJsonMap;
  incluidos?: ArticuloJsonMap;
  uuid_relacion?: string | null;
  kit_padre_uuid?: string | null;
  kit_padre_nombre?: string | null;
}

/** Fila de GET /articulos/busqueda (vista enriquecida, sin JSON de ficha). */
export interface ArticuloBusqueda {
  articulo_uuid: string;
  codigo: string;
  nombre: string;
  numero_serie: string | null;
  marca: string;
  modelo: string;
  anio: string | null;
  anio_numero: number | null;
  color: string;
  fecha_creacion: string;
  agencia_uuid: string;
  agencia_nombre: string;
  agencia_codigo: string | null;
  bodega_uuid: string;
  bodega_nombre: string;
  categoria_uuid: string;
  categoria_nombre: string;
  subcategoria_uuid: string;
  subcategoria_nombre: string;
  uuid_estado: string;
  estado_nombre: string;
  estado_codigo?: string;
  estado_color?: string | null;
  estado_texto_color?: string | null;
  uuid_estado_inicial_articulo?: string | null;
  estado_inicial_nombre?: string | null;
  estado_inicial_color?: string | null;
  estado_inicial_texto_color?: string | null;
  uuid_relacion?: string | null;
  kit_padre_uuid?: string | null;
  kit_padre_nombre?: string | null;
  imagen_url?: string | null;
  asignado_a?: string | null;
  lider_nombre?: string | null;
  tipo_asignacion?: string | null;
  fecha_devolucion_prevista?: string | null;
  aprobado_por?: string | null;
}

export interface ArticuloCreatePayload {
  /** Si se omite, el backend genera el código interno automáticamente. */
  codigo?: string | null;
  nombre: string;
  /** Serie física obligatoria. */
  numero_serie: string;
  subcategoria_uuid: string;
  bodega_uuid: string;
  agencia_uuid: string;
  uuid_estado: string;
  uuid_estado_inicial_articulo: string;
  marca?: string | null;
  modelo?: string | null;
  anio?: string | null;
  color?: string | null;
  especificacion?: ArticuloJsonMap;
  condiciones?: ArticuloJsonMap;
  incluidos?: ArticuloJsonMap;
  /** Data URL opcional; se guarda en public/images/articulos (no en BD). */
  imagen?: string | null;
}

export interface ArticuloUpdatePayload {
  nombre: string;
  subcategoria_uuid: string;
  bodega_uuid: string;
  agencia_uuid: string;
  uuid_estado: string;
  uuid_estado_inicial_articulo: string;
  marca?: string | null;
  modelo?: string | null;
  anio?: string | null;
  color?: string | null;
  especificacion?: ArticuloJsonMap;
  condiciones?: ArticuloJsonMap;
  incluidos?: ArticuloJsonMap;
  /** Data URL = nueva foto; "" = quitar; omitir = no cambiar. */
  imagen?: string | null;
}

/** Convierte fila de búsqueda en Articulo de listado (ficha JSON vacía). */
export function articuloDesdeBusqueda(row: ArticuloBusqueda): Articulo {
  return {
    uuid: row.articulo_uuid,
    codigo: row.codigo,
    nombre: row.nombre,
    numero_serie: row.numero_serie,
    subcategoria_uuid: row.subcategoria_uuid,
    subcategoria_nombre: row.subcategoria_nombre,
    categoria_nombre: row.categoria_nombre,
    agencia_nombre: row.agencia_nombre,
    bodega_uuid: row.bodega_uuid,
    agencia_uuid: row.agencia_uuid,
    uuid_estado: row.uuid_estado,
    estado_nombre: row.estado_nombre,
    estado_codigo: row.estado_codigo,
    estado_color: row.estado_color ?? null,
    estado_texto_color: row.estado_texto_color ?? null,
    uuid_estado_inicial_articulo: row.uuid_estado_inicial_articulo ?? null,
    estado_inicial_nombre: row.estado_inicial_nombre ?? null,
    estado_inicial_color: row.estado_inicial_color ?? null,
    estado_inicial_texto_color: row.estado_inicial_texto_color ?? null,
    fecha_creacion: row.fecha_creacion,
    marca: row.marca,
    modelo: row.modelo,
    anio: row.anio,
    color: row.color,
    especificacion: {},
    condiciones: {},
    incluidos: {},
    uuid_relacion: row.uuid_relacion,
    kit_padre_uuid: row.kit_padre_uuid,
    kit_padre_nombre: row.kit_padre_nombre,
    imagen_url: row.imagen_url ?? null,
    asignado_a: row.asignado_a ?? null,
    lider_nombre: row.lider_nombre ?? null,
    tipo_asignacion: row.tipo_asignacion ?? null,
    fecha_devolucion_prevista: row.fecha_devolucion_prevista ?? null,
    aprobado_por: row.aprobado_por ?? null,
  };
}
