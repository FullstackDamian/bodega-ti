# BodegaTI

Aplicación web para gestionar una bodega de equipos tecnológicos: inventario,
solicitudes, entregas, prórrogas y devoluciones, con seguimiento de quién tiene
cada equipo.

**Angular 19 · FastAPI · PostgreSQL 18 · Docker**

Las empresas, personas y equipos que aparecen son ficticios.

## Qué hace

- **Inventario** por agencia y bodega, con kits (un equipo y sus accesorios),
  fotos, códigos QR y reportes en PDF.
- **Préstamos** con su ciclo completo: solicitud, aprobación, entrega, prórroga
  y devolución.
- **Cuadrillas**: un líder pide equipos para su gente, y el sistema registra qué
  persona tiene cada uno, los traspasos y las renovaciones.
- **Avisos en vivo** por WebSocket, incluidos los de plazos por vencer.
- **Roles**: administrador, bodeguero, líder y colaborador, cada uno limitado a
  su agencia.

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
   | `lider.andes@example.com` | Líder con dos cuadrillas |
   | `colaborador.andes@example.com` | Colaborador |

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

### Volver al estado inicial

**Borra** todo lo que hayas cambiado:

```bash
docker compose down -v
docker compose up -d --build
```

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
