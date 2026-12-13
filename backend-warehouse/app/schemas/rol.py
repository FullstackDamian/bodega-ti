from pydantic import BaseModel, Field


class RolBase(BaseModel):
    nombre: str = Field(..., max_length=30)
    descripcion: str | None = None


class RolUpdate(RolBase):
    """Solo la etiqueta: el código es el que usan los permisos."""


class RolResponse(RolBase):
    uuid: str
    codigo: str

    class Config:
        from_attributes = True
