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


ROLE_RANK: dict[str, int] = {
    "student": 1,
    "instructor": 2,
    "admin": 3,
}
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
    """Allow instructor or admin accounts, or a valid instructor/admin code."""
    account = _account_from_token(db, authorization)
    if account is not None and ROLE_RANK.get(account.role, 0) >= ROLE_RANK["instructor"]:
        return account

    supplied = x_instructor_code or code
    valid_codes = {c for c in (settings.instructor_access_code, settings.admin_access_code) if c}
    if supplied and supplied in valid_codes:
        return account

    raise HTTPException(status_code=403, detail="Instructor access required.")


def require_admin(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_admin_code: str | None = Header(default=None),
    code: str | None = Query(default=None),
) -> Account | None:
    """Allow only admin accounts or a valid admin access code."""
    account = _account_from_token(db, authorization)
    if account is not None and account.role == "admin":
        return account

    supplied = x_admin_code or code
    if settings.admin_access_code and supplied == settings.admin_access_code:
        return account

    raise HTTPException(status_code=403, detail="Admin access required.")