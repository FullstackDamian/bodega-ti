"""Cookies de autenticación — tokens fuera del alcance de JavaScript (httpOnly)."""

from datetime import UTC, datetime

from fastapi import Response

from app.core.config import settings

ACCESS_TOKEN_COOKIE = "access_token"
REFRESH_TOKEN_COOKIE = "refresh_token"

_COOKIE_EPOCH = datetime(1970, 1, 1, 0, 0, 0, tzinfo=UTC)


def _cookie_secure() -> bool:
    return settings.ENVIRONMENT != "development"


def _cookie_params() -> dict:
    """Parámetros compartidos entre set y delete — el navegador exige que coincidan."""
    return {
        "path": "/",
        "httponly": True,
        "secure": _cookie_secure(),
        "samesite": "lax",
    }


def apply_auth_cache_headers(response: Response) -> None:
    """Evita que proxies o el navegador cacheen respuestas con credenciales."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["Pragma"] = "no-cache"


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    *,
    remember_session: bool,
) -> None:
    access_max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    refresh_max_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400 if remember_session else None
    params = _cookie_params()

    response.set_cookie(
        key=ACCESS_TOKEN_COOKIE,
        value=access_token,
        max_age=access_max_age,
        **params,
    )
    response.set_cookie(
        key=REFRESH_TOKEN_COOKIE,
        value=refresh_token,
        max_age=refresh_max_age,
        **params,
    )


def clear_auth_cookies(response: Response) -> None:
    """Expira cookies httpOnly — un solo Set-Cookie por nombre, mismos atributos que al crearlas."""
    params = _cookie_params()
    for name in (ACCESS_TOKEN_COOKIE, REFRESH_TOKEN_COOKIE):
        response.set_cookie(
            key=name,
            value="",
            max_age=0,
            expires=_COOKIE_EPOCH,
            **params,
        )
