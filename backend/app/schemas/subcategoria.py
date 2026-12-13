from pydantic import BaseModel, Field


class SubcategoriaBase(BaseModel):
    nombre: str = Field(..., min_length=1)
    categoria_uuid: str


class SubcategoriaCreate(SubcategoriaBase):
    pass


class SubcategoriaResponse(SubcategoriaBase):
    uuid: str
    agencia_uuid: str

    class Config:
        from_attributes = True
