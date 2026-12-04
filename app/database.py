from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

connect_args = {}
engine_kwargs = {"pool_pre_ping": True}

if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)

if settings.DATABASE_URL.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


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


def ensure_schema() -> None:
    """Apply small additive schema changes for databases created by older versions.

    This project intentionally does not use a migration framework. New installs
    get the full schema from ``create_all``; existing SQLite/PostgreSQL/MySQL
    databases receive the square-feet billing columns here without losing data.
    """
    inspector = inspect(engine)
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

    if not statements:
        return
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
