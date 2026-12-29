from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

from .config import settings

database_url = make_url(settings.DATABASE_URL)
connect_args = {"prepare_threshold": None}  # safe with PgBouncer-style poolers
engine_kwargs = {"pool_pre_ping": True}

if settings.IS_VERCEL:
    # Serverless instances are frozen between requests; don't keep pooled
    # connections alive and exhaust the hosted database's connection limit.
    engine_kwargs["poolclass"] = NullPool

if (
    "sslmode" not in database_url.query
    and database_url.host not in {"localhost", "127.0.0.1", "::1"}
):
    # Managed PostgreSQL providers (Neon, Supabase, RDS, etc.) require SSL.
    connect_args["sslmode"] = "require"

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)


SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Fixed key for PostgreSQL transaction-scoped advisory lock used during
# startup schema initialization.
_SCHEMA_LOCK_KEY = 4_271_990_001


def _apply_schema_updates(connection) -> None:
    """Apply small additive schema changes for databases created by older versions.

    This project intentionally does not use a migration framework. New installs
    get the full schema from ``create_all``; existing PostgreSQL databases
    receive the square-feet billing columns here without losing data.
    """
    inspector = inspect(connection)
    if "rental_orders" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("rental_orders")}
    statements: list[str] = []
    if "total_square_feet" not in columns:
        statements.append(
            "ALTER TABLE rental_orders "
            "ADD COLUMN total_square_feet NUMERIC(14, 2) NOT NULL DEFAULT 0"
        )
    if "rate_per_sqft" not in columns:
        statements.append(
            "ALTER TABLE rental_orders "
            "ADD COLUMN rate_per_sqft NUMERIC(12, 2) NOT NULL DEFAULT 7"
        )

    for statement in statements:
        connection.execute(text(statement))


def initialize_database() -> None:
    """Create tables and apply schema updates safely across concurrent starts.

    Serverless deployments can start several instances at once. A PostgreSQL
    transaction-scoped advisory lock serializes schema creation so two cold
    starts cannot race on ``CREATE TABLE`` (which otherwise fails with a
    duplicate pg_type key error).
    """
    with engine.begin() as connection:
        connection.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _SCHEMA_LOCK_KEY},
        )
        Base.metadata.create_all(bind=connection)
        _apply_schema_updates(connection)
