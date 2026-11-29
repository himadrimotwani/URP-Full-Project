"""Test package initializer.

Point the app at a local SQLite database BEFORE any `app.*` module is imported
(the engine is created from settings at import time). SQLite stands in for
Postgres in tests; the models use a JSON/JSONB variant that works on both.
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///./test_urp.db")
os.environ.setdefault("AUTO_CREATE_TABLES", "true")
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("INSTRUCTOR_ACCESS_CODE", "test-instructor-code")
os.environ.setdefault("LOG_JSON", "false")
os.environ.setdefault("LOG_DIR", "logs")
