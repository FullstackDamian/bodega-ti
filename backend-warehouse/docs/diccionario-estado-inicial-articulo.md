# Diccionario — `bodega_ti.estado_inicial_articulo`

Catálogo de **estado de ingreso** del artículo (condición al dar de alta). No reemplaza `bodega_ti.estado` (Disponibles / Reservado / En uso / …).

## `estado_inicial_articulo`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid_estado_inicial_articulo` | UUID PK | Identificador |
| `estado_inicial_articulo` | TEXT | Label de catálogo (`nuevo`, `sellado`, `reacondicionado`, `usado`, …) |
| `color` | TEXT | Fondo del badge en UI (hex, ej. `#ecfdf5`) |
| `texto_color` | TEXT | Color del texto del badge (hex, ej. `#10b981`) |
| `created_at` | TIMESTAMPTZ | Alta del valor |

## `articulo.uuid_estado_inicial_articulo`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid_estado_inicial_articulo` | UUID NULL FK | Estado inicial elegido al crear/editar. NULL en artículos anteriores al campo. |

**Roles:** lectura `admin` / `bodeguero` / `colaborador`. El alta de artículo exige un valor del catálogo.

**API:** `GET /api/v1/estados-iniciales`
