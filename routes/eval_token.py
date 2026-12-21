"""POST /api/eval/token: the graders' way to get a fresh user and an MCP bearer token."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from auth import issue_api_token
from cities import CITY_CENTRES, resolve_city
from database import get_session
from guardrails import normalize_allergens
from models import Profile, User

router = APIRouter(prefix="/api/eval", tags=["eval"])


class EvalProfile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int | None = Field(default=None, ge=0)


class TokenOut(BaseModel):
    token: str


@router.post("/token", response_model=TokenOut)
def create_eval_token(body: EvalProfile, session: Session = Depends(get_session)):
    city = resolve_city(body.city)
    if city is None:
        raise HTTPException(
            status_code=400,
            detail={"error": "UNKNOWN_CITY", "city": body.city, "cities": list(CITY_CENTRES)},
        )
    lat, lng = CITY_CENTRES[city]

    user = User(email=f"eval-{uuid.uuid4().hex}@eval.twiggy.local", is_eval=True)
    session.add(user)
    session.commit()
    session.refresh(user)

    session.add(
        Profile(
            user_id=user.id,
            name="Eval user",
            diet=body.diet,
            allergens=normalize_allergens(body.allergens),
            default_budget=body.budget,
            city=city,
            address=f"{city} city centre",
            lat=lat,
            lng=lng,
        )
    )
    session.commit()
    return TokenOut(token=issue_api_token(session, user.id, label="eval"))
