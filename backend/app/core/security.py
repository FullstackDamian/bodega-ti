"""Seguridad: hashing de contraseñas y JWT.

Bcrypt es una operación de
CPU y bloquearía el event loop si se corriera directo en una función async.
Se ejecuta en un ThreadPoolExecutor dedicado, nunca en el loop principal.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import bcrypt
from jose import JWTError, jwt

from app.core.config import settings

_bcrypt_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bcrypt")


def _hash_password_sync(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password_sync(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


async def hash_password(password: str) -> str:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_bcrypt_executor, _hash_password_sync, password)


async def verify_password(password: str, hashed: str) -> bool:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_bcrypt_executor, _verify_password_sync, password, hashed)


def crear_access_token(usuario_uuid: str, rol: str) -> str:
    ahora = datetime.now(UTC)
    payload = {
        "sub": usuario_uuid,
        "rol": rol,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": ahora,
        "exp": ahora + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        "type": "access",
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def crear_refresh_token(usuario_uuid: str) -> str:
    ahora = datetime.now(UTC)
    payload = {
        "sub": usuario_uuid,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": ahora,
        "exp": ahora + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        "type": "refresh",
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decodificar_token(token: str, tipo_esperado: str) -> dict:
    """Levanta JWTError si el token es inválido, expiró, o no coincide iss/aud/tipo."""
    payload = jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        issuer=settings.JWT_ISSUER,
        audience=settings.JWT_AUDIENCE,
    )
    if payload.get("type") != tipo_esperado:
        raise JWTError(f"Se esperaba un token de tipo '{tipo_esperado}'.")
    return payload
