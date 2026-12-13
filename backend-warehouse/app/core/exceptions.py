"""Excepciones de negocio y su manejo centralizado.

Regla de oro: el cliente NUNCA recibe detalles internos
de un error inesperado (stack trace, mensaje de driver de BD, etc). Esos
detalles se loggean completos en el servidor; al cliente solo llega un
mensaje genérico + código HTTP correcto.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("bodega_ti")


class AppError(Exception):
    """Base de errores de negocio conocidos — sí se muestran al cliente."""

    status_code = 400
    code = "APP_ERROR"

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


class ArticuloNoDisponibleError(AppError):
    status_code = 409
    code = "ARTICULO_NO_DISPONIBLE"

    def __init__(self, articulo_uuid: str):
        super().__init__(f"El artículo {articulo_uuid} ya no está disponible.")


class EstadoCatalogoFaltanteError(AppError):
    status_code = 500
    code = "ESTADO_CATALOGO_FALTANTE"

    def __init__(self, nombre: str):
        super().__init__(
            f"Falta el estado con código '{nombre}' en bodega_ti.estado. "
            "Agrégalo al catálogo (con codigo) e inténtalo de nuevo."
        )


class ArticuloDuplicadoError(AppError):
    status_code = 409
    code = "ARTICULO_DUPLICADO"

    def __init__(self, detail: str = "Ya existe un artículo con los mismos datos únicos."):
        super().__init__(detail)


class ArticuloAgenciaInvalidaError(AppError):
    status_code = 409
    code = "ARTICULO_AGENCIA_INVALIDA"

    def __init__(
        self,
        detail: str = "La agencia de la bodega no coincide con la de la categoría del artículo.",
    ):
        super().__init__(detail)


class ArticuloRelacionInvalidaError(AppError):
    status_code = 409
    code = "ARTICULO_RELACION_INVALIDA"


class CorreoDuplicadoError(AppError):
    status_code = 409
    code = "CORREO_DUPLICADO"

    def __init__(self, detail: str = "Ya existe un usuario con ese correo."):
        super().__init__(detail)


class RutDuplicadoError(AppError):
    """`ux_persona_rut` es único GLOBAL a todas las agencias e **incluye fichas
    dadas de baja**, así que el choque más probable no es con un compañero de
    cuadrilla sino con una ficha antigua que ya nadie ve. Por eso el mensaje
    sugiere reactivar en vez de limitarse a decir «repetido»."""

    status_code = 409
    code = "RUT_DUPLICADO"

    def __init__(
        self,
        detail: str = (
            "Ya existe una ficha con ese RUT, puede que dada de baja. "
            "Búscala entre las inactivas y reactívala en vez de crear otra."
        ),
    ):
        super().__init__(detail)


class LiderConCuadrillasError(AppError):
    """No se puede apagar a un líder —ni su ficha ni su cuenta— mientras
    dirija gente.

    Vive aquí y no en un endpoint porque hay **dos** puertas al mismo estado:
    `POST /lideres/{uuid}/desactivar` y `PUT /usuarios/{uuid}` con activo=false.
    Cerrar solo una dejaba la otra abierta, y el resultado era idéntico: los
    equipos de esa gente sin nadie que pudiera moverlos.
    """

    status_code = 409
    code = "LIDER_CON_CUADRILLAS"


class DestinatarioNoValidoError(AppError):
    """El equipo no puede nacer en manos de quien iba a recibirlo.

    Vive aquí, como `LiderConCuadrillasError`, porque hay **dos** puertas por
    las que nace una custodia —confirmar la entrega de bodega y aprobar un
    traspaso entre integrantes— y las dos acaban en el mismo INSERT. La
    condición la impone ese INSERT; esta excepción solo pone nombre al None.
    """

    status_code = 409
    code = "DESTINATARIO_NO_VALIDO"


class TraspasoInvalidoError(AppError):
    status_code = 409
    code = "TRASPASO_INVALIDO"


class CuadrillaNoAdmiteGenteError(AppError):
    """Cerrar la puerta de atrás del guardián de `desactivar_lider`.

    Prohibir apagar a un líder con gente no basta si luego se le puede meter
    gente: vaciar la cuadrilla, apagar al líder y volver a poblarla llega al
    mismo estado —integrantes con equipos y nadie que pueda moverlos— por otro
    camino. El invariante real no es «un líder siempre tiene cuadrilla», es
    **toda persona activa pertenece a una cuadrilla con líder activo**.
    """

    status_code = 409
    code = "CUADRILLA_NO_ADMITE_GENTE"


class UsuarioNoHabilitableError(AppError):
    """El usuario no puede ser líder: no existe, está inactivo, no tiene
    agencia, o su rol es de gestión (admin y bodeguero nunca poseen equipos)."""

    status_code = 409
    code = "USUARIO_NO_HABILITABLE"


class PersonaConEquiposError(AppError):
    status_code = 409
    code = "PERSONA_CON_EQUIPOS"


class EquipoRequeridoError(AppError):
    """Falta el equipo, sobra, o no corresponde al rol de la cuenta."""

    status_code = 422
    code = "EQUIPO_REQUERIDO"


class CorreoIntegranteDuplicadoError(AppError):
    """`ux_persona_correo_activa`: una persona está en un solo equipo a la vez."""

    status_code = 409
    code = "CORREO_INTEGRANTE_DUPLICADO"

    def __init__(
        self,
        detail: str = (
            "Ya hay un integrante activo con ese correo. Una persona solo puede "
            "estar en un equipo: muévela en vez de crearla otra vez."
        ),
    ):
        super().__init__(detail)


class RecursoNoEncontradoError(AppError):
    status_code = 404
    code = "RECURSO_NO_ENCONTRADO"


class CredencialesInvalidasError(AppError):
    status_code = 401
    code = "CREDENCIALES_INVALIDAS"

    def __init__(self):
        super().__init__("Correo o contraseña incorrectos.")


class PasswordIncorrectaError(AppError):
    status_code = 400
    code = "PASSWORD_INCORRECTA"

    def __init__(self, detail: str = "La contraseña actual es incorrecta."):
        super().__init__(detail)


class PermisoDenegadoError(AppError):
    status_code = 403
    code = "PERMISO_DENEGADO"

    def __init__(self, detail: str = "No tienes permiso para realizar esta acción."):
        super().__init__(detail)


def registrar_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": exc.code},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception):
        logger.exception("Error no controlado en %s %s", request.method, request.url)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal Server Error", "code": "INTERNAL_ERROR"},
        )
