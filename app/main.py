import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import models  # noqa: F401 - registers all models with SQLAlchemy
from .config import settings
from .database import Base, engine, ensure_schema
from .routers import (
    auth,
    customers,
    dashboard,
    dispatches,
    inventory,
    invoices,
    payments,
    products,
    rentals,
    reports,
    returns,
    sites,
)
from .seed import seed_admin_from_env

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema()
    seed_admin_from_env()
    if settings.SECRET_KEY_IS_GENERATED:
        logger.warning(
            "SECRET_KEY is not set. A temporary key is being used and login tokens "
            "will not survive a server restart. Set SECRET_KEY in backend/.env."
        )
    logger.info("Database ready (%s). API listening.", settings.DATABASE_BACKEND)
    yield


app = FastAPI(
    title=settings.API_TITLE,
    description=(
        "Scaffolding inventory, customer, rental, dispatch, return, billing and "
        "payment management for Ponnusamy & Co."
    ),
    version="1.0.0",
    root_path=settings.ROOT_PATH,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for api_router in (
    auth.router,
    dashboard.router,
    customers.router,
    sites.router,
    products.router,
    inventory.router,
    rentals.router,
    dispatches.router,
    returns.router,
    payments.router,
    invoices.router,
    reports.router,
):
    app.include_router(api_router)


@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "service": settings.COMPANY_NAME}


@app.get("/", tags=["System"])
def root():
    return {
        "message": "Ponnusamy & Co. scaffolding rental management API",
        "docs": "/docs",
        "health": "/health",
    }
