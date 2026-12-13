-- Tabla para la foto de cada artículo.
--
-- Solo para bases creadas antes de este cambio. Las nuevas ya salen así.
-- Se puede ejecutar más de una vez y no toca ningún dato.
--
-- Antes las fotos eran archivos en `images/articulos`. Esos archivos no se
-- importan: si tenías alguna, vuelve a subirla desde la ficha del artículo.

BEGIN;

CREATE TABLE IF NOT EXISTS bodega_ti.articulo_imagen (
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

COMMIT;
