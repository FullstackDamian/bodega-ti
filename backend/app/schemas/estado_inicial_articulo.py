from pydantic import BaseModel


class EstadoInicialArticuloResponse(BaseModel):
    uuid: str
    nombre: str
    color: str | None = None
    texto_color: str | None = None

    class Config:
        from_attributes = True
