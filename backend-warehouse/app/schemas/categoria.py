from pydantic import BaseModel, Field


class CategoriaBase(BaseModel):
    nombre: str = Field(..., min_length=1)


class CategoriaCreate(CategoriaBase):
    agencia_uuid: str


class CategoriaIconoUpdate(BaseModel):
    """PNG como data URL. El tope real, en bytes, lo pone el servicio."""

    imagen: str = Field(..., max_length=200_000)


class CategoriaResponse(CategoriaBase):
    uuid: str
    # Ruta del icono que le hayan subido. Nulo: se usa el que sale de su nombre.
    icono_url: str | None = None

    class Config:
        from_attributes = True
