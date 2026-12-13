"""Configuración central de la aplicación.

Todo valor sensible o dependiente del ambiente sale de variables de entorno
(.env en local, Secret Manager / variables del servicio en producción) —
nunca se hardcodea, ni se versiona.
"""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore")

    # --- Entorno ---
    ENVIRONMENT: str = "development"  # development | staging | production

    # --- Base de datos (Postgres, esquema bodega_ti) ---
    DB_HOST: str
    DB_PORT: int = 5432
    DB_NAME: str
    DB_USER: str
    DB_PASSWORD: str
    DB_SCHEMA: str = "bodega_ti"
    DB_POOL_MIN_SIZE: int = 2
    DB_POOL_MAX_SIZE: int = 10

    # --- Seguridad / JWT ---
    SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "bodega-ti-api"
    JWT_AUDIENCE: str = "bodega-ti-frontend"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15   # corto, a propósito
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # --- CORS ---
    # Incluye LAN para pruebas desde el teléfono (misma Wi‑Fi).
    # Las variantes https son para `npm run start:lan`: la cámara del móvil
    # solo funciona en contexto seguro, así que escanear un QR obliga a servir
    # el front por HTTPS. Con el proxy del dev-server las llamadas a /api son
    # del mismo origen y CORS ni entra en juego; están aquí por si algún día
    # el front apunta al backend directo.
    CORS_ORIGINS: list[str] = [
        "http://localhost:4200",
        "http://127.0.0.1:4200",
        "https://localhost:4200",
        "https://127.0.0.1:4200",
    ]

    # --- Reservas ---
    RESERVA_DURACION_MINUTOS: int = 10

    # --- Avisos de plazo -----------------------------------------------------
    # Con cuánta antelación avisar de que un préstamo está por vencer. Dos
    # días dan margen para coordinar sin ser
    # pesado. A 0 se desactiva el recordatorio y solo queda el de vencimiento.
    DIAS_AVISO_ANTES_DE_VENCER: int = 2

    # Cada cuánto se miran los plazos. Un plazo se mide en días, así que barrer
    # cada hora es de sobra; el valor existe sobre todo para poder bajarlo al
    # probar sin esperar a mañana.
    PLAZOS_INTERVALO_MINUTOS: int = 60

    # --- Evidencia devolución (carpeta del frontend, no BD) ---
    # Ruta a public/images del front (relativa al cwd del backend o absoluta).
    DEVOLUCION_IMAGES_DIR: str = "../frontend-warehouse/public/images"
    # Tamaño máx. por imagen (bytes). Alineado al front (~2.5 MB).
    UPLOAD_MAX_BYTES: int = 2_621_440

    @field_validator("SECRET_KEY")
    @classmethod
    def validar_secret_key(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY debe tener al menos 32 caracteres.")
        if v.lower() in {"changeme", "secret", "default"}:
            raise ValueError("SECRET_KEY no puede ser un valor placeholder.")
        return v


@lru_cache
def get_settings() -> Settings:
    """Cacheado: se lee el entorno una sola vez por proceso."""
    return Settings()


settings = get_settings()
