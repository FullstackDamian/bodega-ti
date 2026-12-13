# Diccionario — asignación de equipos a miembros

Segundo nivel de custodia: bodega presta a un **líder** (`solicitud_detalle`) y el
líder reparte esos equipos entre las **personas** de su cuadrilla (`asignacion`).

Cierra la problemática inicial nº 3 del documento técnico («no se sabía quién
tenía el artículo retirado») para el caso de los líderes de equipo: hasta ahora
la trazabilidad terminaba en quien recibía de bodega, que con el rol
`team_leader` es el líder y no el portador final.

**Script:** `database/01_esquema.sql`

---

## `bodega_ti.lider`

Usuario habilitado para recibir equipos de bodega y repartirlos en su cuadrilla.

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid` | UUID PK | Identificador del registro |
| `usuario_uuid` | UUID UNIQUE FK → `usuario` | Usuario que actúa como líder. UNIQUE: lo es una sola vez |
| `activo` | BOOL, default true | Baja lógica |
| `fecha_creacion` | TIMESTAMPTZ | Alta del registro |

**Reglas**

- La agencia **no** se guarda aquí: se lee de `usuario.agencia_uuid`. Duplicarla
  permitiría que ambas discrepen, que es el patrón que produjo la fuga entre
  agencias corregida en los endpoints de lectura.
- `ON DELETE RESTRICT` hacia `usuario`: no se borra un usuario que es líder.

## `bodega_ti.cuadrilla`

Grupo de personas a cargo de un líder. Un líder puede tener varias.

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid` | UUID PK | Identificador del registro |
| `lider_uuid` | UUID FK → `lider` | Líder responsable |
| `nombre` | VARCHAR(120) | Nombre de la cuadrilla |
| `activa` | BOOL, default true | Baja lógica |
| `fecha_creacion` | TIMESTAMPTZ | Alta del registro |

**Reglas**

- **Un líder por cuadrilla, pero un líder puede llevar varias.** Cuando un líder
  deja el cargo, otro absorbe su cuadrilla y queda a cargo de las dos. Por eso
  `lider_uuid` no es único aquí.
- **La absorción cambia una sola columna.** `POST /cuadrillas/{uuid}/traspasar`,
  solo admin, actualiza `lider_uuid` y nada más. Los integrantes no se mueven y
  conservan los equipos que tienen: personas y asignaciones cuelgan de la
  cuadrilla, no del líder, así que la derivación las reacomoda solas.
- **Los préstamos NO se traspasan.** `solicitud.usuario_uuid` sigue siendo quien
  los pidió, que es lo que dice el acta de entrega firmada; cambiarlo dejaría el
  papel contradiciendo al sistema. Quién responde hoy se **deriva**: el líder de
  la cuadrilla del integrante que tiene el equipo, y si la línea no lleva
  integrante, el solicitante. Así los avisos llegan a quien puede actuar aunque
  el solicitante ya no esté.
- **Una cuadrilla no cambia de agencia.** El traspaso a un líder de otra agencia
  se rechaza con 409: arrastraría a los integrantes y a sus equipos fuera de la
  agencia donde bodega los prestó.
- Se llama `cuadrilla` y no `equipo` a propósito: en este dominio «equipo»
  significa equipo computacional, y la colisión haría ilegible cualquier
  consulta que junte ambos conceptos.
- Sin columna `cantidad_integrantes`: se calcula con `COUNT` sobre `persona`.
  Un contador guardado se desincroniza en cuanto alguien entra o sale.

## `bodega_ti.persona`

Ficha del miembro de una cuadrilla. No hace falta que tenga cuenta; si la
tiene, es una Team Member y `usuario_uuid` las une.

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid` | UUID PK | Identificador del registro |
| `cuadrilla_uuid` | UUID FK → `cuadrilla` | Cuadrilla a la que pertenece |
| `nombre` | VARCHAR(160) | Nombre del miembro |
| `rut` | VARCHAR(20) NULL | Identificador para actas de entrega. Único entre los no nulos |
| `correo` | VARCHAR(160) NULL | Avisos y actas. No habilita login |
| `cargo` | VARCHAR(120) NULL | Cargo o función |
| `activo` | BOOL, default true | Baja lógica |
| `fecha_creacion` | TIMESTAMPTZ | Alta del registro |

**Reglas**

- La agencia se deriva por `cuadrilla → lider → usuario`. No se guarda aquí.
- Una persona pertenece a **una sola** cuadrilla. Si el negocio necesitara varias,
  hace falta tabla puente (decidir antes de cargar datos).
- `usuario_uuid` (UNIQUE, FK → `usuario`): la cuenta Team Member de esa persona.
  Nulo si no entra a la aplicación. Con cuenta, nombre y correo salen de ella.
- Índice `ux_persona_correo_activa`: un correo solo puede estar en una ficha
  activa, es decir, en un equipo a la vez.
- Con artículos sin cerrar se cambia de cuadrilla, pero no de agencia.
- Índice `ux_persona_rut` parcial (`WHERE rut IS NOT NULL`): permite fichas sin
  RUT sin bloquear el alta.

## `bodega_ti.tipo_asignacion`

Catálogo de **tipos**. Alimenta el selector del formulario cuando el líder
elige qué tipo de asignación quiere. **No es el ciclo de vida** de la asignación.

Se llama `tipo` y no `estado` a propósito: «estado» responde a cómo está algo y
cambia con el tiempo; «tipo» responde a qué es y no cambia. Una asignación
permanente no *está* permanente: *es* permanente. Además la columna que consume
estos valores ya se llama `solicitud_detalle.tipo_asignacion`.

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid` | UUID PK | Identificador del registro |
| `codigo` | VARCHAR(40) UNIQUE | `permanente`, `por_tiempo` |
| `nombre` | VARCHAR(80) | Etiqueta visible |
| `descripcion` | TEXT NULL | Explicación de la modalidad |

**Reglas**

- Los `codigo` coinciden exactamente con los valores que admite
  `ck_solicitud_detalle_tipo_asignacion` y con las constantes de
  `app/schemas/asignacion.py`. Un solo vocabulario en los tres sitios, así que
  el formulario y la base no pueden divergir.
- No hay una FK desde `asignacion`: duplicaría lo que ya dice `fecha_retorno_lider`,
  y una fila podría quedar «retornada» sin fecha de retorno.

## `bodega_ti.asignacion`

Hecho: entrega de un equipo prestado a una persona de la cuadrilla.

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `uuid` | UUID PK | Identificador del registro |
| `solicitud_detalle_uuid` | UUID FK → `solicitud_detalle` | **Línea de préstamo**, no el artículo |
| `persona_uuid` | UUID FK → `persona` | Quién tiene el equipo |
| `fecha_asignacion` | TIMESTAMPTZ | Cuándo se le entregó |
| `fecha_retorno_lider` | TIMESTAMPTZ NULL | `NULL` = asignación activa |
| `descripcion` | TEXT NULL | Detalle del reparto |
| `observaciones` | TEXT NULL | Notas de estado o incidencias |

**Reglas**

- **Ancla en `solicitud_detalle`, no en `articulo`.** La línea ya trae artículo,
  líder, agencia y fechas, así que es imposible asignar algo que el líder no
  tenga en custodia. Apuntando a `articulo`, la asignación sobreviviría a la
  devolución y se mezclaría con el siguiente préstamo del mismo equipo.
- La línea debe estar en estado `entregada` para poder asignar.
- Índice `ux_asignacion_activa` (parcial, `WHERE fecha_retorno_lider IS NULL`):
  un mismo préstamo no puede estar en dos manos a la vez. La regla la impone
  Postgres, no un `if` en Python — mismo criterio que `reservar_articulo`.
- El estado **no se guarda**: se deduce de `fecha_retorno_lider IS NULL`. Ni
  bandera ni FK a catálogo — cualquiera de las dos sería una segunda fuente de
  verdad que podría contradecir a la fecha.
- La **modalidad** tampoco se guarda aquí: se lee de la línea de préstamo
  (`solicitud_detalle.tipo_asignacion`). Repetirla permitiría que una asignación
  dijera «permanente» sobre una línea por tiempo.
- No se devuelve a bodega una línea con asignación activa: primero hay que
  registrar el retorno al líder.
- No se da de baja una persona con asignaciones activas.

**Roles:** lectura `admin` / `bodeguero` (su agencia) / el propio líder.
Escritura del reparto: el **líder** dueño de la cuadrilla, y `admin`.

---

## `bodega_ti.solicitud_detalle.persona_uuid` (columna añadida)

Integrante para quien el líder pidió el equipo.

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `persona_uuid` | UUID NULL FK → `persona` | Destinatario previsto. `NULL` = pedido sin integrante |

**Reglas**

- Va en la **línea** y no en la cabecera: un mismo pedido puede llevar tres
  equipos para tres personas distintas.
- Se indica **al solicitar**, no después de recibir el equipo.
- El backend valida que la persona pertenezca a una cuadrilla del líder que
  solicita. Sin esa validación, un líder podría pedir a nombre del integrante
  de otro.
- `NULL` permitido: líneas anteriores a la migración, y `admin` / `bodeguero`
  que piden para sí mismos sin pasar por una cuadrilla.
- Al **entregar**, el backend crea la fila de `asignacion` con esta persona, en
  la misma transacción. En el caso normal el líder no da ningún paso extra.
- El destinatario previsto (`persona_uuid`) y quien tiene el equipo hoy
  (`asignacion`) pueden dejar de coincidir si el líder reasigna. Por eso son
  dos datos y no uno.

**Modalidad y estados:** `tipo_asignacion` va en la línea porque decide si al
entregar se exige fecha de devolución, y eso ocurre **antes** de que exista
ninguna fila de `asignacion`. La asignación no tiene máquina de estados propia:
está activa mientras `fecha_retorno_lider` sea nula.
