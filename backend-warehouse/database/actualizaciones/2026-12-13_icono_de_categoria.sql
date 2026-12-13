-- Columna para el icono propio de cada categoría.
--
-- Solo para bases creadas antes de este cambio. Las nuevas ya salen así.
-- Se puede ejecutar más de una vez y no toca ningún dato.
--
-- Se guarda el trazo del dibujo (el atributo `d` de un <path> SVG de 24x24), no
-- una imagen. El CHECK solo deja pasar M, L, Z y números: ahí no cabe código.

BEGIN;

ALTER TABLE bodega_ti.categoria ADD COLUMN IF NOT EXISTS icono text;

ALTER TABLE bodega_ti.categoria DROP CONSTRAINT IF EXISTS ck_categoria_icono;
ALTER TABLE bodega_ti.categoria ADD
    CONSTRAINT ck_categoria_icono CHECK (icono ~ '^M[MLZ0-9. ]+Z$' AND length(icono) <= 8000);

COMMIT;
