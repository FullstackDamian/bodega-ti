# Diccionario — `bodega_ti.estado`

Catálogo de **estado operativo** del artículo en bodega (Disponibles, Reservado, En uso, …).

## `estado`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid_estado` | UUID PK | Identificador |
| `estado` | TEXT | Etiqueta visible (`Disponibles`, `En uso`, …) |
| `codigo` | TEXT | Slug estable para API/UI (`disponibles`, `en_uso`, …) |
| `color` | TEXT | Fondo del badge en UI (hex) |
| `texto_color` | TEXT | Color del texto del badge (hex) |

**API:** `GET /api/v1/estados` — incluye `color` y `texto_color`.

Los listados de artículo propagan `estado_color` / `estado_texto_color` desde el JOIN con esta tabla.
