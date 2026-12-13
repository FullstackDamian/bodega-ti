from pydantic import BaseModel, Field, field_validator


def _direccion_limpia(valor: str | None) -> str | None:
    if valor is None:
        return None
    limpia = valor.strip()
    return limpia or None


class BodegaCreate(BaseModel):
    nombre: str = Field(..., min_length=1)
    agencia_uuid: str
    activa: bool = True
    direccion: str | None = Field(default=None, max_length=500)

    @field_validator("direccion", mode="before")
    @classmethod
    def normalizar_direccion_create(cls, valor: str | None) -> str | None:
        return _direccion_limpia(valor)


class BodegaUpdate(BaseModel):
    nombre: str = Field(..., min_length=1)
    agencia_uuid: str
    activa: bool
    direccion: str | None = Field(default=None, max_length=500)

    @field_validator("direccion", mode="before")
    @classmethod
    def normalizar_direccion_update(cls, valor: str | None) -> str | None:
        return _direccion_limpia(valor)


class BodegaResponse(BaseModel):
    uuid: str
    nombre: str = Field(..., min_length=1)
    agencia_uuid: str
    activa: bool
    direccion: str | None = None

    class Config:
        from_attributes = True
