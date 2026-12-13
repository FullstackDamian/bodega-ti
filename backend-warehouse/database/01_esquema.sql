-- BodegaTI: estructura completa de la base de datos.
--
-- Crea dos esquemas:
--   bodega_ti  las tablas, índices y vistas de la aplicación
--   central    una tabla mínima de agencias que la aplicación consulta
--
-- Se ejecuta en una base VACÍA, como script completo, con cualquier cliente
-- (DBeaver, DataGrip, pgAdmin, psql). Necesita PostgreSQL 14 o superior y un
-- usuario que sea dueño de la base. Va en una transacción: si algo falla, no
-- queda nada a medias.
--
-- Después: 02_catalogos.sql (obligatorio) y 03_datos_demo.sql (opcional).

BEGIN;

CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;

CREATE SCHEMA bodega_ti;
CREATE SCHEMA central;

CREATE TABLE central.agency_configuration (
    uuid_agency uuid PRIMARY KEY,
    agency text NOT NULL
);

-- ----------------------------------------------------------------------
-- Organización y catálogo
-- ----------------------------------------------------------------------

CREATE TABLE bodega_ti.agencia (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    nombre text NOT NULL,
    codigo text NOT NULL,
    activa boolean DEFAULT true NOT NULL,
    CONSTRAINT agencia_pkey PRIMARY KEY (uuid),
    CONSTRAINT agencia_codigo_key UNIQUE (codigo)
);

CREATE TABLE bodega_ti.agencia_config (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    agencia_uuid uuid NOT NULL,
    plazo_maximo_dias integer DEFAULT 30 NOT NULL,
    alerta_vencimiento_dias integer DEFAULT 7 NOT NULL,
    max_equipos_por_solicitud integer DEFAULT 3 NOT NULL,
    notificar_confirmacion_mail boolean DEFAULT true NOT NULL,
    actualizado_en timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT agencia_config_pkey PRIMARY KEY (uuid),
    CONSTRAINT agencia_config_agencia_uuid_key UNIQUE (agencia_uuid),
    CONSTRAINT agencia_config_alerta_vencimiento_dias_check CHECK (((alerta_vencimiento_dias >= 0) AND (alerta_vencimiento_dias <= 90))),
    CONSTRAINT agencia_config_max_equipos_por_solicitud_check CHECK (((max_equipos_por_solicitud >= 1) AND (max_equipos_por_solicitud <= 20))),
    CONSTRAINT agencia_config_plazo_maximo_dias_check CHECK (((plazo_maximo_dias >= 1) AND (plazo_maximo_dias <= 365))),
    CONSTRAINT agencia_config_agencia_uuid_fkey FOREIGN KEY (agencia_uuid) REFERENCES bodega_ti.agencia(uuid) ON DELETE CASCADE
);

CREATE TABLE bodega_ti.bodega (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    nombre text NOT NULL,
    agencia_uuid uuid NOT NULL,
    activa boolean DEFAULT true NOT NULL,
    direccion text,
    CONSTRAINT bodega_pkey PRIMARY KEY (uuid)
);

CREATE TABLE bodega_ti.categoria (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    nombre text NOT NULL,
    agencia_uuid uuid NOT NULL,
    icono text,
    CONSTRAINT categoria_pkey PRIMARY KEY (uuid),
    CONSTRAINT ck_categoria_icono CHECK (icono ~ '^M[MLZ0-9. ]+Z$' AND length(icono) <= 8000),
    CONSTRAINT categoria_agencia_uuid_fkey FOREIGN KEY (agencia_uuid) REFERENCES bodega_ti.agencia(uuid)
);

CREATE TABLE bodega_ti.subcategoria (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    nombre text NOT NULL,
    categoria_uuid uuid NOT NULL,
    CONSTRAINT subcategoria_pkey PRIMARY KEY (uuid),
    CONSTRAINT subcategoria_categoria_uuid_fkey FOREIGN KEY (categoria_uuid) REFERENCES bodega_ti.categoria(uuid) ON DELETE RESTRICT
);

-- ----------------------------------------------------------------------
-- Usuarios
-- ----------------------------------------------------------------------

CREATE TABLE bodega_ti.rol (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    nombre text NOT NULL,
    descripcion text,
    codigo text NOT NULL,
    CONSTRAINT rol_pkey PRIMARY KEY (uuid),
    CONSTRAINT rol_nombre_key UNIQUE (nombre),
    CONSTRAINT ck_rol_codigo CHECK (codigo IN ('admin', 'bodeguero', 'team_leader', 'team_member'))
);

CREATE TABLE bodega_ti.usuario (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    nombre text NOT NULL,
    correo text NOT NULL,
    rol_uuid uuid NOT NULL,
    agencia_uuid uuid,
    bodega_uuid uuid,
    password_hash text NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    debe_cambiar_password boolean DEFAULT false NOT NULL,
    CONSTRAINT usuario_pkey PRIMARY KEY (uuid),
    CONSTRAINT usuario_correo_key UNIQUE (correo),
    CONSTRAINT usuario_agencia_id_fkey FOREIGN KEY (agencia_uuid) REFERENCES bodega_ti.agencia(uuid) ON DELETE RESTRICT,
    CONSTRAINT usuario_bodega_id_fkey FOREIGN KEY (bodega_uuid) REFERENCES bodega_ti.bodega(uuid) ON DELETE RESTRICT,
    CONSTRAINT usuario_rol_id_fkey FOREIGN KEY (rol_uuid) REFERENCES bodega_ti.rol(uuid) ON DELETE RESTRICT
);

-- ----------------------------------------------------------------------
-- Inventario
-- ----------------------------------------------------------------------

CREATE TABLE bodega_ti.estado (
    uuid_estado uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    estado text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    codigo text NOT NULL,
    color text,
    texto_color text,
    CONSTRAINT estado_pk PRIMARY KEY (uuid_estado)
);

CREATE TABLE bodega_ti.estado_inicial_articulo (
    uuid_estado_inicial_articulo uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    estado_inicial_articulo text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    color text,
    texto_color text,
    CONSTRAINT estado_inicial_articulo_pk PRIMARY KEY (uuid_estado_inicial_articulo)
);

CREATE TABLE bodega_ti.articulo (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    codigo text NOT NULL,
    nombre text NOT NULL,
    numero_serie text,
    bodega_uuid uuid NOT NULL,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    subcategoria_uuid uuid NOT NULL,
    agencia_uuid uuid NOT NULL,
    uuid_estado uuid NOT NULL,
    marca text NOT NULL,
    modelo text NOT NULL,
    anio date,
    color text NOT NULL,
    especificacion jsonb NOT NULL,
    condiciones jsonb NOT NULL,
    incluidos jsonb NOT NULL,
    uuid_relacion uuid,
    uuid_estado_inicial_articulo uuid,
    CONSTRAINT articulo_pkey PRIMARY KEY (uuid),
    CONSTRAINT articulo_codigo_key UNIQUE (codigo),
    CONSTRAINT articulo_numero_serie_key UNIQUE (numero_serie),
    CONSTRAINT articulo_agencia_uuid_fkey FOREIGN KEY (agencia_uuid) REFERENCES bodega_ti.agencia(uuid) ON DELETE RESTRICT,
    CONSTRAINT articulo_bodega_id_fkey FOREIGN KEY (bodega_uuid) REFERENCES bodega_ti.bodega(uuid) ON DELETE RESTRICT,
    CONSTRAINT articulo_estado_uuid_estado_fk FOREIGN KEY (uuid_estado) REFERENCES bodega_ti.estado(uuid_estado),
    CONSTRAINT articulo_subcategoria_uuid_fkey FOREIGN KEY (subcategoria_uuid) REFERENCES bodega_ti.subcategoria(uuid) ON DELETE RESTRICT,
    CONSTRAINT articulo_uuid_estado_inicial_articulo_fkey FOREIGN KEY (uuid_estado_inicial_articulo) REFERENCES bodega_ti.estado_inicial_articulo(uuid_estado_inicial_articulo)
);

-- Foto del artículo. Va en tabla aparte para que los listados no la carguen.
CREATE TABLE bodega_ti.articulo_imagen (
    articulo_uuid uuid NOT NULL,
    contenido bytea NOT NULL,
    version text GENERATED ALWAYS AS (md5(contenido)) STORED NOT NULL,
    CONSTRAINT articulo_imagen_pkey PRIMARY KEY (articulo_uuid),
    CONSTRAINT articulo_imagen_articulo_uuid_fkey FOREIGN KEY (articulo_uuid) REFERENCES bodega_ti.articulo(uuid) ON DELETE CASCADE,
    CONSTRAINT ck_articulo_imagen_peso CHECK (octet_length(contenido) <= 40000),
    CONSTRAINT ck_articulo_imagen_formato CHECK (
        (substring(contenido FROM 1 FOR 4) = '\x52494646'::bytea AND substring(contenido FROM 9 FOR 4) = '\x57454250'::bytea)
        OR substring(contenido FROM 1 FOR 3) = '\xffd8ff'::bytea
    )
);

-- WebP y JPEG ya vienen comprimidos: que la base no intente comprimirlos otra vez.
ALTER TABLE bodega_ti.articulo_imagen ALTER COLUMN contenido SET STORAGE EXTERNAL;

CREATE TABLE bodega_ti.reserva (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    articulo_uuid uuid NOT NULL,
    usuario_uuid uuid NOT NULL,
    reservado_desde timestamp with time zone DEFAULT now() NOT NULL,
    reservado_hasta timestamp with time zone NOT NULL,
    estado text DEFAULT 'activa'::text NOT NULL,
    CONSTRAINT reserva_pkey PRIMARY KEY (uuid),
    CONSTRAINT reserva_estado_check CHECK ((estado = ANY (ARRAY['activa'::text, 'confirmada'::text, 'expirada'::text, 'liberada'::text]))),
    CONSTRAINT reserva_articulo_id_fkey FOREIGN KEY (articulo_uuid) REFERENCES bodega_ti.articulo(uuid) ON DELETE RESTRICT,
    CONSTRAINT reserva_usuario_id_fkey FOREIGN KEY (usuario_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE RESTRICT
);

-- ----------------------------------------------------------------------
-- Líderes y cuadrillas
-- ----------------------------------------------------------------------

CREATE TABLE bodega_ti.lider (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    usuario_uuid uuid NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT lider_pkey PRIMARY KEY (uuid),
    CONSTRAINT lider_usuario_uuid_key UNIQUE (usuario_uuid),
    CONSTRAINT lider_usuario_uuid_fkey FOREIGN KEY (usuario_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE RESTRICT
);

CREATE TABLE bodega_ti.cuadrilla (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    lider_uuid uuid NOT NULL,
    nombre character varying(120) NOT NULL,
    activa boolean DEFAULT true NOT NULL,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cuadrilla_pkey PRIMARY KEY (uuid),
    CONSTRAINT cuadrilla_lider_uuid_fkey FOREIGN KEY (lider_uuid) REFERENCES bodega_ti.lider(uuid) ON DELETE RESTRICT
);

CREATE TABLE bodega_ti.persona (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    cuadrilla_uuid uuid NOT NULL,
    nombre character varying(160) NOT NULL,
    rut character varying(20),
    correo character varying(160),
    cargo character varying(120),
    activo boolean DEFAULT true NOT NULL,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    usuario_uuid uuid,
    CONSTRAINT persona_pkey PRIMARY KEY (uuid),
    CONSTRAINT persona_usuario_uuid_key UNIQUE (usuario_uuid),
    CONSTRAINT persona_usuario_uuid_fkey FOREIGN KEY (usuario_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE RESTRICT,
    CONSTRAINT persona_cuadrilla_uuid_fkey FOREIGN KEY (cuadrilla_uuid) REFERENCES bodega_ti.cuadrilla(uuid) ON DELETE RESTRICT
);

CREATE TABLE bodega_ti.tipo_asignacion (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    codigo character varying(40) NOT NULL,
    nombre character varying(80) NOT NULL,
    descripcion text,
    CONSTRAINT estado_asignacion_pkey PRIMARY KEY (uuid),
    CONSTRAINT estado_asignacion_codigo_key UNIQUE (codigo)
);

-- ----------------------------------------------------------------------
-- Préstamos
-- ----------------------------------------------------------------------

CREATE TABLE bodega_ti.estado_solicitud (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    nombre text NOT NULL,
    CONSTRAINT estado_solicitud_pkey PRIMARY KEY (uuid),
    CONSTRAINT estado_solicitud_nombre_key UNIQUE (nombre)
);

CREATE TABLE bodega_ti.solicitud (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    referencia text NOT NULL,
    usuario_uuid uuid NOT NULL,
    agencia_uuid uuid NOT NULL,
    fecha_solicitud timestamp with time zone DEFAULT now() NOT NULL,
    fecha_necesaria date,
    motivo text,
    departamento text,
    notas_adicionales text,
    CONSTRAINT solicitud_pkey PRIMARY KEY (uuid),
    CONSTRAINT solicitud_referencia_key UNIQUE (referencia),
    CONSTRAINT solicitud_agencia_id_fkey FOREIGN KEY (agencia_uuid) REFERENCES bodega_ti.agencia(uuid) ON DELETE RESTRICT,
    CONSTRAINT solicitud_usuario_id_fkey FOREIGN KEY (usuario_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE RESTRICT
);

CREATE TABLE bodega_ti.solicitud_detalle (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    solicitud_uuid uuid NOT NULL,
    articulo_uuid uuid NOT NULL,
    estado_uuid uuid NOT NULL,
    bodeguero_uuid uuid,
    fecha_evaluacion timestamp with time zone,
    fecha_entrega timestamp with time zone,
    fecha_devolucion_prevista date,
    fecha_devolucion_real timestamp with time zone,
    vencida boolean DEFAULT false NOT NULL,
    cantidad numeric DEFAULT 1 NOT NULL,
    dias_aprobacion numeric,
    dias_prestamo numeric,
    dias_atraso numeric,
    fecha_extension_solicitada date,
    motivo_extension text,
    dias_prorroga numeric DEFAULT 0,
    motivo_devolucion text,
    comentarios_devolucion text,
    persona_uuid uuid,
    tipo_asignacion character varying(20) DEFAULT 'por_tiempo'::character varying NOT NULL,
    reemplaza_asignacion_uuid uuid,
    destino_equipo_reemplazado character varying(20),
    reasignar_a_persona_uuid uuid,
    reemplaza_linea_uuid uuid,
    CONSTRAINT solicitud_detalle_pkey PRIMARY KEY (uuid),
    CONSTRAINT ck_solicitud_detalle_destino_reemplazo CHECK ((((reemplaza_asignacion_uuid IS NULL) AND (reemplaza_linea_uuid IS NULL) AND (destino_equipo_reemplazado IS NULL)) OR (((reemplaza_asignacion_uuid IS NOT NULL) OR (reemplaza_linea_uuid IS NOT NULL)) AND ((destino_equipo_reemplazado)::text = ANY (ARRAY[('devolver'::character varying)::text, ('reasignar'::character varying)::text]))))),
    CONSTRAINT ck_solicitud_detalle_no_se_reemplaza_a_si_misma CHECK (((reemplaza_linea_uuid IS NULL) OR (reemplaza_linea_uuid <> uuid))),
    CONSTRAINT ck_solicitud_detalle_permanente_sin_plazo CHECK ((((tipo_asignacion)::text <> 'permanente'::text) OR ((fecha_devolucion_prevista IS NULL) AND (COALESCE(dias_prestamo, (0)::numeric) = (0)::numeric) AND (COALESCE(dias_prorroga, (0)::numeric) = (0)::numeric) AND (fecha_extension_solicitada IS NULL)))),
    CONSTRAINT ck_solicitud_detalle_reasignar_destinatario CHECK (((((destino_equipo_reemplazado)::text = 'reasignar'::text) AND (reasignar_a_persona_uuid IS NOT NULL)) OR (((destino_equipo_reemplazado)::text IS DISTINCT FROM 'reasignar'::text) AND (reasignar_a_persona_uuid IS NULL)))),
    CONSTRAINT ck_solicitud_detalle_tipo_asignacion CHECK (((tipo_asignacion)::text = ANY (ARRAY[('por_tiempo'::character varying)::text, ('permanente'::character varying)::text]))),
    CONSTRAINT solicitud_detalle_articulo_id_fkey FOREIGN KEY (articulo_uuid) REFERENCES bodega_ti.articulo(uuid) ON DELETE RESTRICT,
    CONSTRAINT solicitud_detalle_bodeguero_id_fkey FOREIGN KEY (bodeguero_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE RESTRICT,
    CONSTRAINT solicitud_detalle_estado_id_fkey FOREIGN KEY (estado_uuid) REFERENCES bodega_ti.estado_solicitud(uuid) ON DELETE RESTRICT,
    CONSTRAINT solicitud_detalle_persona_uuid_fkey FOREIGN KEY (persona_uuid) REFERENCES bodega_ti.persona(uuid) ON DELETE RESTRICT,
    CONSTRAINT solicitud_detalle_reasignar_a_persona_uuid_fkey FOREIGN KEY (reasignar_a_persona_uuid) REFERENCES bodega_ti.persona(uuid) ON DELETE RESTRICT,
    CONSTRAINT solicitud_detalle_reemplaza_linea_uuid_fkey FOREIGN KEY (reemplaza_linea_uuid) REFERENCES bodega_ti.solicitud_detalle(uuid) ON DELETE RESTRICT,
    CONSTRAINT solicitud_detalle_solicitud_id_fkey FOREIGN KEY (solicitud_uuid) REFERENCES bodega_ti.solicitud(uuid) ON DELETE CASCADE
);

-- ----------------------------------------------------------------------
-- Custodia de los equipos
-- ----------------------------------------------------------------------

CREATE TABLE bodega_ti.asignacion (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    solicitud_detalle_uuid uuid NOT NULL,
    persona_uuid uuid NOT NULL,
    fecha_asignacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_retorno_lider timestamp with time zone,
    descripcion text,
    observaciones text,
    CONSTRAINT asignacion_pkey PRIMARY KEY (uuid),
    CONSTRAINT asignacion_persona_uuid_fkey FOREIGN KEY (persona_uuid) REFERENCES bodega_ti.persona(uuid) ON DELETE RESTRICT,
    CONSTRAINT asignacion_solicitud_detalle_uuid_fkey FOREIGN KEY (solicitud_detalle_uuid) REFERENCES bodega_ti.solicitud_detalle(uuid) ON DELETE RESTRICT
);

CREATE TABLE bodega_ti.reasignacion (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    solicitud_detalle_uuid uuid NOT NULL,
    persona_origen_uuid uuid NOT NULL,
    persona_destino_uuid uuid NOT NULL,
    asignacion_origen_uuid uuid NOT NULL,
    asignacion_destino_uuid uuid,
    motivo text,
    fecha_solicitud timestamp with time zone DEFAULT now() NOT NULL,
    fecha_aprobacion timestamp with time zone,
    fecha_rechazo timestamp with time zone,
    bodeguero_uuid uuid,
    comentario_bodega text,
    CONSTRAINT reasignacion_pkey PRIMARY KEY (uuid),
    CONSTRAINT ck_reasignacion_custodia_solo_si_aprobada CHECK (((asignacion_destino_uuid IS NULL) OR (fecha_aprobacion IS NOT NULL))),
    CONSTRAINT ck_reasignacion_custodias_distintas CHECK (((asignacion_destino_uuid IS NULL) OR (asignacion_destino_uuid <> asignacion_origen_uuid))),
    CONSTRAINT ck_reasignacion_personas_distintas CHECK ((persona_origen_uuid <> persona_destino_uuid)),
    CONSTRAINT ck_reasignacion_resuelta_una_vez CHECK (((fecha_aprobacion IS NULL) OR (fecha_rechazo IS NULL))),
    CONSTRAINT reasignacion_asignacion_destino_uuid_fkey FOREIGN KEY (asignacion_destino_uuid) REFERENCES bodega_ti.asignacion(uuid) ON DELETE RESTRICT,
    CONSTRAINT reasignacion_asignacion_origen_uuid_fkey FOREIGN KEY (asignacion_origen_uuid) REFERENCES bodega_ti.asignacion(uuid) ON DELETE RESTRICT,
    CONSTRAINT reasignacion_bodeguero_uuid_fkey FOREIGN KEY (bodeguero_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE SET NULL,
    CONSTRAINT reasignacion_persona_destino_uuid_fkey FOREIGN KEY (persona_destino_uuid) REFERENCES bodega_ti.persona(uuid) ON DELETE RESTRICT,
    CONSTRAINT reasignacion_persona_origen_uuid_fkey FOREIGN KEY (persona_origen_uuid) REFERENCES bodega_ti.persona(uuid) ON DELETE RESTRICT,
    CONSTRAINT reasignacion_solicitud_detalle_uuid_fkey FOREIGN KEY (solicitud_detalle_uuid) REFERENCES bodega_ti.solicitud_detalle(uuid) ON DELETE RESTRICT
);

CREATE TABLE bodega_ti.renovacion (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    asignacion_anterior_uuid uuid NOT NULL,
    asignacion_nueva_uuid uuid,
    solicitud_detalle_uuid uuid NOT NULL,
    persona_uuid uuid NOT NULL,
    articulo_anterior_uuid uuid NOT NULL,
    articulo_nuevo_uuid uuid NOT NULL,
    destino_equipo_reemplazado character varying(20) NOT NULL,
    persona_receptora_uuid uuid,
    fecha_renovacion timestamp with time zone DEFAULT now() NOT NULL,
    bodeguero_uuid uuid,
    motivo text,
    CONSTRAINT renovacion_pkey PRIMARY KEY (uuid),
    CONSTRAINT ck_renovacion_articulos_distintos CHECK ((articulo_anterior_uuid <> articulo_nuevo_uuid)),
    CONSTRAINT ck_renovacion_asignaciones_distintas CHECK (((asignacion_nueva_uuid IS NULL) OR (asignacion_nueva_uuid <> asignacion_anterior_uuid))),
    CONSTRAINT ck_renovacion_destino CHECK (((((destino_equipo_reemplazado)::text = 'devolver'::text) AND (persona_receptora_uuid IS NULL)) OR (((destino_equipo_reemplazado)::text = 'reasignar'::text) AND (persona_receptora_uuid IS NOT NULL)))),
    CONSTRAINT renovacion_articulo_anterior_uuid_fkey FOREIGN KEY (articulo_anterior_uuid) REFERENCES bodega_ti.articulo(uuid) ON DELETE RESTRICT,
    CONSTRAINT renovacion_articulo_nuevo_uuid_fkey FOREIGN KEY (articulo_nuevo_uuid) REFERENCES bodega_ti.articulo(uuid) ON DELETE RESTRICT,
    CONSTRAINT renovacion_asignacion_anterior_uuid_fkey FOREIGN KEY (asignacion_anterior_uuid) REFERENCES bodega_ti.asignacion(uuid) ON DELETE RESTRICT,
    CONSTRAINT renovacion_asignacion_nueva_uuid_fkey FOREIGN KEY (asignacion_nueva_uuid) REFERENCES bodega_ti.asignacion(uuid) ON DELETE RESTRICT,
    CONSTRAINT renovacion_bodeguero_uuid_fkey FOREIGN KEY (bodeguero_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE SET NULL,
    CONSTRAINT renovacion_persona_receptora_uuid_fkey FOREIGN KEY (persona_receptora_uuid) REFERENCES bodega_ti.persona(uuid) ON DELETE RESTRICT,
    CONSTRAINT renovacion_persona_uuid_fkey FOREIGN KEY (persona_uuid) REFERENCES bodega_ti.persona(uuid) ON DELETE RESTRICT,
    CONSTRAINT renovacion_solicitud_detalle_uuid_fkey FOREIGN KEY (solicitud_detalle_uuid) REFERENCES bodega_ti.solicitud_detalle(uuid) ON DELETE RESTRICT
);

-- ----------------------------------------------------------------------
-- Avisos y auditoría
-- ----------------------------------------------------------------------

CREATE TABLE bodega_ti.notificacion (
    uuid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    solicitud_detalle_uuid uuid NOT NULL,
    usuario_uuid uuid NOT NULL,
    tipo text NOT NULL,
    canal text DEFAULT 'correo'::text NOT NULL,
    fecha_envio timestamp with time zone DEFAULT now() NOT NULL,
    enviado_ok boolean DEFAULT true NOT NULL,
    fecha_leida timestamp with time zone,
    CONSTRAINT notificacion_pkey PRIMARY KEY (uuid),
    CONSTRAINT notificacion_canal_check CHECK ((canal = ANY (ARRAY['correo'::text, 'plataforma'::text]))),
    CONSTRAINT notificacion_tipo_check CHECK ((tipo = ANY (ARRAY['aprobacion'::text, 'rechazo'::text, 'recordatorio_devolucion'::text, 'vencimiento'::text, 'prorroga_aprobada'::text, 'prorroga_rechazada'::text, 'devolucion_rechazada'::text, 'devolucion_confirmada'::text, 'traspaso_aprobado'::text, 'traspaso_rechazado'::text]))),
    CONSTRAINT notificacion_solicitud_detalle_id_fkey FOREIGN KEY (solicitud_detalle_uuid) REFERENCES bodega_ti.solicitud_detalle(uuid) ON DELETE CASCADE,
    CONSTRAINT notificacion_usuario_id_fkey FOREIGN KEY (usuario_uuid) REFERENCES bodega_ti.usuario(uuid) ON DELETE RESTRICT
);

CREATE TABLE bodega_ti.log_acceso (
    uuid uuid DEFAULT gen_random_uuid() NOT NULL,
    usuario_correo text NOT NULL,
    accion text NOT NULL,
    detalles jsonb,
    ts timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT log_acceso_pkey PRIMARY KEY (uuid)
);

-- Claves foráneas entre tablas que se referencian en círculo.
ALTER TABLE bodega_ti.solicitud_detalle
    ADD CONSTRAINT solicitud_detalle_reemplaza_asignacion_uuid_fkey FOREIGN KEY (reemplaza_asignacion_uuid) REFERENCES bodega_ti.asignacion(uuid) ON DELETE RESTRICT;

-- ----------------------------------------------------------------------
-- Índices
-- ----------------------------------------------------------------------

CREATE UNIQUE INDEX estado_codigo_key ON bodega_ti.estado (codigo);
CREATE INDEX idx_articulo_agencia_uuid ON bodega_ti.articulo (agencia_uuid);
CREATE INDEX idx_articulo_bodega_id ON bodega_ti.articulo (bodega_uuid);
CREATE INDEX idx_articulo_estado_inicial ON bodega_ti.articulo (uuid_estado_inicial_articulo) WHERE (uuid_estado_inicial_articulo IS NOT NULL);
CREATE INDEX idx_articulo_subcategoria_uuid ON bodega_ti.articulo (subcategoria_uuid);
CREATE INDEX idx_articulo_uuid_relacion ON bodega_ti.articulo (uuid_relacion) WHERE (uuid_relacion IS NOT NULL);
CREATE INDEX idx_bodega_agencia_id ON bodega_ti.bodega (agencia_uuid);
CREATE INDEX idx_detalle_articulo_id ON bodega_ti.solicitud_detalle (articulo_uuid);
CREATE INDEX idx_detalle_bodeguero_id ON bodega_ti.solicitud_detalle (bodeguero_uuid);
CREATE INDEX idx_detalle_estado_id ON bodega_ti.solicitud_detalle (estado_uuid);
CREATE INDEX idx_detalle_solicitud_id ON bodega_ti.solicitud_detalle (solicitud_uuid);
CREATE INDEX idx_log_acceso_ts ON bodega_ti.log_acceso (ts DESC);
CREATE INDEX idx_log_acceso_usuario_correo ON bodega_ti.log_acceso (usuario_correo);
CREATE INDEX idx_notificacion_detalle_id ON bodega_ti.notificacion (solicitud_detalle_uuid);
CREATE INDEX idx_notificacion_usuario_id ON bodega_ti.notificacion (usuario_uuid);
CREATE INDEX idx_reserva_articulo_id ON bodega_ti.reserva (articulo_uuid);
CREATE INDEX idx_reserva_usuario_id ON bodega_ti.reserva (usuario_uuid);
CREATE INDEX idx_solicitud_agencia_id ON bodega_ti.solicitud (agencia_uuid);
CREATE INDEX idx_solicitud_detalle_reemplaza_linea ON bodega_ti.solicitud_detalle (reemplaza_linea_uuid) WHERE (reemplaza_linea_uuid IS NOT NULL);
CREATE INDEX idx_solicitud_usuario_id ON bodega_ti.solicitud (usuario_uuid);
CREATE INDEX idx_subcategoria_categoria_uuid ON bodega_ti.subcategoria (categoria_uuid);
CREATE INDEX idx_usuario_agencia_id ON bodega_ti.usuario (agencia_uuid);
CREATE INDEX idx_usuario_bodega_id ON bodega_ti.usuario (bodega_uuid);
CREATE INDEX idx_usuario_rol_id ON bodega_ti.usuario (rol_uuid);
CREATE INDEX ix_asignacion_linea ON bodega_ti.asignacion (solicitud_detalle_uuid);
CREATE INDEX ix_asignacion_persona ON bodega_ti.asignacion (persona_uuid);
CREATE INDEX ix_cuadrilla_lider ON bodega_ti.cuadrilla (lider_uuid);
CREATE INDEX ix_notificacion_sin_leer ON bodega_ti.notificacion (usuario_uuid, fecha_envio DESC) WHERE ((fecha_leida IS NULL) AND (canal = 'plataforma'::text));
CREATE INDEX ix_persona_cuadrilla ON bodega_ti.persona (cuadrilla_uuid);
CREATE INDEX ix_reasignacion_destino ON bodega_ti.reasignacion (persona_destino_uuid);
CREATE INDEX ix_reasignacion_pendientes ON bodega_ti.reasignacion (fecha_solicitud DESC) WHERE ((fecha_aprobacion IS NULL) AND (fecha_rechazo IS NULL));
CREATE INDEX ix_renovacion_articulo_anterior ON bodega_ti.renovacion (articulo_anterior_uuid);
CREATE INDEX ix_renovacion_fecha ON bodega_ti.renovacion (fecha_renovacion DESC);
CREATE INDEX ix_renovacion_persona ON bodega_ti.renovacion (persona_uuid);
CREATE INDEX ix_solicitud_detalle_persona ON bodega_ti.solicitud_detalle (persona_uuid) WHERE (persona_uuid IS NOT NULL);
CREATE INDEX ix_solicitud_detalle_reasignar_persona ON bodega_ti.solicitud_detalle (reasignar_a_persona_uuid) WHERE (reasignar_a_persona_uuid IS NOT NULL);
CREATE INDEX ix_solicitud_detalle_reemplaza ON bodega_ti.solicitud_detalle (reemplaza_asignacion_uuid) WHERE (reemplaza_asignacion_uuid IS NOT NULL);
CREATE UNIQUE INDEX rol_codigo_key ON bodega_ti.rol (codigo);
CREATE UNIQUE INDEX ux_asignacion_activa ON bodega_ti.asignacion (solicitud_detalle_uuid) WHERE (fecha_retorno_lider IS NULL);
CREATE UNIQUE INDEX ux_persona_correo_activa ON bodega_ti.persona (lower(btrim(correo))) WHERE (activo AND (correo IS NOT NULL));
CREATE UNIQUE INDEX ux_persona_rut ON bodega_ti.persona (rut) WHERE (rut IS NOT NULL);
CREATE UNIQUE INDEX ux_reasignacion_asignacion_origen ON bodega_ti.reasignacion (asignacion_origen_uuid);
CREATE UNIQUE INDEX ux_reasignacion_pendiente_por_linea ON bodega_ti.reasignacion (solicitud_detalle_uuid) WHERE ((fecha_aprobacion IS NULL) AND (fecha_rechazo IS NULL));
CREATE UNIQUE INDEX ux_renovacion_asignacion_anterior ON bodega_ti.renovacion (asignacion_anterior_uuid);

-- Los uuid son los de pendiente, aprobada, entregada, extension_solicitada y
-- devolucion_solicitada, que 02_catalogos.sql inserta con esos mismos valores.
CREATE UNIQUE INDEX ux_renovacion_viva_por_asignacion ON bodega_ti.solicitud_detalle (reemplaza_asignacion_uuid) WHERE ((reemplaza_asignacion_uuid IS NOT NULL) AND (estado_uuid = ANY ('{62bf8f90-f116-4d85-8382-35b1c29b275d,79e4d266-c3b8-46a0-b721-9eee75807c9a,d330a7ad-c83d-4cb8-bb4b-e9104567ddde,4f0503c7-ce70-438d-a0c3-669b9e48d560,0d385635-4f42-4db2-b479-639bc2933c43}'::uuid[])));

-- ----------------------------------------------------------------------
-- Vistas
-- ----------------------------------------------------------------------

CREATE VIEW bodega_ti.v_articulo_busqueda AS
 SELECT a.uuid AS articulo_uuid,
    a.codigo,
    a.nombre,
    a.numero_serie,
    a.marca,
    a.modelo,
    a.anio,
    EXTRACT(year FROM a.anio)::integer AS anio_numero,
    a.color,
    a.uuid_relacion,
    a.fecha_creacion,
    a.agencia_uuid,
    ag.nombre AS agencia_nombre,
    ag.codigo AS agencia_codigo,
    a.bodega_uuid,
    b.nombre AS bodega_nombre,
    cat.uuid AS categoria_uuid,
    cat.nombre AS categoria_nombre,
    sc.uuid AS subcategoria_uuid,
    sc.nombre AS subcategoria_nombre,
    a.uuid_estado,
    e.estado AS estado_nombre
   FROM bodega_ti.articulo a
     JOIN bodega_ti.agencia ag ON ag.uuid = a.agencia_uuid
     JOIN bodega_ti.bodega b ON b.uuid = a.bodega_uuid
     JOIN bodega_ti.subcategoria sc ON sc.uuid = a.subcategoria_uuid
     JOIN bodega_ti.categoria cat ON cat.uuid = sc.categoria_uuid
     JOIN bodega_ti.estado e ON e.uuid_estado = a.uuid_estado;

CREATE VIEW bodega_ti.v_prestamo_plazos AS
 SELECT sd.uuid AS linea_uuid,
    s.uuid AS solicitud_uuid,
    s.referencia,
    s.agencia_uuid,
    s.usuario_uuid,
    sd.articulo_uuid,
    a.codigo AS articulo_codigo,
    a.nombre AS articulo_nombre,
    es.nombre AS estado_nombre,
    s.fecha_solicitud,
    s.fecha_necesaria,
    sd.fecha_entrega,
    COALESCE(sd.dias_prestamo, 0::numeric) AS dias_prestamo,
    COALESCE(sd.dias_prorroga, 0::numeric) AS dias_prorroga,
    plazo.fecha_devolucion_prevista,
    sd.fecha_devolucion_prevista AS fecha_devolucion_prevista_guardada,
    sd.fecha_devolucion_real,
        CASE
            WHEN plazo.fecha_devolucion_prevista IS NULL OR sd.fecha_devolucion_real IS NULL THEN NULL::integer
            ELSE (sd.fecha_devolucion_real AT TIME ZONE 'UTC'::text)::date - plazo.fecha_devolucion_prevista
        END AS dias_atraso,
    sd.tipo_asignacion
   FROM bodega_ti.solicitud_detalle sd
     JOIN bodega_ti.solicitud s ON s.uuid = sd.solicitud_uuid
     JOIN bodega_ti.estado_solicitud es ON es.uuid = sd.estado_uuid
     JOIN bodega_ti.articulo a ON a.uuid = sd.articulo_uuid
     CROSS JOIN LATERAL ( SELECT
                CASE
                    WHEN sd.tipo_asignacion::text = 'permanente'::text THEN NULL::date
                    WHEN sd.fecha_entrega IS NULL THEN sd.fecha_devolucion_prevista
                    ELSE (sd.fecha_entrega AT TIME ZONE 'UTC'::text)::date + COALESCE(sd.dias_prestamo, 0::numeric)::integer + COALESCE(sd.dias_prorroga, 0::numeric)::integer
                END AS fecha_devolucion_prevista) plazo;

CREATE VIEW bodega_ti.status AS
 SELECT cats.agencia,
    cats.agencia_uuid,
    json_agg(json_build_object('bodegas', b.nombre)) AS bodegas,
    json_agg(json_build_object('categorias_sub_categorias', cats.categorias)) AS categorias_bodegas
   FROM ( SELECT cat.agencia,
            cat.agencia_uuid,
            json_agg(json_build_object('categoria', cat.categoria, 'sub_categoria', cat.sub_categorias)) AS categorias
           FROM ( SELECT c.nombre AS categoria,
                    c.agencia_uuid,
                    a.agency AS agencia,
                    json_agg(json_build_object('sub_categoria', sc.nombre)) AS sub_categorias
                   FROM bodega_ti.categoria c
                     JOIN central.agency_configuration a ON a.uuid_agency = c.agencia_uuid
                     LEFT JOIN bodega_ti.subcategoria sc ON sc.categoria_uuid = c.uuid
                  GROUP BY c.nombre, c.agencia_uuid, a.agency) cat
          GROUP BY cat.agencia, cat.agencia_uuid) cats
     LEFT JOIN bodega_ti.bodega b ON b.agencia_uuid = cats.agencia_uuid AND b.activa IS TRUE
  GROUP BY cats.agencia, cats.agencia_uuid;

COMMIT;
