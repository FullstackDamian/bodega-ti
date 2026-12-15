# Pruebas de BodegaTI

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest
```

Tarda unos 20 segundos. No hace falta levantar la API: las pruebas hablan con
la base directamente.

## Por qué corren contra la base de verdad

Casi todas las reglas de este sistema viven **dentro del `WHERE` de una
escritura** — índices parciales, `NOT EXISTS`, un CTE con banderas. Una base
falsa o un doble en Python no ejecutarían ese SQL, así que la prueba estaría
comprobando el andamio en vez del sistema. Es la misma razón por la que
`test_puertas.py` llama a los repositorios y no a los endpoints: un `if` en
Python que se adelantara al `WHERE` daría verde igual, y ese fue exactamente el
defecto que llegó a haber en el traspaso.

**Nada de lo que escriben sobrevive.** Cada prueba recibe una conexión con una
transacción ya abierta que se revierte al terminar, pase lo que pase. Dos
pruebas nunca se ven entre sí.

Lo único que las pruebas leen de la base real son los catálogos —roles, estados,
agencias, un artículo cualquiera— y un usuario con rol `admin` para las llamadas
que lo exigen. Si la base no tiene ninguna de esas cosas, la fixture lo dice con
un mensaje claro en vez de fallar de forma rara.

## Qué hay en cada módulo

| Fichero | Qué vigila |
|---|---|
| `test_invariante.py` | *Toda persona activa pertenece a una cuadrilla con líder activo.* Ejecuta cada operación conocida y comprueba el invariante **después**. Es la red que delata una puerta nueva. |
| `test_puertas.py` | Las diez escrituras con guarda, una por una, en las dos direcciones: con la condición rota no escribe, con la condición sana sí. |
| `test_endpoints_organizacion.py` | El código HTTP y el **mensaje**. Los 409 de este sistema prescriben una salida; hay una prueba que la recorre entera para comprobar que sigue siendo cierta. |
| `test_equipo_obligatorio.py` | Que un Team Leader o un Team Member no existan sin equipo, y que ningún cambio de rol, agencia o equipo deje artículos fuera de su bodega. |
| `test_categoria_icono.py` | Que el icono propio de una categoría solo pueda ser un trazo, en la API y en la base. |
| `test_articulo_imagen.py` | Que la foto de un artículo pese poco, sea WebP o JPEG y solo la vea su agencia. |
| `test_custodias.py` | Nacer, cerrarse y volver a abrirse. `reabrir_ultimo_retorno` es la escritura más guardada del repositorio —cuatro condiciones— y no tenía ni el camino feliz cubierto. |
| `test_notificaciones.py` | Que el aviso nazca al decidir, que llegue solo a su dueño, y que marcarlo como visto sea honesto. |
| `test_avisos_vivos.py` | El empujón en tiempo real. La prueba que sostiene el diseño: **un `NOTIFY` dentro de una transacción revertida no sale**. Es una garantía de Postgres, no del código, así que se comprueba ejecutándola. |

`conftest.py` tiene las fixtures y `fabricas.py` los registros de usar y tirar.

## Lo que todavía NO cubre

Un mapa de los doce guiones sueltos que precedieron a esta suite dejó claro qué
falta. Lo que queda es un bloque entero, no cabos sueltos:

**La puerta de bodega al traspaso entre integrantes** (`A5` del roadmap). Todo
el recorrido de una renovación con destino «reasignar»: bodega aprueba y nace
la custodia del receptor, bodega rechaza y el equipo se manda a devolución, el
kit genera una petición por línea y una sola decisión desde el padre las
resuelve todas. También la guarda de la doble decisión —dos bodegueros no
resuelven dos veces la misma petición— y la de aprobar el traspaso de un equipo
que ya volvió a la estantería.

Ese flujo tenía un guion suelto, `prueba_puerta.py`, con dieciocho escenarios y
**ninguna aserción**: todo eran `print` con comentarios `<-- debe ser True` que
un humano leía. Es decir, nunca podía fallar. Portarlo es convertir observación
en verificación, y necesita fábricas nuevas —un artículo temporal y una sesión
de bodeguero— que aquí todavía no existen.

## Añadir una operación al invariante

Cuando aparezca una escritura nueva que pueda tocar el anclaje, se le añade una
entrada a `OPERACIONES` en `test_invariante.py`:

```python
async def _op_lo_que_sea(conexion, agencia, otra):
    equipo = await F.montar_equipo(conexion, agencia, integrantes=1)
    await MiRepositorio(conexion).lo_que_sea(...)

OPERACIONES = {
    ...
    "descripción en cristiano": _op_lo_que_sea,
}
```

No hace falta escribir aserciones: la prueba comprueba el invariante sola. Da
igual si la operación se permite o se rechaza; lo que no puede pasar es que
quede gente activa sin líder.

## Un detalle de Postgres que muerde

Una violación de unicidad **aborta la transacción entera**, no solo la
sentencia. Toda prueba que espere una `UniqueViolationError` tiene que abrir un
punto de retorno, o se lleva por delante lo que venga después:

```python
async with savepoint():
    with pytest.raises(AppError):
        ...
```

## Linter y tipos

```bash
ruff check app/ tests/
mypy app/
```

`tests/` está limpio. En `app/` quedan **22 avisos heredados** que no se han
tocado a propósito: entrarían en el mismo commit que la suite y cada uno cambia
código que hoy funciona. Son la lista para ir quemando:

| Regla | Nº | Qué es |
|---|---|---|
| `UP017` | 10 | `datetime.timezone.utc` → `datetime.UTC` |
| `B904` | 4 | `raise` dentro de un `except` sin `from` — se pierde la causa original |
| `SIM102` | 3 | dos `if` anidados que son uno |
| `SIM108` | 2 | `if/else` que es una expresión |
| `E741` | 2 | variable llamada `l` |
| `SIM103` | 1 | `if cond: return True` |

Los `B904` son los únicos con consecuencia real: al perder la causa, un fallo
de base de datos llega al log sin la excepción que lo provocó.

`mypy app/` deja **13 avisos**, también heredados. Cinco son un falso positivo
conocido de `pydantic-settings` —`Settings()` se construye leyendo el entorno,
y mypy pide los argumentos a mano—. Seis son `X | None` asignado a una variable
declarada sin `None`, en sitios donde un `assert` previo ya lo descarta. Y uno
señala algo de verdad:

    app/core/permisos.py:27  "UsuarioEnSesion" has no attribute "permisos"

Ese módulo no lo importa nadie y su única función fallaría si se llamara: es un
diseño de permisos finos que se empezó y no se terminó. Hoy la autorización va
por rol (`require_role`) y por agencia (`core/tenant.py`). Está pendiente
decidir si se completa o se borra.

**Un aviso sobre `ruff --fix`:** al aplicarlo la primera vez borró el
re-export de `app/api/deps.py` —los routers importan `assert_agencia_propia` y
compañía desde ahí— y la app dejó de arrancar. Ahora esos nombres están en un
`__all__` que lo impide. Antes de aceptar un `--fix` masivo, comprobar que
`python -c "import app.main"` sigue funcionando.
