# BodegaTI

Aplicación web para gestionar una bodega de equipos tecnológicos: inventario,
solicitudes, entregas, prórrogas y devoluciones, con seguimiento de quién tiene
cada equipo.

**Angular 19 · FastAPI · PostgreSQL 18 · Docker**

Las empresas, personas y equipos que aparecen son ficticios.

## Qué hace

- **Inventario** por agencia y bodega, con kits (un equipo y sus accesorios),
  fotos, códigos QR y reportes en PDF. Cada categoría puede llevar su propio
  icono, que se sube desde Configuración.
- **Préstamos** con su ciclo completo: solicitud, aprobación, entrega, prórroga
  y devolución.
- **Cuadrillas**: un líder pide equipos para su gente, y el sistema registra qué
  persona tiene cada uno, los traspasos y las renovaciones.
- **Avisos en vivo** por WebSocket, incluidos los de plazos por vencer.
- **Roles**: administrador, bodeguero, Team Leader y Team Member. Quien trabaja
  en un equipo se crea ya con el suyo: el líder lo dirige y pide los artículos;
  el miembro pertenece a él y los recibe.

## Capturas

**Inventario.** Existencias por estado y agencia, con los últimos movimientos.

![Panel de inventario con totales por estado, gráfico y movimientos recientes](docs/capturas/inventario.png)

**Movimientos.** Préstamos activos, por vencer y vencidos, y las solicitudes que esperan decisión.

![Panel de movimientos con las entregas activas y el flujo de solicitudes](docs/capturas/movimientos.png)

| Solicitar un equipo | Equipo del líder |
|---|---|
| ![Catálogo de equipos disponibles para solicitar](docs/capturas/solicitar.png) | ![Integrantes de las cuadrillas y los equipos que tienen](docs/capturas/mi-equipo.png) |

| Acceso | En el móvil |
|---|---|
| ![Pantalla de inicio de sesión](docs/capturas/acceso.png) | ![Existencias y equipo del líder en un teléfono](docs/capturas/movil.png) |

## Ponerlo en marcha

Solo necesitas [Docker](https://www.docker.com/products/docker-desktop/).

1. Copia `.env.example` como `.env`.
2. Rellena en `.env` dos valores:
   - `DB_PASSWORD`: la contraseña que quieras para la base local.
   - `SECRET_KEY`: una cadena aleatoria de 32 caracteres o más. Por ejemplo, la
     que devuelve `docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(64))"`
3. Levanta todo:

   ```bash
   docker compose up -d --build
   ```

4. Abre <http://localhost:8080> y entra con una de estas cuentas. La contraseña
   de todas es `BodegaDemo2026`.

   | Correo | Perfil |
   |---|---|
   | `admin@example.com` | Administrador, ve todas las agencias |
   | `bodega.andes@example.com` | Bodeguero: aprueba, entrega y recibe |
   | `lider.andes@example.com` | Team Leader con dos equipos |
   | `miembro.andes@example.com` | Team Member del equipo Contenidos |

Son cuentas de demostración, para uso local: no las publiques en un servidor
abierto.

## La base de datos

Docker la crea sola la primera vez. Para verla desde DBeaver, DataGrip o
pgAdmin:

| Campo | Valor |
|---|---|
| Host | `localhost` |
| Puerto | `5433` |
| Base de datos | `bodega_ti` |
| Usuario | `bodega` |
| Contraseña | la de `DB_PASSWORD` en tu `.env` |

Las tablas están en el esquema `bodega_ti`.

### Crearla en tu propio PostgreSQL

Sirve cualquier PostgreSQL 14 o superior:

1. Crea una base vacía: `CREATE DATABASE bodega_ti;`
2. Conéctate a ella y ejecuta estos ficheros en orden, cada uno entero, como
   script (en DBeaver, `Alt+X`).

   | Fichero | Qué crea |
   |---|---|
   | [`01_esquema.sql`](backend-warehouse/database/01_esquema.sql) | Tablas, restricciones, índices y vistas |
   | [`02_catalogos.sql`](backend-warehouse/database/02_catalogos.sql) | Roles, estados y tipos de asignación. Obligatorio |
   | [`03_datos_demo.sql`](backend-warehouse/database/03_datos_demo.sql) | Datos ficticios y cuentas de demostración. Opcional |

3. Pon en `.env` el host, el puerto (normalmente `5432`) y el usuario de tu
   servidor, y arranca la aplicación como se explica en «Desarrollo».

### Actualizar una base que ya tenías

Docker solo crea la base la primera vez. Si la tuya es anterior al 13-12-2026,
ejecuta estos scripts una vez, en este orden. No borran datos:

1. [`2026-12-13_roles_y_equipos.sql`](backend-warehouse/database/actualizaciones/2026-12-13_roles_y_equipos.sql):
   los cuatro roles. Al final lista las cuentas que se han quedado sin equipo.
2. [`2026-12-13_icono_de_categoria.sql`](backend-warehouse/database/actualizaciones/2026-12-13_icono_de_categoria.sql):
   la columna para el icono propio de cada categoría.
3. [`2026-12-13_foto_de_articulo.sql`](backend-warehouse/database/actualizaciones/2026-12-13_foto_de_articulo.sql):
   la tabla para las fotos de los artículos.

### Volver al estado inicial

**Borra** todo lo que hayas cambiado:

```bash
docker compose down -v
docker compose up -d --build
```

## Códigos QR

Cada equipo puede llevar una etiqueta QR. Al escanearla con el teléfono se abre
la ficha del equipo, después de iniciar sesión.

### Por qué no sirve `localhost`

- **El QR guarda una dirección web.** En el teléfono, `localhost` es el propio
  teléfono y no tu equipo, así que la aplicación no genera etiquetas con esa
  dirección.
- **La cámara exige HTTPS.** Los navegadores la bloquean en páginas `http://`
  abiertas con una IP.

El arranque normal solo es visible en tu equipo y va por HTTP. Para usar los QR
hay que levantar la aplicación en **modo red local**.

### Configurarlo

1. Conecta el equipo y el teléfono a la **misma red**.

2. Averigua la IP de tu equipo: `ipconfig` en Windows (la «Dirección IPv4»),
   `ip addr` en Linux o `ipconfig getifaddr en0` en Mac. Será parecida a
   `192.168.1.20`.

3. Levanta la aplicación en modo red local. Crea un certificado la primera vez y
   no hay que editar ningún fichero:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.lan.yml up -d --build
   ```

4. **En tu equipo**, abre `https://TU-IP:8443` (con tu IP, no con `localhost`).
   El navegador avisará de que la conexión no es privada, porque el certificado
   es propio: elige «Configuración avanzada» y continúa.

5. Entra como bodeguero o administrador y ve a **Configuración → QR**. En «URL
   base» debe aparecer `https://TU-IP:8443`; si no, pulsa **Usar origen de esta
   pestaña**.

6. Elige un equipo, pulsa **Generar código QR** y descarga la etiqueta.

7. Escanéala con la cámara del teléfono. La primera vez también tendrás que
   aceptar allí el aviso del certificado.

También se puede escanear desde la propia aplicación, en **Leer / verificar** o
al solicitar un equipo.

### Volver al modo normal

```bash
docker compose up -d
```

El modo red local deja la aplicación al alcance de cualquiera en tu red, y las
cuentas de demostración tienen la contraseña a la vista. Úsalo en una red de
confianza y ciérralo al terminar.

### Si algo falla

| Qué ocurre | Qué hacer |
|---|---|
| El teléfono no abre la página | Comprueba que está en la misma wifi, sin datos móviles ni VPN. Las redes de invitados suelen aislar los dispositivos |
| Se abre en tu equipo pero no en el teléfono | El firewall bloquea el puerto. En Windows, permite **Docker Desktop Backend** en «Permitir una aplicación a través de Firewall» |
| La cámara no arranca | La dirección debe empezar por `https://`, y el navegador debe tener permiso de cámara |
| Las etiquetas dejaron de funcionar | Cambió la IP de tu equipo, y cada etiqueta lleva la que tenía al crearse. Reserva una IP fija en el router o vuelve a generarlas |
| El puerto 8443 está ocupado | Añade `LAN_PORT=9443` al `.env` y usa ese puerto en la dirección |

Para etiquetas definitivas conviene un servidor con dominio y certificado
propios: la dirección no cambia y no aparece ningún aviso.

## Desarrollo

Con Python 3.12 y Node 20, para que los cambios se vean al guardar:

```bash
docker compose up -d --wait db   # omítelo si usas tu propio PostgreSQL

cd backend-warehouse
python -m venv venv
venv\Scripts\activate            # source venv/bin/activate en Linux o Mac
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8000
```

En otra terminal:

```bash
cd frontend-warehouse
npm install
npm start
```

La web queda en <http://localhost:4200> y la documentación de la API en
<http://localhost:8000/docs>.

### Pruebas

```bash
cd backend-warehouse && pytest       # usa la base, con los datos de demostración
cd frontend-warehouse && npm test
```

Las del backend revierten todo lo que escriben.

## Estructura

```
backend-warehouse/    API: rutas, servicios, repositorios con SQL y pruebas
  database/           los tres ficheros SQL
  docs/               diccionario de las tablas
frontend-warehouse/   aplicación Angular
docs/capturas/        imágenes de este README
```

Las decisiones de diseño del backend están en [backend-warehouse/README.md](backend-warehouse/README.md).

## Limitaciones conocidas

- El token de renovación de sesión no se puede revocar desde el servidor. Habría
  que resolverlo antes de exponer la aplicación a internet.
- Los avisos por correo no se envían: solo funcionan los de la plataforma.
