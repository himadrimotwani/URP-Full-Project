"""
Authentication routes: register, login, me.
"""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.db.models import Account
from app.db.session import get_db
from app.schemas import AccountData, AuthResponse, LoginRequest, RegisterRequest
from app.auth.deps import current_account
from app.auth.security import create_access_token, hash_password, verify_password
from app.services.events import log_event

router = APIRouter()


def _to_account_data(account: Account) -> AccountData:
    return AccountData(
        id=account.id,
        role=account.role,
        name=account.name,
        email=account.email,
        student_id=account.student_id,
        section=account.section,
    )


@router.post("/auth/register", response_model=AuthResponse)
def register(request: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    name = request.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required.")

    email = (request.email or "").strip().lower() or None
    student_id = (request.student_id or "").strip() or None
    section = (request.section or "").strip() or None

    if not email and not student_id:
        raise HTTPException(status_code=400, detail="Provide an email or a student ID.")

    # Uniqueness checks
    conditions = []
    if email:
        conditions.append(Account.email == email)
    if student_id:
        conditions.append(Account.student_id == student_id)
    if conditions:
        existing = db.execute(select(Account).where(or_(*conditions))).scalars().first()
        if existing is not None:
            raise HTTPException(status_code=409, detail="An account with that email or student ID already exists.")

   
    # Role: admin if admin_access_code matches; instructor if instructor_code
    # matches or email is in the instructor allow-list; otherwise student.
    role = "student"
    code = (request.instructor_code or "").strip()
    if code and settings.admin_access_code and code == settings.admin_access_code:
        role = "admin"
    elif code and settings.instructor_access_code and code == settings.instructor_access_code:
        role = "instructor"
    elif email and email in settings.instructor_email_set():
        role = "instructor"

    account = Account(
        id=str(uuid4()),
        role=role,
        name=name,
        email=email,
        student_id=student_id,
        section=section,
        password_hash=hash_password(request.password),
    )
    db.add(account)
    log_event(db, "auth.register", account_id=account.id, payload={"role": role})
    db.commit()

    token = create_access_token(account.id, account.role)
    return AuthResponse(token=token, account=_to_account_data(account))


@router.post("/auth/login", response_model=AuthResponse)
def login(request: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    identifier = request.identifier.strip()
    ident_lower = identifier.lower()
    account = db.execute(
        select(Account).where(
            or_(Account.email == ident_lower, Account.student_id == identifier)
        )
    ).scalars().first()

    if account is None or not verify_password(request.password, account.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials.")

    log_event(db, "auth.login", account_id=account.id)
    db.commit()

    token = create_access_token(account.id, account.role)
    return AuthResponse(token=token, account=_to_account_data(account))


@router.get("/auth/me", response_model=AccountData)
def me(account: Account = Depends(current_account)) -> AccountData:
    return _to_account_data(account)
