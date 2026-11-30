"""
Central application settings.

All configuration (database URL, auth secret, AI keys, instructor code) is read
once from the environment / `.env` file here, instead of scattered `os.getenv`
calls throughout the codebase.

Usage:
    from app.core.settings import settings
    engine = create_engine(settings.database_url)
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Database ---------------------------------------------------------
    # Local dev default points at the docker-compose Postgres (see
    # backend/docker-compose.yml). Override with the DATABASE_URL env var in
    # production (the EC2 VM / RDS). Tests override this to SQLite in-memory.
    database_url: str = "postgresql+psycopg://urp:urp@localhost:5432/urp"

    # Echo SQL to logs (handy in local dev).
    db_echo: bool = False

    # Dev convenience: create tables on startup via SQLAlchemy metadata.
    # Set False in production and manage the schema with Alembic instead
    # (`alembic upgrade head`) to avoid conflicting with migrations.
    auto_create_tables: bool = True

    # --- Auth -------------------------------------------------------------
    # MUST be overridden in production with a long random value.
    jwt_secret: str = "dev-insecure-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 12  # 12h sessions

    # Legacy shared instructor code. Still honoured (for a transition period)
    # by the records/config endpoints in addition to instructor accounts.
    instructor_access_code: str | None = None
    admin_access_code: str | None = None

    # Bootstrap: an email that, if it registers, is granted the instructor role.
    # Comma-separated list is supported.
    instructor_emails: str = ""

    # --- AI providers (kept for compatibility with ai_service) ------------
    openai_api_key: str | None = None
    openrouter_api_key: str | None = None

    # --- Logging ----------------------------------------------------------
    log_level: str = "INFO"
    # Directory for rotating log files (relative to the backend working dir).
    log_dir: str = "logs"
    # Emit logs as JSON lines (True) or human-readable text (False).
    log_json: bool = True

    def instructor_email_set(self) -> set[str]:
        return {
            e.strip().lower()
            for e in self.instructor_emails.split(",")
            if e.strip()
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


# Importable singleton for convenience.
settings = get_settings()
