# Diccionario — `bodega_ti.agencia_config`

Configuración operativa **por agencia** (plazos, límite de equipos en solicitud, mail de confirmación).

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid` | UUID PK | Identificador del registro |
| `agencia_uuid` | UUID UNIQUE FK → `agencia` | Agencia dueña de la config |
| `plazo_maximo_dias` | INT (1–365), default 30 | Tope de días para `fecha_necesaria` / duración máxima |
| `alerta_vencimiento_dias` | INT (0–90), default 7 | Días previos al vencimiento para alertas / KPI «por vencer» |
| `max_equipos_por_solicitud` | INT (1–20), default 3 | Máximo de artículos (líneas) en un POST cabecera+líneas |
| `notificar_confirmacion_mail` | BOOL, default true | Si el usuario/cliente recibe confirmación por correo |
| `actualizado_en` | TIMESTAMPTZ | Última actualización |

**Roles:** lectura `admin` / `bodeguero` / `colaborador` (su agencia). Escritura `admin` / `bodeguero` (bodeguero solo su agencia).

**Script:** `database/01_esquema.sql`
