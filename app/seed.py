import logging

from sqlalchemy import func, select, text

from .config import settings
from .database import SessionLocal
from .models.user import User
from .utils.security import hash_password

logger = logging.getLogger(__name__)

_ADMIN_SEED_LOCK_KEY = 4_271_990_002


def seed_admin_from_env() -> None:
    if not settings.ADMIN_EMAIL and not settings.ADMIN_PASSWORD:
        return
    if not settings.ADMIN_EMAIL or not settings.ADMIN_PASSWORD:
        logger.warning(
            "Set both ADMIN_EMAIL and ADMIN_PASSWORD to create the initial admin."
        )
        return
    if len(settings.ADMIN_PASSWORD) < 8:
        logger.warning("ADMIN_PASSWORD must contain at least 8 characters; skipping.")
        return

    with SessionLocal() as db:
        # Serialize initial admin creation across concurrent cold starts.
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _ADMIN_SEED_LOCK_KEY},
        )
        count = db.scalar(select(func.count(User.id))) or 0
        if count > 0:
            db.commit()
            return
        user = User(
            full_name=settings.ADMIN_NAME.strip() or "Administrator",
            email=settings.ADMIN_EMAIL,
            hashed_password=hash_password(settings.ADMIN_PASSWORD),
            is_active=True,
        )
        db.add(user)
        db.commit()
        logger.info("Initial admin account created from environment configuration.")
