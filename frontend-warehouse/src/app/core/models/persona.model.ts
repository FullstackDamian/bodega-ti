/** Integrante de una cuadrilla. Puede tener cuenta propia (Team Member) o no. */
export interface PersonaApi {
  uuid: string;
  cuadrilla_uuid: string;
  nombre: string;
  rut?: string | null;
  correo?: string | null;
  cargo?: string | null;
  activo: boolean;
  cuadrilla_nombre?: string | null;
  lider_uuid?: string | null;
  agencia_uuid?: string | null;
  /** Equipos que tiene en la mano ahora mismo. */
  asignaciones_activas: number;
  /** Su cuenta, si tiene. Entonces nombre y correo salen de ella. */
  usuario_uuid?: string | null;
}

/** Modalidad de la línea. Los códigos coinciden con el catálogo del backend. */
export type TipoAsignacion = 'por_tiempo' | 'permanente';

export interface TipoAsignacionApi {
  uuid: string;
  codigo: TipoAsignacion;
  nombre: string;
  descripcion?: string | null;
}

/** Etiqueta del desplegable: «Ana Rojas · Diseñadora». */
export function etiquetaPersona(p: PersonaApi): string {
  return p.cargo ? `${p.nombre} · ${p.cargo}` : p.nombre;
}

/**
 * Un equipo en manos de un integrante, con su ficha resuelta.
 *
 * El backend trae los datos del artículo ya unidos: el líder despliega varias
 * filas seguidas y una llamada por artículo convertiría la pantalla en N+1.
 */
export interface AsignacionApi {
  /** Estado de la LINEA, no de la custodia. Lo usa la ficha para saber si el
   *  equipo va camino de bodega. */
  estado_linea?: string | null;
  /** A quien espera pasar, si hay un traspaso sin resolver. */
  traspaso_pendiente_a?: string | null;
  uuid: string;
  solicitud_detalle_uuid: string;
  persona_uuid: string;
  fecha_asignacion?: string | null;
  /** Con fecha = el integrante ya devolvió el equipo al líder. */
  fecha_retorno_lider?: string | null;
  descripcion?: string | null;
  observaciones?: string | null;
  persona_nombre?: string | null;
  cuadrilla_uuid?: string | null;
  lider_uuid?: string | null;
  agencia_uuid?: string | null;

  articulo_uuid?: string | null;
  articulo_codigo?: string | null;
  articulo_nombre?: string | null;
  articulo_numero_serie?: string | null;
  articulo_marca?: string | null;
  articulo_modelo?: string | null;
  /** Columna date en la tabla: llega como fecha completa, se muestra el año. */
  articulo_anio?: string | null;
  articulo_color?: string | null;
  articulo_especificacion?: Record<string, string>;
  articulo_condiciones?: Record<string, string>;
  articulo_estado?: string | null;
  articulo_estado_color?: string | null;
  articulo_estado_texto_color?: string | null;
  categoria_nombre?: string | null;
  subcategoria_nombre?: string | null;
  /** Accesorio de kit: se renueva y se devuelve con el equipo principal. */
  es_accesorio_kit?: boolean;

  tipo_asignacion?: TipoAsignacion | null;
  solicitud_referencia?: string | null;
  fecha_entrega?: string | null;
  /** Null en permanentes: no vencen. */
  fecha_devolucion_efectiva?: string | null;
}

/**
 * Equipo en manos del líder, sin integrante que lo tenga.
 *
 * Los nombres de los campos del artículo coinciden con los de `AsignacionApi` a
 * propósito: la pantalla pinta la misma ficha venga de una custodia o del
 * líder. Lo que no comparte es la identidad —aquí no hay asignación— y por eso
 * no son el mismo tipo.
 */
export interface ArticuloDelLiderApi {
  /** A quién espera pasar, si hay un traspaso sin resolver. Null lo normal.
   *  Mientras vive, el equipo está DE PASO por las manos del líder: no es suyo
   *  para devolverlo, y hacerlo dejaba el traspaso sin salida. */
  traspaso_pendiente_a?: string | null;
  /** De qué integrante viene, si alguno lo tuvo. No dice dónde está AHORA —eso
   *  el sistema no lo sabe hasta que bodega lo recibe—, dice de dónde vino. */
  venia_de?: string | null;
  solicitud_detalle_uuid: string;
  solicitud_referencia?: string | null;
  agencia_uuid?: string | null;
  estado_linea?: string | null;
  tipo_asignacion?: TipoAsignacion | null;
  fecha_entrega?: string | null;
  fecha_devolucion_efectiva?: string | null;

  articulo_uuid?: string | null;
  articulo_codigo?: string | null;
  articulo_nombre?: string | null;
  articulo_numero_serie?: string | null;
  articulo_marca?: string | null;
  articulo_modelo?: string | null;
  articulo_anio?: string | null;
  articulo_color?: string | null;
  articulo_especificacion?: Record<string, string>;
  articulo_condiciones?: Record<string, string>;
  articulo_estado?: string | null;
  articulo_estado_color?: string | null;
  articulo_estado_texto_color?: string | null;
  categoria_nombre?: string | null;
  subcategoria_nombre?: string | null;
  es_accesorio_kit?: boolean;
}

/**
 * Lo que la ficha necesita para pintarse, venga de donde venga.
 *
 * `AsignacionApi` y `ArticuloDelLiderApi` comparten todos estos campos; lo que
 * cambia es la identidad y si se puede renovar. Un solo tipo para la plantilla
 * evita mantener dos bloques de HTML diciendo lo mismo.
 */
export interface FichaEquipo {
  /** Identidad estable para `track`. */
  clave: string;
  /** La custodia, si la hay. Un equipo en manos del líder no tiene ninguna:
   *  su tenencia se deriva de que ningún integrante lo tenga. */
  asignacion?: AsignacionApi;
  /** En qué punto está la línea: `entregada`, `devolucion_solicitada`… La
   *  ficha lo necesita para no ofrecer acciones que ya están en marcha. */
  estado_linea?: string | null;
  /** A quién espera pasar. Solo en los equipos del líder, y solo si hay un
   *  traspaso esperando a bodega. */
  traspaso_pendiente_a?: string | null;
  /** De qué integrante viene, si alguno lo tuvo. No dice dónde está AHORA —eso
   *  el sistema no lo sabe hasta que bodega lo recibe—, dice de dónde vino. */
  venia_de?: string | null;
  articulo_codigo?: string | null;
  articulo_nombre?: string | null;
  articulo_numero_serie?: string | null;
  articulo_marca?: string | null;
  articulo_modelo?: string | null;
  articulo_anio?: string | null;
  articulo_color?: string | null;
  articulo_especificacion?: Record<string, string>;
  articulo_estado?: string | null;
  articulo_estado_color?: string | null;
  articulo_estado_texto_color?: string | null;
  categoria_nombre?: string | null;
  subcategoria_nombre?: string | null;
  es_accesorio_kit?: boolean;
  tipo_asignacion?: TipoAsignacion | null;
  solicitud_referencia?: string | null;
  fecha_entrega?: string | null;
  fecha_devolucion_efectiva?: string | null;
}

export function fichaDeAsignacion(a: AsignacionApi): FichaEquipo {
  return {
    clave: a.uuid,
    asignacion: a,
    // Los mismos tres que rellena `fichaDeArticuloDelLider`. Estuvieron solo
    // alli, y como la pantalla pinta las dos fichas con la MISMA plantilla, los
    // avisos que dependen de ellos aparecian en las tarjetas del lider y no en
    // las de los integrantes. No fallaba nada: decia menos de lo que sabia.
    // Lo caza ahora la prueba que compara las claves de los dos mapeadores.
    //
    // `venia_de` no se rellena aqui y es correcto: dice de que integrante
    // VINO el equipo, y en la ficha de ese mismo integrante no significa nada.
    estado_linea: a.estado_linea,
    traspaso_pendiente_a: a.traspaso_pendiente_a ?? null,
    venia_de: null,
    articulo_codigo: a.articulo_codigo,
    articulo_nombre: a.articulo_nombre,
    articulo_numero_serie: a.articulo_numero_serie,
    articulo_marca: a.articulo_marca,
    articulo_modelo: a.articulo_modelo,
    articulo_anio: a.articulo_anio,
    articulo_color: a.articulo_color,
    articulo_especificacion: a.articulo_especificacion,
    articulo_estado: a.articulo_estado,
    articulo_estado_color: a.articulo_estado_color,
    articulo_estado_texto_color: a.articulo_estado_texto_color,
    categoria_nombre: a.categoria_nombre,
    subcategoria_nombre: a.subcategoria_nombre,
    es_accesorio_kit: a.es_accesorio_kit,
    tipo_asignacion: a.tipo_asignacion,
    solicitud_referencia: a.solicitud_referencia,
    fecha_entrega: a.fecha_entrega,
    fecha_devolucion_efectiva: a.fecha_devolucion_efectiva,
  };
}

export function fichaDeArticuloDelLider(a: ArticuloDelLiderApi): FichaEquipo {
  return {
    clave: a.solicitud_detalle_uuid,
    // Sin custodia, y no es un hueco: el líder no es `persona`, así que su
    // tenencia se deriva de que ningún integrante tenga el equipo.
    //
    // «Renovar» SÍ aplica aquí. Dejó de depender de la custodia cuando la
    // renovación pasó a apuntar a la LÍNEA —que existe en los dos casos— en
    // lugar de a la asignación. Quien renueva toma `clave`, que arriba es
    // precisamente el uuid de esa línea.
    asignacion: undefined,
    estado_linea: a.estado_linea,
    traspaso_pendiente_a: a.traspaso_pendiente_a ?? null,
    venia_de: a.venia_de ?? null,
    articulo_codigo: a.articulo_codigo,
    articulo_nombre: a.articulo_nombre,
    articulo_numero_serie: a.articulo_numero_serie,
    articulo_marca: a.articulo_marca,
    articulo_modelo: a.articulo_modelo,
    articulo_anio: a.articulo_anio,
    articulo_color: a.articulo_color,
    articulo_especificacion: a.articulo_especificacion,
    articulo_estado: a.articulo_estado,
    articulo_estado_color: a.articulo_estado_color,
    articulo_estado_texto_color: a.articulo_estado_texto_color,
    categoria_nombre: a.categoria_nombre,
    subcategoria_nombre: a.subcategoria_nombre,
    es_accesorio_kit: a.es_accesorio_kit,
    tipo_asignacion: a.tipo_asignacion,
    solicitud_referencia: a.solicitud_referencia,
    fecha_entrega: a.fecha_entrega,
    fecha_devolucion_efectiva: a.fecha_devolucion_efectiva,
  };
}
