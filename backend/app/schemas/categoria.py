from pydantic import BaseModel, Field


class CategoriaBase(BaseModel):
    nombre: str = Field(..., min_length=1)


class CategoriaCreate(CategoriaBase):
    agencia_uuid: str


class CategoriaResponse(CategoriaBase):
    uuid: str

    class Config:
        from_attributes = True
