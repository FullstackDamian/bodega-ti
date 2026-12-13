-- CATÁLOGOS: las filas que el código da por hechas. Sin ellas la aplicación
-- arranca, pero no se puede entrar, pedir ni entregar nada.
--
-- Los `codigo` son los de app/core/catalogo.py; las etiquetas pueden cambiar.

-- Se ejecuta después de 01_esquema.sql, como script completo.

BEGIN;

INSERT INTO bodega_ti.rol (nombre, codigo, descripcion) VALUES
    ('admin',       'admin',       'Administra el sistema completo, en todas las agencias.'),
    ('bodeguero',   'bodeguero',   'Evalúa solicitudes, entrega y recibe equipos de su agencia.'),
    ('Team Leader', 'team_leader', 'Pide equipos para su cuadrilla y responde por ellos.'),
    ('Team Member', 'team_member', 'Pide equipos para sí.'),
    ('Colaborador', 'colaborador', 'Pide equipos para sí.');

-- Estado operativo del artículo.
INSERT INTO bodega_ti.estado (estado, codigo, color, texto_color) VALUES
    ('Disponibles',   'disponibles',   '#ecfdf5', '#047857'),
    ('Reservado',     'reservado',     '#fffbeb', '#b45309'),
    ('En uso',        'en_uso',        '#eff6ff', '#1d4ed8'),
    ('En mantención', 'en_mantencion', '#f5f3ff', '#6d28d9'),
    ('No disponible', 'no_disponible', '#f3f4f6', '#374151'),
    ('Chatarra',      'chatarra',      '#fef2f2', '#b91c1c');

-- Condición del artículo al darlo de alta.
INSERT INTO bodega_ti.estado_inicial_articulo
    (estado_inicial_articulo, color, texto_color) VALUES
    ('nuevo',           '#ecfdf5', '#047857'),
    ('sellado',         '#eff6ff', '#1d4ed8'),
    ('reacondicionado', '#fffbeb', '#b45309'),
    ('usado',           '#f3f4f6', '#374151');

-- OJO: los cinco primeros uuid son FIJOS. El índice parcial
-- `ux_renovacion_viva_por_asignacion` de 01_esquema.sql los lleva escritos para
-- saber qué líneas están vivas. Con otros uuid el índice existiría igual, pero
-- no protegería nada y nadie se daría cuenta.
INSERT INTO bodega_ti.estado_solicitud (uuid, nombre) VALUES
    ('62bf8f90-f116-4d85-8382-35b1c29b275d', 'pendiente'),
    ('79e4d266-c3b8-46a0-b721-9eee75807c9a', 'aprobada'),
    ('d330a7ad-c83d-4cb8-bb4b-e9104567ddde', 'entregada'),
    ('4f0503c7-ce70-438d-a0c3-669b9e48d560', 'extension_solicitada'),
    ('0d385635-4f42-4db2-b479-639bc2933c43', 'devolucion_solicitada');
INSERT INTO bodega_ti.estado_solicitud (nombre) VALUES
    ('rechazada'), ('devuelta'), ('cancelada');

INSERT INTO bodega_ti.tipo_asignacion (codigo, nombre, descripcion) VALUES
    ('permanente', 'Permanente',
     'Indefinida: el integrante conserva el equipo hasta que se renueve o se le desvincule.'),
    ('por_tiempo', 'Por tiempo',
     'Con plazo: sigue el flujo de préstamo, con prórroga y devolución.');

COMMIT;
