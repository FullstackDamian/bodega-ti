from typing import Annotated

from pydantic import BaseModel, Field

# Atributo `d` de un <path> de 24x24. Solo M, L, Z y números, igual que el CHECK
# de la base: es texto que se pinta en pantalla y no debe poder llevar otra cosa.
TrazoIcono = Annotated[str, Field(pattern=r"^M[MLZ0-9. ]+Z$", max_length=8000)]


class CategoriaBase(BaseModel):
    nombre: str = Field(..., min_length=1)


class CategoriaCreate(CategoriaBase):
    agencia_uuid: str
    icono: TrazoIcono | None = None


class CategoriaIconoUpdate(BaseModel):
    """Nulo lo quita: la categoría vuelve al icono que sale de su nombre."""

    icono: TrazoIcono | None


class CategoriaResponse(CategoriaBase):
    uuid: str
    # Trazo de su icono propio. Nulo: se usa el que sale de su nombre.
    icono: str | None = None

    class Config:
        from_attributes = True
