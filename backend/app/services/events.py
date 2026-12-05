"""
Student-action event tracing.

`log_event` writes a durable `event_logs` row (committed by the caller's
transaction) and emits a structured log line on the `urp.events` channel.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import EventLog

logger = logging.getLogger("urp.events")


def log_event(
    db: Session,
    event_type: str,
    *,
    account_id: str | None = None,
    session_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    """Record a student/instructor action. Never raises on logging failure."""
    try:
        db.add(EventLog(
            event_type=event_type,
            account_id=account_id,
            session_id=session_id,
            payload=payload,
        ))
        db.flush()
    except Exception:  # pragma: no cover - logging must not break requests
        logger.exception("Failed to persist event_log row for %s", event_type)

    logger.info(
        event_type,
        extra={"extra": {
            "event_type": event_type,
            "account_id": account_id,
            "session_id": session_id,
            "payload": payload,
        }},
    )
