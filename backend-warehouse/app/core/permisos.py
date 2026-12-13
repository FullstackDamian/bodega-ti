"""Códigos de permiso — coinciden con bodega_ti.permiso.codigo.

La sesión los trae de la BD. Un rol nuevo hereda capacidades asignándolos
en rol_permiso, sin cambiar estos identificadores.
"""

from app.schemas.usuario import UsuarioEnSesion

CATALOGO_LEER = "catalogo.leer"
CATALOGO_ESCRIBIR = "catalogo.escribir"
BODEGA_LEER = "bodega.leer"
BODEGA_ESCRIBIR = "bodega.escribir"
AGENCIA_ESCRIBIR = "agencia.escribir"
AGENCIA_CONFIGURAR = "agencia.configurar"
AGENCIA_TODAS = "agencia.todas"
ARTICULO_ESCRIBIR = "articulo.escribir"
USUARIO_LEER = "usuario.leer"
USUARIO_ESCRIBIR = "usuario.escribir"
ROL_ESCRIBIR = "rol.escribir"
SOLICITUD_CREAR = "solicitud.crear"
SOLICITUD_GESTIONAR = "solicitud.gestionar"


def tiene_permiso(usuario: UsuarioEnSesion, *codigos: str) -> bool:
    if not codigos:
        return False
    actuales = set(usuario.permisos)
    return any(codigo in actuales for codigo in codigos)
