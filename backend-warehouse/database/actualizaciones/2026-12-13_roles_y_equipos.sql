-- Deja los cuatro roles y une las cuentas Team Member con su equipo.
--
-- Solo para bases creadas antes del 13-12-2026. Las nuevas ya salen así.
-- Se puede ejecutar más de una vez. Si algo no cuadra, no cambia nada.
--
-- Las cuentas Colaborador pasan a Team Member. Quedan SIN equipo, porque solo
-- un administrador sabe cuál es el suyo: hay que elegirlo en la gestión de
-- usuarios. La última consulta las lista.

BEGIN;

ALTER TABLE bodega_ti.persona ADD COLUMN IF NOT EXISTS usuario_uuid uuid;

DO $$
DECLARE detalle text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'persona_usuario_uuid_key') THEN
        ALTER TABLE bodega_ti.persona
            ADD CONSTRAINT persona_usuario_uuid_key UNIQUE (usuario_uuid),
            ADD CONSTRAINT persona_usuario_uuid_fkey FOREIGN KEY (usuario_uuid)
                REFERENCES bodega_ti.usuario(uuid) ON DELETE RESTRICT;
    END IF;

    SELECT string_agg(correo, ', ') INTO detalle FROM (
        SELECT lower(btrim(correo)) AS correo FROM bodega_ti.persona
        WHERE activo AND correo IS NOT NULL
        GROUP BY 1 HAVING count(*) > 1) repetidos;
    IF detalle IS NOT NULL THEN
        RAISE EXCEPTION 'Hay integrantes activos con el mismo correo: %. Da de baja el que sobre y repite.', detalle;
    END IF;

    SELECT string_agg(codigo, ', ') INTO detalle FROM bodega_ti.rol
    WHERE codigo NOT IN ('admin', 'bodeguero', 'team_leader', 'team_member', 'colaborador');
    IF detalle IS NOT NULL THEN
        RAISE EXCEPTION 'Hay roles que la aplicación no conoce: %. Cambia el rol de sus cuentas, bórralos y repite.', detalle;
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS ux_persona_correo_activa
    ON bodega_ti.persona (lower(btrim(correo))) WHERE (activo AND (correo IS NOT NULL));

-- Quien ya dirige equipos es Team Leader, aunque su cuenta dijera otra cosa.
UPDATE bodega_ti.usuario u
SET rol_uuid = (SELECT uuid FROM bodega_ti.rol WHERE codigo = 'team_leader')
FROM bodega_ti.rol r
WHERE r.uuid = u.rol_uuid AND r.codigo IN ('colaborador', 'team_member')
  AND EXISTS (SELECT 1 FROM bodega_ti.lider l WHERE l.usuario_uuid = u.uuid AND l.activo);

UPDATE bodega_ti.usuario u
SET rol_uuid = (SELECT uuid FROM bodega_ti.rol WHERE codigo = 'team_member')
FROM bodega_ti.rol r
WHERE r.uuid = u.rol_uuid AND r.codigo = 'colaborador';

DELETE FROM bodega_ti.rol WHERE codigo = 'colaborador';

UPDATE bodega_ti.rol SET descripcion = 'Dirige al menos un equipo: pide los artículos y responde por ellos.'
WHERE codigo = 'team_leader';
UPDATE bodega_ti.rol SET descripcion = 'Pertenece a un equipo y recibe los artículos que pide su líder.'
WHERE codigo = 'team_member';

ALTER TABLE bodega_ti.rol DROP CONSTRAINT IF EXISTS ck_rol_codigo;
ALTER TABLE bodega_ti.rol ADD CONSTRAINT ck_rol_codigo
    CHECK (codigo IN ('admin', 'bodeguero', 'team_leader', 'team_member'));

-- La cuenta de demostración, si está, queda como en una instalación nueva.
UPDATE bodega_ti.usuario SET correo = 'miembro.andes@example.com'
WHERE correo = 'colaborador.andes@example.com';

INSERT INTO bodega_ti.persona (cuadrilla_uuid, nombre, rut, correo, cargo, usuario_uuid)
SELECT c.uuid, u.nombre, 'DEMO-009', u.correo, 'Asistente de contenidos', u.uuid
FROM bodega_ti.usuario u
JOIN bodega_ti.usuario jefe ON jefe.correo = 'lider2.andes@example.com'
JOIN bodega_ti.lider l ON l.usuario_uuid = jefe.uuid AND l.activo
JOIN bodega_ti.cuadrilla c ON c.lider_uuid = l.uuid AND c.activa AND c.nombre = 'Contenidos'
WHERE u.correo = 'miembro.andes@example.com'
  AND NOT EXISTS (SELECT 1 FROM bodega_ti.persona p
                  WHERE p.usuario_uuid = u.uuid OR p.rut = 'DEMO-009' OR p.correo = u.correo);

COMMIT;

-- Cuentas a las que todavía hay que darles equipo.
SELECT u.nombre, u.correo, r.nombre AS rol
FROM bodega_ti.usuario u
JOIN bodega_ti.rol r ON r.uuid = u.rol_uuid
WHERE u.activo
  AND ((r.codigo = 'team_member' AND NOT EXISTS (
            SELECT 1 FROM bodega_ti.persona p WHERE p.usuario_uuid = u.uuid AND p.activo))
    OR (r.codigo = 'team_leader' AND NOT EXISTS (
            SELECT 1 FROM bodega_ti.lider l JOIN bodega_ti.cuadrilla c ON c.lider_uuid = l.uuid AND c.activa
            WHERE l.usuario_uuid = u.uuid AND l.activo)))
ORDER BY u.nombre;
