"""JSON API for the web app. Every route here acts for the logged-in user only."""

from fastapi import APIRouter, Depends
from sqlmodel import Session

from auth import require_user
from database import get_session
from models import Profile, User

router = APIRouter(prefix="/api", tags=["api"])


@router.get("/me")
def me(user: User = Depends(require_user), session: Session = Depends(get_session)):
    profile = session.get(Profile, user.id)
    return {
        "id": user.id,
        "email": user.email,
        "profile": profile.model_dump(exclude={"user_id"}) if profile else None,
    }
