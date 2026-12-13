from pydantic import BaseModel


class CategoriaArbolResponse(BaseModel):
    bodegas: list[dict]
    categorias_bodegas: list[dict]
