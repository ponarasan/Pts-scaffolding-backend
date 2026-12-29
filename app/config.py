import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _postgres_url(raw_url: str) -> str:
    url = make_url(raw_url.strip())

    if url.get_backend_name() != "postgresql":
        raise RuntimeError(
            "DATABASE_URL must be a PostgreSQL connection URL "
            "(postgresql://user:password@host:5432/database)."
        )

    # Normalize postgres://, postgresql:// and postgresql+psycopg2:// to the
    # psycopg 3 driver installed in requirements.txt.
    url = url.set(drivername="postgresql+psycopg")
    return url.render_as_string(hide_password=False)


def _configured_database_url() -> str:
    # Support DATABASE_URL plus the variables injected by Vercel Postgres/Neon.
    for name in ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_URL_NON_POOLING"):
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    raise RuntimeError(
        "No PostgreSQL connection URL is configured. Set DATABASE_URL (or connect "
        "Vercel Postgres/Neon) with a value like "
        "postgresql://user:password@host:5432/database?sslmode=require"
    )


_raw_database_url = _configured_database_url()


class Settings:
    APP_NAME = os.getenv("APP_NAME", "Ponnusamy & Co. Rental Management")
    API_TITLE = "Ponnusamy & Co. Scaffolding Rental API"
    # Set to "/api" when served behind a reverse proxy that strips the prefix
    ROOT_PATH = os.getenv("ROOT_PATH", "")

    IS_VERCEL = IS_VERCEL

    DATABASE_URL = _postgres_url(_raw_database_url)
    DATABASE_BACKEND = make_url(DATABASE_URL).get_backend_name()

    _secret_from_env = bool(os.getenv("SECRET_KEY"))
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_urlsafe(48)
    SECRET_KEY_IS_GENERATED = not _secret_from_env
    JWT_ALGORITHM = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "480"))

    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]

    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
    ADMIN_NAME = os.getenv("ADMIN_NAME", "Administrator")

    COMPANY_NAME = os.getenv("COMPANY_NAME", "Ponnusamy & Co.")
    COMPANY_ADDRESS = os.getenv("COMPANY_ADDRESS", "Tamil Nadu, India")
    COMPANY_PHONE = os.getenv("COMPANY_PHONE", "")
    COMPANY_EMAIL = os.getenv("COMPANY_EMAIL", "")
    COMPANY_GSTIN = os.getenv("COMPANY_GSTIN", "")

    BILLING_MONTH_DAYS = 30


settings = Settings()
