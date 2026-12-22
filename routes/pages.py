"""Web pages: sign up, log in, log out, and the profile page with MCP tokens."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from auth import (
    SESSION_COOKIE,
    SESSION_DAYS,
    end_login_session,
    hash_password,
    issue_api_token,
    optional_user,
    password_too_long,
    start_login_session,
    verify_password,
)
from cities import CITY_CENTRES, resolve_city
from database import get_session
from guardrails import ALLERGENS, DIETS, normalize_allergens
from models import ApiToken, Profile, User

router = APIRouter(tags=["pages"])
templates = Jinja2Templates(directory="templates")

DIET_LABELS = {"veg": "Vegetarian", "eggetarian": "Eggetarian", "jain": "Jain", "nonveg": "Non-vegetarian"}


def _logged_in(response: RedirectResponse, token: str, request: Request) -> RedirectResponse:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        # Behind Vercel's proxy the app sees http, so also trust the forwarded scheme.
        secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https",
        samesite="lax",
    )
    return response


@router.get("/", response_class=HTMLResponse)
def home(request: Request, user: User | None = Depends(optional_user)):
    return templates.TemplateResponse(request, "index.html", {"user": user})


@router.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    return templates.TemplateResponse(request, "signup.html", {"cities": list(CITY_CENTRES), "error": None})


@router.post("/signup")
def signup(
    request: Request,
    email: str = Form(),
    password: str = Form(),
    name: str = Form(""),
    city: str = Form(),
    session: Session = Depends(get_session),
):
    email = email.strip().lower()
    city_name = resolve_city(city)
    error = None
    if "@" not in email:
        error = "Enter a valid email."
    elif len(password) < 8:
        error = "Use a password of at least 8 characters."
    elif password_too_long(password):
        error = "Use a password of at most 72 characters."
    elif city_name is None:
        error = "Pick one of the cities Twiggy delivers to."
    elif session.exec(select(User).where(User.email == email)).first():
        error = "That email already has an account. Log in instead."
    if error:
        return templates.TemplateResponse(
            request, "signup.html", {"cities": list(CITY_CENTRES), "error": error}, status_code=400
        )

    user = User(email=email, password_hash=hash_password(password))
    session.add(user)
    session.commit()
    session.refresh(user)
    lat, lng = CITY_CENTRES[city_name]
    session.add(Profile(user_id=user.id, name=name.strip(), city=city_name, lat=lat, lng=lng))
    session.commit()

    token = start_login_session(session, user.id)
    return _logged_in(RedirectResponse("/profile", status_code=303), token, request)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@router.post("/login")
def login(
    request: Request,
    email: str = Form(),
    password: str = Form(),
    session: Session = Depends(get_session),
):
    user = session.exec(select(User).where(User.email == email.strip().lower())).first()
    if user is None or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            request, "login.html", {"error": "Wrong email or password."}, status_code=401
        )
    token = start_login_session(session, user.id)
    return _logged_in(RedirectResponse("/profile", status_code=303), token, request)


@router.post("/logout")
def logout(request: Request, session: Session = Depends(get_session)):
    end_login_session(session, request.cookies.get(SESSION_COOKIE))
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


def _profile_page(request: Request, session: Session, user: User, **extra) -> HTMLResponse:
    profile = session.get(Profile, user.id)
    tokens = session.exec(
        select(ApiToken).where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None)).order_by(ApiToken.id)
    ).all()
    context = {
        "user": user,
        "profile": profile,
        "tokens": tokens,
        "cities": list(CITY_CENTRES),
        "diets": DIETS,
        "diet_labels": DIET_LABELS,
        "allergens": ALLERGENS,
        "new_token": None,
        "saved": False,
        "error": None,
    }
    context.update(extra)
    return templates.TemplateResponse(request, "profile.html", context, status_code=400 if context["error"] else 200)


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request, user: User | None = Depends(optional_user), session: Session = Depends(get_session)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    return _profile_page(request, session, user)


@router.post("/profile", response_class=HTMLResponse)
def save_profile(
    request: Request,
    name: str = Form(""),
    city: str = Form(),
    address: str = Form(""),
    diet: str = Form(),
    allergens: list[str] = Form(default_factory=list),
    default_budget: str = Form(""),
    user: User | None = Depends(optional_user),
    session: Session = Depends(get_session),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    city_name = resolve_city(city)
    budget = default_budget.strip()
    if city_name is None:
        return _profile_page(request, session, user, error="Pick one of the cities Twiggy delivers to.")
    if diet not in DIETS:
        return _profile_page(request, session, user, error="Pick a diet from the list.")
    if budget and (not budget.isdigit() or int(budget) <= 0):
        return _profile_page(request, session, user, error="The budget must be a whole number of rupees.")

    profile = session.get(Profile, user.id)
    lat, lng = CITY_CENTRES[city_name]
    profile.name = name.strip()
    profile.address = address.strip()
    profile.diet = diet
    profile.allergens = normalize_allergens(allergens)
    profile.default_budget = int(budget) if budget else None
    if profile.city != city_name:
        profile.city, profile.lat, profile.lng = city_name, lat, lng
    session.add(profile)
    session.commit()
    return _profile_page(request, session, user, saved=True)


@router.post("/profile/tokens", response_class=HTMLResponse)
def create_token(
    request: Request,
    label: str = Form("MCP client"),
    user: User | None = Depends(optional_user),
    session: Session = Depends(get_session),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    token = issue_api_token(session, user.id, label=label.strip()[:60] or "MCP client")
    return _profile_page(request, session, user, new_token=token)


@router.post("/profile/tokens/{token_id}/revoke")
def revoke_token(
    token_id: int,
    user: User | None = Depends(optional_user),
    session: Session = Depends(get_session),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    row = session.get(ApiToken, token_id)
    if row and row.user_id == user.id:  # another user's token id does nothing
        row.revoked_at = datetime.now(timezone.utc)
        session.add(row)
        session.commit()
    return RedirectResponse("/profile", status_code=303)
