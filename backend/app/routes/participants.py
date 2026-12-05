"""
Deprecated participant route.

Participant identity is now handled by password-authenticated accounts; use
POST /auth/register and POST /auth/login instead. This endpoint remains only
to return a clear error to any old client still calling it.
"""

from fastapi import APIRouter, HTTPException

from app.schemas import ParticipantCreateRequest

router = APIRouter()


@router.post("/participants")
def create_participant(request: ParticipantCreateRequest):
    raise HTTPException(
        status_code=410,
        detail="This endpoint has been removed. Please register with POST /auth/register.",
    )
