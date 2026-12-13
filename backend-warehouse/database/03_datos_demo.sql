-- DATOS DE DEMOSTRACIÓN. Todo es inventado: personas, correos, series y
-- préstamos. Los correos usan example.com, dominio reservado para ejemplos.
--
-- Las fechas son relativas a hoy, así que la demo recién creada siempre tiene
-- préstamos al día, por vencer y vencidos.
--
-- CUENTAS. Todas con la contraseña: BodegaDemo2026
--   admin@example.com            administrador, ve todas las agencias
--   bodega.andes@example.com     bodeguero de ANDES
--   bodega.boreal@example.com    bodeguero de BOREAL
--   bodega.costa@example.com     bodeguero de COSTA
--   lider.andes@example.com      líder con dos cuadrillas en ANDES
--   lider2.andes@example.com     otro líder de ANDES
--   lider.boreal@example.com     líder en BOREAL
--   miembro.andes@example.com    integrante de un equipo de lider2.andes

-- Se ejecuta después de 02_catalogos.sql, como script completo.

BEGIN;

-- Identificadores estables a partir de una clave legible: permiten enlazar las
-- filas sin copiar uuid a mano, y salen iguales en cada instalación.
CREATE FUNCTION pg_temp.id(clave text) RETURNS uuid LANGUAGE sql AS
$$ SELECT public.uuid_generate_v5(public.uuid_ns_url(), 'bodega-demo/' || clave) $$;

-- ---------------------------------------------------------------- Organización
INSERT INTO bodega_ti.agencia (uuid, nombre, codigo)
SELECT pg_temp.id('agencia/' || codigo), nombre, codigo
FROM (VALUES ('ANDES', 'ANDES'), ('BOREAL', 'BOREAL'), ('COSTA', 'COSTA')) v(nombre, codigo);

INSERT INTO central.agency_configuration (uuid_agency, agency)
SELECT uuid, nombre FROM bodega_ti.agencia;

INSERT INTO bodega_ti.agencia_config (agencia_uuid)
SELECT uuid FROM bodega_ti.agencia;

INSERT INTO bodega_ti.bodega (uuid, nombre, agencia_uuid, direccion)
SELECT pg_temp.id('bodega/' || clave), nombre, pg_temp.id('agencia/' || agencia), direccion
FROM (VALUES
    ('andes-1', 'Bodega Central',     'ANDES', 'Calle Ejemplo 100, Santiago'),
    ('andes-2', 'Bodega Audiovisual', 'ANDES', 'Calle Ejemplo 120, Santiago'),
    ('boreal-1',  'Bodega Norte',       'BOREAL',  'Avenida Muestra 840, Santiago'),
    ('costa-1',  'Bodega Sur',         'COSTA',  'Pasaje Prueba 35, Santiago')
) v(clave, nombre, agencia, direccion);

-- El formulario de alta reconoce los accesorios de un kit por el NOMBRE de la
-- subcategoría («teclado», «mouse», «cargador de notebook»…).
INSERT INTO bodega_ti.categoria (uuid, nombre, agencia_uuid)
SELECT pg_temp.id('categoria/' || a.codigo || '/' || c.nombre), c.nombre, a.uuid
FROM bodega_ti.agencia a
CROSS JOIN (VALUES ('Computación'), ('Accesorios'), ('Audiovisual'), ('Móviles')) c(nombre);

INSERT INTO bodega_ti.subcategoria (uuid, nombre, categoria_uuid)
SELECT pg_temp.id('subcategoria/' || a.codigo || '/' || s.nombre), s.nombre,
       pg_temp.id('categoria/' || a.codigo || '/' || s.categoria)
FROM bodega_ti.agencia a
CROSS JOIN (VALUES
    ('Computación', 'Notebook'),
    ('Computación', 'All in One'),
    ('Computación', 'Monitor'),
    ('Accesorios',  'Teclado'),
    ('Accesorios',  'Mouse'),
    ('Accesorios',  'Cargador de notebook'),
    ('Accesorios',  'Cable de alimentación'),
    ('Audiovisual', 'Cámara'),
    ('Audiovisual', 'Micrófono'),
    ('Móviles',     'Celular'),
    ('Móviles',     'Tablet')
) s(categoria, nombre);

-- -------------------------------------------------------------------- Personas
INSERT INTO bodega_ti.usuario (uuid, nombre, correo, rol_uuid, agencia_uuid, password_hash)
SELECT pg_temp.id('usuario/' || v.correo), v.nombre, v.correo, r.uuid,
       pg_temp.id('agencia/' || v.agencia),
       public.crypt('BodegaDemo2026', public.gen_salt('bf', 12))
FROM (VALUES
    ('Administración Demo', 'admin@example.com',            'admin',       'ANDES'),
    ('Bruno Salas',         'bodega.andes@example.com',      'bodeguero',   'ANDES'),
    ('Nadia Ferrer',        'bodega.boreal@example.com',       'bodeguero',   'BOREAL'),
    ('Óscar Leiva',         'bodega.costa@example.com',       'bodeguero',   'COSTA'),
    ('Valentina Ríos',      'lider.andes@example.com',       'team_leader', 'ANDES'),
    ('Matías Godoy',        'lider2.andes@example.com',      'team_leader', 'ANDES'),
    ('Elena Campos',        'lider.boreal@example.com',        'team_leader', 'BOREAL'),
    ('Ignacio Vera',        'miembro.andes@example.com',     'team_member', 'ANDES')
) v(nombre, correo, rol, agencia)
JOIN bodega_ti.rol r ON r.codigo = v.rol;

INSERT INTO bodega_ti.lider (uuid, usuario_uuid)
SELECT pg_temp.id('lider/' || u.correo), u.uuid
FROM bodega_ti.usuario u
JOIN bodega_ti.rol r ON r.uuid = u.rol_uuid AND r.codigo = 'team_leader';

INSERT INTO bodega_ti.cuadrilla (uuid, lider_uuid, nombre)
SELECT pg_temp.id('cuadrilla/' || nombre), pg_temp.id('lider/' || lider), nombre
FROM (VALUES
    ('Diseño',       'lider.andes@example.com'),
    ('Audiovisual',  'lider.andes@example.com'),
    ('Contenidos',   'lider2.andes@example.com'),
    ('Producción',   'lider.boreal@example.com')
) v(nombre, lider);

INSERT INTO bodega_ti.persona (uuid, cuadrilla_uuid, nombre, rut, correo, cargo)
SELECT pg_temp.id('persona/' || rut), pg_temp.id('cuadrilla/' || cuadrilla),
       nombre, rut, correo, cargo
FROM (VALUES
    ('Diseño',      'Ana Rojas',     'DEMO-001', 'ana.rojas@example.com',     'Diseñadora'),
    ('Diseño',      'Pedro Soto',    'DEMO-002', 'pedro.soto@example.com',    'Director de arte'),
    ('Audiovisual', 'Luis Fuentes',  'DEMO-003', 'luis.fuentes@example.com',  'Camarógrafo'),
    ('Audiovisual', 'Camila Torres', 'DEMO-004', 'camila.torres@example.com', 'Editora'),
    ('Contenidos',  'Marta Vidal',   'DEMO-005', 'marta.vidal@example.com',   'Community manager'),
    ('Contenidos',  'Tomás Araya',   'DEMO-006', 'tomas.araya@example.com',   'Redactor'),
    ('Contenidos',  'Ignacio Vera',  'DEMO-009', 'miembro.andes@example.com', 'Asistente de contenidos'),
    ('Producción',  'Sofía Méndez',  'DEMO-007', 'sofia.mendez@example.com',  'Productora'),
    ('Producción',  'Diego Pinto',   'DEMO-008', 'diego.pinto@example.com',   'Asistente de producción')
) v(cuadrilla, nombre, rut, correo, cargo);

-- Quien además tiene cuenta lleva su ficha unida a ella.
UPDATE bodega_ti.persona p SET usuario_uuid = u.uuid
FROM bodega_ti.usuario u
JOIN bodega_ti.rol r ON r.uuid = u.rol_uuid AND r.codigo = 'team_member'
WHERE u.correo = p.correo;

-- ------------------------------------------------------------------ Inventario
-- El estado tiene que contar lo mismo que los préstamos de más abajo: Reservado
-- si hay una línea pendiente o aprobada, En uso si el equipo está entregado.
INSERT INTO bodega_ti.articulo
    (uuid, codigo, nombre, numero_serie, bodega_uuid, agencia_uuid, subcategoria_uuid,
     uuid_estado, uuid_estado_inicial_articulo, marca, modelo, anio, color,
     especificacion, condiciones, incluidos, fecha_creacion)
SELECT pg_temp.id('articulo/' || v.codigo), v.codigo, v.nombre, 'SN-' || v.codigo,
       pg_temp.id('bodega/' || v.bodega), pg_temp.id('agencia/' || v.agencia),
       pg_temp.id('subcategoria/' || v.agencia || '/' || v.subcategoria),
       e.uuid_estado, ei.uuid_estado_inicial_articulo,
       v.marca, v.modelo, make_date(v.anio, 1, 1), v.color,
       jsonb_build_object('procesador', v.cpu, 'ram', v.ram,
                          'almacenamiento', v.disco, 'grafica', 'no aplica'),
       jsonb_build_object(
           'condiciones_fisicas', 'sin golpes',
           'condiciones_esteticas', CASE v.inicial WHEN 'usado' THEN 'desgaste leve' ELSE 'impecable' END,
           'condiciones_funcionales', CASE v.estado WHEN 'en_mantencion' THEN 'en revisión' ELSE 'operativo' END,
           'fallas_internas', CASE v.estado WHEN 'en_mantencion' THEN 'batería no carga' ELSE 'no aplica' END),
       '{}'::jsonb,
       now() - interval '120 days'
FROM (VALUES
    ('AND-NB-001', 'MacBook Pro 14',       'andes-1', 'ANDES', 'Notebook',              'en_uso',        'nuevo',           'apple',    'macbook pro 14', 2024, 'gris',   'apple m3 pro',  '18 gb', '512 gb ssd'),
    ('AND-NB-002', 'ThinkPad T14',         'andes-1', 'ANDES', 'Notebook',              'en_uso',        'nuevo',           'lenovo',   'thinkpad t14',   2023, 'negro',  'intel core i7', '16 gb', '512 gb ssd'),
    ('AND-NB-003', 'Latitude 5440',        'andes-1', 'ANDES', 'Notebook',              'disponibles',   'sellado',         'dell',     'latitude 5440',  2024, 'gris',   'intel core i5', '16 gb', '256 gb ssd'),
    ('AND-NB-004', 'MacBook Air 13',       'andes-1', 'ANDES', 'Notebook',              'reservado',     'nuevo',           'apple',    'macbook air 13', 2024, 'azul',   'apple m3',      '16 gb', '256 gb ssd'),
    ('AND-NB-005', 'ProBook 440',          'andes-1', 'ANDES', 'Notebook',              'en_mantencion', 'usado',           'hp',       'probook 440',    2021, 'gris',   'intel core i5', '8 gb',  '256 gb ssd'),
    ('AND-AO-001', 'iMac 24',              'andes-1', 'ANDES', 'All in One',            'disponibles',   'nuevo',           'apple',    'imac 24',        2024, 'plata',  'apple m3',      '16 gb', '512 gb ssd'),
    ('AND-TE-001', 'Teclado Magic',        'andes-1', 'ANDES', 'Teclado',               'disponibles',   'nuevo',           'apple',    'magic keyboard', 2024, 'blanco', 'no aplica',     'no aplica', 'no aplica'),
    ('AND-MO-001', 'Mouse Magic',          'andes-1', 'ANDES', 'Mouse',                 'disponibles',   'nuevo',           'apple',    'magic mouse',    2024, 'blanco', 'no aplica',     'no aplica', 'no aplica'),
    ('AND-CA-001', 'Cable de poder iMac',  'andes-1', 'ANDES', 'Cable de alimentación', 'disponibles',   'nuevo',           'apple',    'imac 24',        2024, 'blanco', 'no aplica',     'no aplica', 'no aplica'),
    ('AND-MN-001', 'Monitor UltraSharp 27','andes-1', 'ANDES', 'Monitor',               'disponibles',   'reacondicionado', 'dell',     'u2723qe',        2022, 'negro',  'no aplica',     'no aplica', 'no aplica'),
    ('AND-CM-001', 'Cámara Alpha 7 IV',    'andes-2', 'ANDES', 'Cámara',                'en_uso',        'nuevo',           'sony',     'alpha 7 iv',     2023, 'negro',  'no aplica',     'no aplica', '128 gb sd'),
    ('AND-CM-002', 'Cámara EOS R6',        'andes-2', 'ANDES', 'Cámara',                'en_uso',        'usado',           'canon',    'eos r6',         2021, 'negro',  'no aplica',     'no aplica', '64 gb sd'),
    ('AND-MC-001', 'Micrófono inalámbrico','andes-2', 'ANDES', 'Micrófono',             'reservado',     'nuevo',           'rode',     'wireless go ii', 2023, 'negro',  'no aplica',     'no aplica', 'no aplica'),
    ('AND-TB-001', 'iPad Air',             'andes-1', 'ANDES', 'Tablet',                'disponibles',   'nuevo',           'apple',    'ipad air',       2024, 'gris',   'apple m2',      '8 gb',  '128 gb'),
    ('AND-CE-001', 'Galaxy S23',           'andes-1', 'ANDES', 'Celular',               'no_disponible', 'usado',           'samsung',  'galaxy s23',     2023, 'negro',  'snapdragon 8',  '8 gb',  '256 gb'),
    ('BOR-NB-001', 'ThinkPad X1 Carbon',   'boreal-1',  'BOREAL',  'Notebook',              'en_uso',        'nuevo',           'lenovo',   'x1 carbon',      2024, 'negro',  'intel core i7', '32 gb', '1 tb ssd'),
    ('BOR-NB-002', 'MacBook Pro 16',       'boreal-1',  'BOREAL',  'Notebook',              'reservado',     'nuevo',           'apple',    'macbook pro 16', 2023, 'gris',   'apple m2 pro',  '32 gb', '1 tb ssd'),
    ('BOR-NB-003', 'ZenBook 14',           'boreal-1',  'BOREAL',  'Notebook',              'disponibles',   'reacondicionado', 'asus',     'zenbook 14',     2022, 'azul',   'amd ryzen 7',   '16 gb', '512 gb ssd'),
    ('BOR-CM-001', 'Cámara Lumix S5',      'boreal-1',  'BOREAL',  'Cámara',                'disponibles',   'nuevo',           'panasonic','lumix s5',       2023, 'negro',  'no aplica',     'no aplica', '128 gb sd'),
    ('BOR-MN-001', 'Monitor Odyssey 32',   'boreal-1',  'BOREAL',  'Monitor',               'chatarra',      'usado',           'samsung',  'odyssey g5',     2019, 'negro',  'no aplica',     'no aplica', 'no aplica'),
    ('COS-NB-001', 'Latitude 7430',        'costa-1',  'COSTA',  'Notebook',              'disponibles',   'nuevo',           'dell',     'latitude 7430',  2023, 'gris',   'intel core i7', '16 gb', '512 gb ssd'),
    ('COS-TB-001', 'Galaxy Tab S9',        'costa-1',  'COSTA',  'Tablet',                'disponibles',   'sellado',         'samsung',  'galaxy tab s9',  2024, 'grafito','snapdragon 8',  '8 gb',  '128 gb')
) v(codigo, nombre, bodega, agencia, subcategoria, estado, inicial, marca, modelo, anio, color, cpu, ram, disco)
JOIN bodega_ti.estado e ON e.codigo = v.estado
JOIN bodega_ti.estado_inicial_articulo ei ON ei.estado_inicial_articulo = v.inicial;

-- Un kit: el iMac y sus tres accesorios comparten `uuid_relacion`, y el equipo
-- padre guarda en `incluidos` el uuid de cada accesorio.
UPDATE bodega_ti.articulo SET uuid_relacion = pg_temp.id('kit/imac')
WHERE codigo IN ('AND-AO-001', 'AND-TE-001', 'AND-MO-001', 'AND-CA-001');

UPDATE bodega_ti.articulo SET incluidos = jsonb_build_object(
    'teclado',            pg_temp.id('articulo/AND-TE-001'),
    'mouse',              pg_temp.id('articulo/AND-MO-001'),
    'cable_alimentacion', pg_temp.id('articulo/AND-CA-001'))
WHERE codigo = 'AND-AO-001';

-- ------------------------------------------------------------------- Préstamos
-- Uno por cada momento del flujo. `pedido` y `entregado` son días atrás; `plazo`
-- son los días de préstamo desde la entrega.
CREATE TEMP TABLE prestamo ON COMMIT DROP AS
SELECT * FROM (VALUES
    ('REQ-DEMO-001', 'lider.andes@example.com',       'bodega.andes@example.com', 'AND-NB-001', 'DEMO-001', 'entregada',             12, 10,   30,   NULL::int, 'Rediseño de campaña'),
    ('REQ-DEMO-002', 'lider2.andes@example.com',      'bodega.andes@example.com', 'AND-NB-002', 'DEMO-005', 'extension_solicitada',  16, 14,   15,   NULL,      'Cobertura de evento'),
    ('REQ-DEMO-003', 'lider.andes@example.com',       'bodega.andes@example.com', 'AND-CM-001', 'DEMO-003', 'entregada',             26, 25,   20,   NULL,      'Grabación en terreno'),
    ('REQ-DEMO-004', 'lider.andes@example.com',       'bodega.andes@example.com', 'AND-CM-002', 'DEMO-004', 'devolucion_solicitada', 20, 18,   20,   NULL,      'Edición de piezas'),
    ('REQ-DEMO-005', 'lider.andes@example.com',       NULL,                      'AND-NB-004', 'DEMO-002', 'pendiente',              1, NULL, NULL, NULL,      'Equipo de apoyo'),
    ('REQ-DEMO-006', 'lider2.andes@example.com',      'bodega.andes@example.com', 'AND-MC-001', 'DEMO-006', 'aprobada',               2, NULL, NULL, NULL,      'Entrevistas'),
    ('REQ-DEMO-007', 'lider2.andes@example.com',      'bodega.andes@example.com', 'AND-TB-001', 'DEMO-009', 'devuelta',              50, 48,   15,   35,        'Presentación a cliente'),
    ('REQ-DEMO-008', 'lider2.andes@example.com',      'bodega.andes@example.com', 'AND-CE-001', 'DEMO-009', 'rechazada',              8, NULL, NULL, NULL,      'Pruebas de aplicación'),
    ('REQ-DEMO-009', 'lider.boreal@example.com',        'bodega.boreal@example.com',  'BOR-NB-001', 'DEMO-007', 'entregada',              7, 6,    7,    NULL,      'Producción de temporada'),
    ('REQ-DEMO-010', 'lider.boreal@example.com',        NULL,                      'BOR-NB-002', 'DEMO-008', 'pendiente',              0, NULL, NULL, NULL,      'Montaje de video')
) v(referencia, solicitante, bodeguero, articulo, persona, estado, pedido, entregado, plazo, devuelto, motivo);

INSERT INTO bodega_ti.solicitud
    (uuid, referencia, usuario_uuid, agencia_uuid, fecha_solicitud, fecha_necesaria, motivo, departamento)
SELECT pg_temp.id('solicitud/' || p.referencia), p.referencia, u.uuid, u.agencia_uuid,
       now() - make_interval(days => p.pedido), current_date - p.pedido + 2, p.motivo, 'Creatividad'
FROM prestamo p JOIN bodega_ti.usuario u ON u.correo = p.solicitante;

INSERT INTO bodega_ti.solicitud_detalle
    (uuid, solicitud_uuid, articulo_uuid, estado_uuid, bodeguero_uuid, persona_uuid,
     fecha_evaluacion, fecha_entrega, dias_prestamo, fecha_devolucion_prevista,
     fecha_devolucion_real, fecha_extension_solicitada, motivo_extension,
     motivo_devolucion, comentarios_devolucion)
SELECT pg_temp.id('linea/' || p.referencia), pg_temp.id('solicitud/' || p.referencia),
       pg_temp.id('articulo/' || p.articulo), es.uuid,
       pg_temp.id('usuario/' || p.bodeguero), pg_temp.id('persona/' || p.persona),
       CASE WHEN p.bodeguero IS NOT NULL
            THEN now() - make_interval(days => COALESCE(p.entregado, p.pedido - 1)) END,
       now() - make_interval(days => p.entregado),
       p.plazo,
       ((now() - make_interval(days => p.entregado)) AT TIME ZONE 'UTC')::date + p.plazo,
       now() - make_interval(days => p.devuelto),
       CASE WHEN p.estado = 'extension_solicitada' THEN current_date + 10 END,
       CASE WHEN p.estado = 'extension_solicitada' THEN 'El evento se extendió una semana.' END,
       CASE WHEN p.estado IN ('devolucion_solicitada', 'devuelta') THEN 'fin_periodo' END,
       CASE WHEN p.estado IN ('devolucion_solicitada', 'devuelta') THEN 'Se entrega con su estuche.' END
FROM prestamo p JOIN bodega_ti.estado_solicitud es ON es.nombre = p.estado;

-- Custodia: quién tiene en la mano cada equipo que salió de bodega. El que ya
-- pidió devolución sigue en manos del integrante hasta que bodega lo recibe.
INSERT INTO bodega_ti.asignacion (solicitud_detalle_uuid, persona_uuid, fecha_asignacion, descripcion)
SELECT pg_temp.id('linea/' || referencia), pg_temp.id('persona/' || persona),
       now() - make_interval(days => entregado), 'Creada al confirmar la entrega de bodega.'
FROM prestamo
WHERE entregado IS NOT NULL AND devuelto IS NULL AND persona IS NOT NULL;

INSERT INTO bodega_ti.reserva (articulo_uuid, usuario_uuid, reservado_desde, reservado_hasta, estado)
SELECT pg_temp.id('articulo/' || articulo), pg_temp.id('usuario/' || solicitante),
       now() - make_interval(days => pedido),
       now() - make_interval(days => pedido) + interval '10 minutes', 'activa'
FROM prestamo WHERE estado IN ('pendiente', 'aprobada');

INSERT INTO bodega_ti.notificacion (solicitud_detalle_uuid, usuario_uuid, tipo, canal, fecha_envio, fecha_leida)
SELECT pg_temp.id('linea/' || referencia), pg_temp.id('usuario/' || solicitante),
       CASE estado WHEN 'rechazada' THEN 'rechazo'
                   WHEN 'devuelta' THEN 'devolucion_confirmada'
                   ELSE 'aprobacion' END,
       'plataforma',
       now() - make_interval(days => COALESCE(devuelto, entregado, pedido - 1)),
       CASE WHEN entregado IS NOT NULL THEN now() - make_interval(days => COALESCE(devuelto, entregado)) END
FROM prestamo WHERE estado <> 'pendiente';

COMMIT;
