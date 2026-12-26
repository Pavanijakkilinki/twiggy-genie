"""SQLAlchemy engine, session factory, and declarative base."""

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

settings = get_settings()

# SQLite requires check_same_thread=False when used across FastAPI request threads.
# timeout=30 prevents transient "database is locked" errors under concurrent requests.
connect_args = (
    {"check_same_thread": False, "timeout": 30}
    if settings.DATABASE_URL.startswith("sqlite")
    else {}
)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    future=True,
)


# Enable SQLite foreign-key enforcement and busy timeout on every new connection.
if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that provides a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all database tables if they do not exist yet, and run safe additive migrations."""
    # Import models so SQLAlchemy metadata registers every table before create_all.
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # Safe idempotent SQLite migration: add language_preference to existing chat_conversations
    # without dropping or recreating any existing tables or data.
    if settings.DATABASE_URL.startswith("sqlite"):
        with engine.begin() as conn:
            cols = [
                row[1]
                for row in conn.exec_driver_sql("PRAGMA table_info(chat_conversations)").fetchall()
            ]
            if cols and "language_preference" not in cols:
                conn.exec_driver_sql(
                    "ALTER TABLE chat_conversations "
                    "ADD COLUMN language_preference VARCHAR(10) NOT NULL DEFAULT 'auto'"
                )

            # Safe idempotent SQLite migration: add restaurant owner confirmation fields
            # to existing orders table without dropping or resetting any existing data.
            order_cols = [
                row[1]
                for row in conn.exec_driver_sql("PRAGMA table_info(orders)").fetchall()
            ]
            if order_cols:
                if "rejection_reason" not in order_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE orders ADD COLUMN rejection_reason TEXT"
                    )
                if "owner_decision_at" not in order_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE orders ADD COLUMN owner_decision_at DATETIME"
                    )
                if "decided_by_owner_id" not in order_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE orders ADD COLUMN decided_by_owner_id INTEGER "
                        "REFERENCES restaurant_owners(id)"
                    )

            # Safe idempotent SQLite migration: add token_version to restaurant_owners
            # so password resets immediately invalidate all prior owner JWT sessions.
            owner_cols = [
                row[1]
                for row in conn.exec_driver_sql(
                    "PRAGMA table_info(restaurant_owners)"
                ).fetchall()
            ]
            if owner_cols:
                if "token_version" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners "
                        "ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1"
                    )
                if "email_verified" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners "
                        "ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 1"
                    )
                if "approval_status" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners "
                        "ADD COLUMN approval_status VARCHAR(32) NOT NULL DEFAULT 'APPROVED'"
                    )
                if "is_primary_owner" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners "
                        "ADD COLUMN is_primary_owner BOOLEAN NOT NULL DEFAULT 1"
                    )
                if "is_demo_account" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners "
                        "ADD COLUMN is_demo_account BOOLEAN NOT NULL DEFAULT 0"
                    )
                    # Tag existing legacy demo seed accounts safely without locking them out
                    conn.exec_driver_sql(
                        "UPDATE restaurant_owners SET is_demo_account = 1 "
                        "WHERE LOWER(email) LIKE '%@twiggygenie.demo'"
                    )
                if "admin_notes" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners ADD COLUMN admin_notes TEXT"
                    )
                if "reviewed_at" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners ADD COLUMN reviewed_at DATETIME"
                    )
                if "verified_email" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners ADD COLUMN verified_email VARCHAR(255)"
                    )
                    # Backfill canonical verified_email for already-verified existing owners only
                    conn.exec_driver_sql(
                        "UPDATE restaurant_owners "
                        "SET verified_email = LOWER(TRIM(email)) "
                        "WHERE email_verified = 1 AND verified_email IS NULL"
                    )
                if "email_locked_at" not in owner_cols:
                    conn.exec_driver_sql(
                        "ALTER TABLE restaurant_owners ADD COLUMN email_locked_at DATETIME"
                    )
                    conn.exec_driver_sql(
                        "UPDATE restaurant_owners "
                        "SET email_locked_at = COALESCE(reviewed_at, updated_at, created_at) "
                        "WHERE email_verified = 1 AND email_locked_at IS NULL"
                    )

                # Enforce database-level uniqueness for canonical verified email and
                # one active non-demo primary owner per restaurant.
                conn.exec_driver_sql(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ux_restaurant_owners_verified_email "
                    "ON restaurant_owners (verified_email) "
                    "WHERE verified_email IS NOT NULL"
                )
                conn.exec_driver_sql(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ux_restaurant_owners_active_primary "
                    "ON restaurant_owners (restaurant_id) "
                    "WHERE approval_status = 'APPROVED' AND is_active = 1 AND is_demo_account = 0"
                )
