# Diccionario — `bodega_ti.articulo.uuid_relacion`

Código de kit que une un equipo padre (p. ej. iMac) con sus accesorios (cargador, mouse, teclado).

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid_relacion` | UUID NULL | Mismo valor en el padre y en cada accesorio del kit. `NULL` = artículo suelto. |

**Reglas**

- Lo genera el backend al guardar `incluidos` con UUID de artículos reales. El cliente no lo envía.
- El padre guarda en `incluidos` el UUID de cada accesorio (un slot por tipo).
- Los accesorios no llevan incluidos (o «no aplica»).
- No es un estado de inventario: el estado sigue siendo Disponible / Reservado / En uso.
- La solicitud no guarda esta columna: se lee del artículo de cada línea.
- Aprobar o rechazar una línea del kit aplica a las demás líneas **pendientes** del mismo kit en esa solicitud (equipo + cargador, etc.). El rechazo las pasa a No disponible; la aprobación las deja Reservadas hasta la entrega.

**Vista:** `bodega_ti.v_articulo_busqueda` expone `uuid_relacion`.

**Índice:** `idx_articulo_uuid_relacion` (parcial, `WHERE uuid_relacion IS NOT NULL`).
