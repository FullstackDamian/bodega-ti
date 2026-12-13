from fastapi import APIRouter, Depends, Query

from app.api.deps import require_role
from app.schemas.ubicacion import SugerenciaDireccion, Ubicacion
from app.schemas.usuario import UsuarioEnSesion
from app.services import geocoding_service

router = APIRouter(prefix="/ubicaciones", tags=["ubicaciones"])

_ROLES_LECTURA = ("admin", "bodeguero")


@router.get("/sugerencias", response_model=list[SugerenciaDireccion])
async def sugerir_direcciones(
    q: str = Query(..., min_length=1, max_length=200),
    _usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    return await geocoding_service.sugerir_direcciones(q)


@router.get("/resolver", response_model=Ubicacion | None)
async def resolver_direccion(
    q: str = Query(..., min_length=1, max_length=500),
    _usuario: UsuarioEnSesion = Depends(require_role(*_ROLES_LECTURA)),
):
    """Convierte texto guardado en BD → coordenadas para mapa en el frontend."""
    return await geocoding_service.resolver_direccion(q)
