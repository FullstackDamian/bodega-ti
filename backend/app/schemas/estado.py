from pydantic import BaseModel


class EstadoResponse(BaseModel):
    uuid: str
    estado: str
    codigo: str
    color: str | None = None
    texto_color: str | None = None

    class Config:
        from_attributes = True
