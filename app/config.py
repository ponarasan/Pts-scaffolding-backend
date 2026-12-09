import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    APP_NAME = os.getenv("APP_NAME", "Ponnusamy & Co. Rental Management")
    API_TITLE = "Ponnusamy & Co. Scaffolding Rental API"
    # Set to "/api" when served behind a reverse proxy that strips the prefix
    ROOT_PATH = os.getenv("ROOT_PATH", "")

    DATABASE_URL = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'ponnusamy.db').as_posix()}"
    )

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
