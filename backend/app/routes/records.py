"""
Instructor-facing data access routes for collected participant and round records.

Gated by `require_instructor` (an instructor-role account token OR the legacy
shared INSTRUCTOR_ACCESS_CODE via `X-Instructor-Code` header / `?code=`).
"""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.models import Account
from app.db.session import get_db
from app.auth.deps import require_instructor
from app.services.storage_service import (
    chat_logs_csv,
    get_records_summary,
    participants_csv,
    rounds_csv,
)

router = APIRouter()


@router.get("/records/summary")
def records_summary(
    limit: int = 25,
    db: Session = Depends(get_db),
    _instructor: Account | None = Depends(require_instructor),
) -> dict:
    return get_records_summary(db, limit=max(1, min(limit, 200)))


@router.get("/records/participants.csv")
def download_participants_csv(
    db: Session = Depends(get_db),
    _instructor: Account | None = Depends(require_instructor),
) -> Response:
    return Response(
        content=participants_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=participants.csv"},
    )


@router.get("/records/rounds.csv")
def download_rounds_csv(
    db: Session = Depends(get_db),
    _instructor: Account | None = Depends(require_instructor),
) -> Response:
    return Response(
        content=rounds_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=rounds.csv"},
    )


@router.get("/records/chat-logs.csv")
def download_chat_logs_csv(
    db: Session = Depends(get_db),
    _instructor: Account | None = Depends(require_instructor),
) -> Response:
    return Response(
        content=chat_logs_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=chat_logs.csv"},
    )
