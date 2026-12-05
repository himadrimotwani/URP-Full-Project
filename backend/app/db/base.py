"""
SQLAlchemy declarative base and a cross-dialect JSON type.

Using `JSONB` on PostgreSQL (indexable, efficient) and falling back to plain
`JSON` elsewhere (e.g. SQLite in tests) keeps one model definition working in
both environments.
"""

from __future__ import annotations

from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


# JSONB on Postgres, JSON on everything else (SQLite for tests).
JSONType = JSON().with_variant(JSONB(), "postgresql")
