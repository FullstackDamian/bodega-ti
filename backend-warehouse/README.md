# BodegaTI: backend

API en FastAPI con asyncpg. Para ponerla en marcha, mira el
[README principal](../README.md).

## Decisiones de diseño

| Decisión | Dónde | Por qué |
|---|---|---|
| Capas: ruta, servicio, repositorio | Todo el proyecto | Las rutas no saben SQL y los repositorios no saben reglas de negocio |
| asyncpg sin ORM | `app/db/db_manager.py` | Control total del SQL. Si el pool se satura, responde 503 en vez de dejar la petición colgada |
| Transacciones explícitas | `app/services/solicitud_service.py` | Entregar un equipo, cambiar su estado y registrar quién lo tiene ocurre todo o nada |
| Reserva atómica con un `UPDATE` condicional | `app/repositories/reserva_repository.py` | Dos personas no pueden reservar el mismo equipo, sin depender de un `if` en Python |
| Reglas en la base: índices parciales y `CHECK` | `database/01_esquema.sql` | Un equipo no puede estar en dos manos a la vez, lo escriba quien lo escriba |
| Bcrypt fuera del bucle de eventos | `app/core/security.py` | Es trabajo de CPU y bloquearía las demás peticiones |
| Acceso por rol y por agencia | `app/api/deps.py`, `app/core/tenant.py` | Cada usuario ve solo lo de su agencia |
| `LISTEN`/`NOTIFY` para los avisos | `app/core/avisos_vivos.py` | Avisos en vivo sin añadir otro servicio |

Las tablas están descritas en [`docs/`](docs/) y las pruebas, en
[`tests/README.md`](tests/README.md).
