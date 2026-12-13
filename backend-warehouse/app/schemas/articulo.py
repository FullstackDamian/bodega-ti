import json
import re
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

NO_APLICA = "no aplica"

ESPECIFICACION_DEFAULT: dict[str, str] = {
    "procesador": NO_APLICA,
    "ram": NO_APLICA,
    "almacenamiento": NO_APLICA,
    "grafica": NO_APLICA,
}
CONDICIONES_DEFAULT: dict[str, str] = {
    "condiciones_fisicas": NO_APLICA,
    "condiciones_esteticas": NO_APLICA,
    "condiciones_funcionales": NO_APLICA,
    "fallas_internas": NO_APLICA,
}
# Defaults mínimos; el cliente puede enviar solo las claves del perfil.
INCLUIDOS_DEFAULT: dict[str, str] = {}

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def _texto_ficha(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        return NO_APLICA
    return text.lower()


def _valor_json(value: Any) -> str:
    if value is None:
        return NO_APLICA
    text = str(value).strip()
    if not text:
        return NO_APLICA
    if _UUID_RE.match(text):
        return text.lower()
    return text.lower()


def uuids_de_incluidos(incluidos: dict[str, Any] | None) -> list[str]:
    """UUID de accesorios reales en el JSON `incluidos` (ignora «no aplica»)."""
    if not incluidos:
        return []
    vistos: list[str] = []
    for raw in incluidos.values():
        text = str(raw or "").strip().lower()
        if _UUID_RE.match(text) and text not in vistos:
            vistos.append(text)
    return vistos


def _json_ficha(
    value: Any,
    defaults: dict[str, str],
) -> dict[str, Any]:
    """Normaliza JSON de ficha: vacío → 'no aplica'; conserva claves extra."""
    parsed: dict[str, Any] = {}
    if isinstance(value, str):
        text = value.strip()
        if text:
            loaded = json.loads(text)
            if isinstance(loaded, dict):
                parsed = dict(loaded)
    elif isinstance(value, dict):
        parsed = dict(value)

    out = {k: _valor_json(v) for k, v in defaults.items()} if defaults else {}
    for key, raw in parsed.items():
        out[str(key).strip().lower().replace(" ", "_")] = _valor_json(raw)
    if not out and defaults:
        return dict(defaults)
    return out if out else dict(defaults)


class ArticuloBase(BaseModel):
    codigo: str = Field(..., min_length=1)
    nombre: str = Field(..., min_length=1)
    numero_serie: str | None = None
    subcategoria_uuid: str
    bodega_uuid: str
    agencia_uuid: str
    uuid_estado: str
    uuid_estado_inicial_articulo: str | None = None
    marca: str = NO_APLICA
    modelo: str = NO_APLICA
    anio: date | None = None
    color: str = NO_APLICA
    especificacion: dict[str, Any] = Field(
        default_factory=lambda: dict(ESPECIFICACION_DEFAULT)
    )
    condiciones: dict[str, Any] = Field(
        default_factory=lambda: dict(CONDICIONES_DEFAULT)
    )
    incluidos: dict[str, Any] = Field(default_factory=dict)

    @field_validator("especificacion", mode="before")
    @classmethod
    def _parse_especificacion(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, ESPECIFICACION_DEFAULT)

    @field_validator("condiciones", mode="before")
    @classmethod
    def _parse_condiciones(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, CONDICIONES_DEFAULT)

    @field_validator("incluidos", mode="before")
    @classmethod
    def _parse_incluidos(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, INCLUIDOS_DEFAULT)


class ArticuloCreate(BaseModel):
    """Alta de artículo. Si `codigo` viene vacío/null, el backend lo genera."""

    codigo: str | None = None
    nombre: str = Field(..., min_length=1)
    numero_serie: str = Field(..., min_length=1)
    subcategoria_uuid: str
    bodega_uuid: str
    agencia_uuid: str
    uuid_estado: str
    uuid_estado_inicial_articulo: str
    marca: str | None = Field(default=None, validate_default=True)
    modelo: str | None = Field(default=None, validate_default=True)
    anio: date | None = None
    color: str | None = Field(default=None, validate_default=True)
    especificacion: dict[str, Any] | None = Field(default=None, validate_default=True)
    condiciones: dict[str, Any] | None = Field(default=None, validate_default=True)
    incluidos: dict[str, Any] | None = Field(default=None, validate_default=True)
    # Foto opcional, en data URL y ya comprimida. Va a la tabla `articulo_imagen`.
    imagen: str | None = Field(default=None, max_length=60_000)

    @field_validator("codigo")
    @classmethod
    def _codigo_vacio_a_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text if text else None

    @field_validator("numero_serie")
    @classmethod
    def _numero_serie_requerido(cls, value: str) -> str:
        text = (value or "").strip()
        if not text:
            raise ValueError("El número de serie es obligatorio.")
        return text

    @field_validator("marca", "modelo", "color", mode="before")
    @classmethod
    def _normalizar_texto_ficha(cls, value: str | None) -> str:
        return _texto_ficha(value if isinstance(value, str) else None)

    @field_validator("especificacion", mode="before")
    @classmethod
    def _normalizar_especificacion(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, ESPECIFICACION_DEFAULT)

    @field_validator("condiciones", mode="before")
    @classmethod
    def _normalizar_condiciones(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, CONDICIONES_DEFAULT)

    @field_validator("incluidos", mode="before")
    @classmethod
    def _normalizar_incluidos(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, INCLUIDOS_DEFAULT)


class ArticuloUpdate(BaseModel):
    """Solo campos editables — codigo y numero_serie no estan en el contrato."""

    nombre: str = Field(..., min_length=1)
    subcategoria_uuid: str
    bodega_uuid: str
    agencia_uuid: str
    uuid_estado: str
    uuid_estado_inicial_articulo: str
    marca: str | None = Field(default=None, validate_default=True)
    modelo: str | None = Field(default=None, validate_default=True)
    anio: date | None = None
    color: str | None = Field(default=None, validate_default=True)
    especificacion: dict[str, Any] | None = Field(default=None, validate_default=True)
    condiciones: dict[str, Any] | None = Field(default=None, validate_default=True)
    incluidos: dict[str, Any] | None = Field(default=None, validate_default=True)
    # Foto opcional (data URL). None = no cambiar; "" = quitar foto.
    imagen: str | None = Field(default=None, max_length=60_000)

    @field_validator("marca", "modelo", "color", mode="before")
    @classmethod
    def _normalizar_texto_ficha(cls, value: str | None) -> str:
        return _texto_ficha(value if isinstance(value, str) else None)

    @field_validator("especificacion", mode="before")
    @classmethod
    def _normalizar_especificacion_update(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, ESPECIFICACION_DEFAULT)

    @field_validator("condiciones", mode="before")
    @classmethod
    def _normalizar_condiciones(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, CONDICIONES_DEFAULT)

    @field_validator("incluidos", mode="before")
    @classmethod
    def _normalizar_incluidos(cls, value: Any) -> dict[str, Any]:
        return _json_ficha(value, INCLUIDOS_DEFAULT)


class ArticuloResponse(ArticuloBase):
    uuid: str
    estado_nombre: str
    estado_codigo: str
    estado_color: str | None = None
    estado_texto_color: str | None = None
    uuid_estado_inicial_articulo: str | None = None
    estado_inicial_nombre: str | None = None
    estado_inicial_color: str | None = None
    estado_inicial_texto_color: str | None = None
    fecha_creacion: datetime
    uuid_relacion: str | None = None
    subcategoria_nombre: str | None = None
    categoria_nombre: str | None = None
    agencia_nombre: str | None = None
    imagen_url: str | None = None
    # Quien TIENE el equipo: el integrante si hay asignación viva, el líder si
    # no. `lider_nombre` es siempre el líder, para que la pantalla pueda
    # mostrar la cadena completa y el buscador siga encontrando por ambos.
    asignado_a: str | None = None
    lider_nombre: str | None = None
    # 'por_tiempo' | 'permanente'. Sin este campo una devolución nula se lee
    # como dato faltante en vez de como «no vence nunca».
    tipo_asignacion: str | None = None
    fecha_devolucion_prevista: date | None = None
    aprobado_por: str | None = None

    class Config:
        from_attributes = True


class ArticuloBusquedaResponse(BaseModel):
    """Fila de v_articulo_busqueda — listado/filtro enriquecido (sin JSON de ficha)."""

    articulo_uuid: str
    codigo: str
    nombre: str
    numero_serie: str | None = None
    marca: str
    modelo: str
    anio: date | None = None
    anio_numero: int | None = None
    color: str
    fecha_creacion: datetime
    agencia_uuid: str
    agencia_nombre: str
    agencia_codigo: str | None = None
    bodega_uuid: str
    bodega_nombre: str
    categoria_uuid: str
    categoria_nombre: str
    subcategoria_uuid: str
    subcategoria_nombre: str
    uuid_estado: str
    estado_nombre: str
    estado_codigo: str | None = None
    estado_color: str | None = None
    estado_texto_color: str | None = None
    uuid_estado_inicial_articulo: str | None = None
    estado_inicial_nombre: str | None = None
    estado_inicial_color: str | None = None
    estado_inicial_texto_color: str | None = None
    uuid_relacion: str | None = None
    kit_padre_uuid: str | None = None
    kit_padre_nombre: str | None = None
    imagen_url: str | None = None
    # Mismo contrato que ArticuloResponse: el buscador y el listado comparten
    # la LATERAL, así que no pueden divergir en los campos que exponen.
    asignado_a: str | None = None
    lider_nombre: str | None = None
    tipo_asignacion: str | None = None
    fecha_devolucion_prevista: date | None = None
    aprobado_por: str | None = None

    @field_validator("anio_numero", mode="before")
    @classmethod
    def _anio_a_int(cls, value: Any) -> int | None:
        if value is None:
            return None
        return int(value)

    class Config:
        from_attributes = True
