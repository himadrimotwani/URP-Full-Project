"""
Seed the global config singletons from the existing JSON/CSV files.

Run from the backend/ directory:
    python -m scripts.seed

Safe to run repeatedly; it only creates the config rows if they are missing.
With AUTO_CREATE_TABLES=true it also ensures the tables exist. If you manage
the schema with Alembic, run `alembic upgrade head` first.
"""

from __future__ import annotations

from app.core.settings import settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
import app.db.models  # noqa: F401
from app.services import config_store


def main() -> None:
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
        print("Ensured tables exist.")

    db = SessionLocal()
    try:
        config_store.ensure_seeded(db)
        print("Seeded economic_config and negotiation_config singletons.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
