from pydantic import BaseModel, Field


class SugerenciaDireccion(BaseModel):
    """Resultado de autocompletado — solo se persiste `etiqueta` en la BD."""

    etiqueta: str
    latitud: float | None = None
    longitud: float | None = None


class Ubicacion(BaseModel):
    """Coordenadas resueltas desde texto; no se almacena en bodega."""

    etiqueta: str
    latitud: float = Field(..., ge=-90, le=90)
    longitud: float = Field(..., ge=-180, le=180)
