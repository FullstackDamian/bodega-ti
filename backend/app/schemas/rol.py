from pydantic import BaseModel, Field


class RolBase(BaseModel):
    nombre: str = Field(..., max_length=30)
    descripcion: str | None = None
    codigo: str | None = Field(None, max_length=40)


class RolCreate(RolBase):
    pass


class RolResponse(RolBase):
    uuid: str
    codigo: str

    class Config:
        from_attributes = True
