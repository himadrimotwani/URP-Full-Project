"""
Centralized logging configuration.

Replaces the scattered `print()` calls with the stdlib `logging` module:
- stdout handler (captured into app.log by the deploy script / systemd)
- a rotating file handler under settings.log_dir
- optional JSON formatting for machine-readable student-action traces
"""

from __future__ import annotations

import json
import logging
import logging.config
from pathlib import Path

from app.core.settings import settings


class JsonFormatter(logging.Formatter):
    """Minimal JSON line formatter."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Attach any structured extras passed via logger.info(..., extra={"extra": {...}})
        extra = getattr(record, "extra", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    log_dir = Path(settings.log_dir)
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

    formatter = "json" if settings.log_json else "text"

    logging.config.dictConfig({
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "json": {"()": "app.logging_config.JsonFormatter"},
            "text": {
                "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": formatter,
                "level": settings.log_level,
            },
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "formatter": formatter,
                "level": settings.log_level,
                "filename": str(log_dir / "app.log"),
                "maxBytes": 10 * 1024 * 1024,
                "backupCount": 5,
                "encoding": "utf-8",
            },
        },
        "root": {
            "level": settings.log_level,
            "handlers": ["console", "file"],
        },
        "loggers": {
            # Student-action trace channel.
            "urp.events": {"level": "INFO", "handlers": ["console", "file"], "propagate": False},
            "uvicorn.access": {"level": "INFO"},
        },
    })
