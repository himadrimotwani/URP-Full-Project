"""
FastAPI auth dependencies.
"""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.db.models import Account
from app.db.session import get_db
from app.auth.security import decode_access_token


def _account_from_token(db: Session, authorization: str | None) -> Account | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_access_token(token)
    if not payload:
        return None
    account_id = payload.get("sub")
    if not account_id:
        return None
    return db.get(Account, account_id)


def optional_account(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> Account | None:
    """Return the authenticated account, or None if unauthenticated."""
    return _account_from_token(db, authorization)


def current_account(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> Account:
    """Require a valid bearer token; raise 401 otherwise."""
    account = _account_from_token(db, authorization)
    if account is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return account


def require_instructor(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_instructor_code: str | None = Header(default=None),
    code: str | None = Query(default=None),
) -> Account | None:
    """Allow either an instructor-role account OR the legacy shared code.

    The legacy `INSTRUCTOR_ACCESS_CODE` (via `X-Instructor-Code` header or
    `?code=`) is kept during the transition to accounts; returns the account
    when one is present, else None (code-only access).
    """
    account = _account_from_token(db, authorization)
    if account is not None and account.role == "instructor":
        return account

    expected = settings.instructor_access_code
    supplied = x_instructor_code or code
    if expected and supplied == expected:
        return account  # may be None (code-only instructor access)

    raise HTTPException(status_code=403, detail="Instructor access required.")
