from pydantic import BaseModel, Field


class AgenciaBase(BaseModel):
    nombre: str = Field(..., min_length=1)
    codigo: str = Field(..., min_length=1)
    activa: bool = True


class AgenciaCreate(AgenciaBase):
    pass


class AgenciaUpdate(AgenciaBase):
    pass


class AgenciaResponse(AgenciaBase):
    uuid: str

    class Config:
        from_attributes = True
