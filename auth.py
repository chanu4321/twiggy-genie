"""Passwords, login sessions and bearer tokens.

Passwords are hashed with bcrypt. Session cookies and MCP tokens are random strings;
the database only stores their SHA-256 hash, so a leaked table can't be used to log in.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, Request
from sqlmodel import Session, select

from database import get_session
from models import ApiToken, LoginSession, User

SESSION_COOKIE = "twiggy_session"
SESSION_DAYS = 30


# bcrypt only reads the first 72 bytes of a password, and bcrypt 5 raises an error past that,
# so sign-up refuses longer passwords and login treats them as wrong.
MAX_PASSWORD_BYTES = 72


def password_too_long(password: str) -> bool:
    return len(password.encode()) > MAX_PASSWORD_BYTES


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash or password_too_long(password):
        return False
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def new_token(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_login_session(session: Session, user_id: int) -> str:
    """Create a login session and return the raw token for the cookie."""
    token = new_token("tgs")
    session.add(
        LoginSession(
            user_id=user_id,
            token_hash=hash_token(token),
            expires_at=datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS),
        )
    )
    session.commit()
    return token


def end_login_session(session: Session, token: str | None) -> None:
    if not token:
        return
    row = session.exec(select(LoginSession).where(LoginSession.token_hash == hash_token(token))).first()
    if row:
        session.delete(row)
        session.commit()


def issue_api_token(session: Session, user_id: int, label: str) -> str:
    """Create an MCP bearer token and return it. It can't be shown again later."""
    token = new_token("tg")
    session.add(ApiToken(user_id=user_id, token_hash=hash_token(token), label=label))
    session.commit()
    return token


def user_from_api_token(session: Session, token: str) -> User | None:
    row = session.exec(
        select(ApiToken).where(ApiToken.token_hash == hash_token(token), ApiToken.revoked_at.is_(None))
    ).first()
    return session.get(User, row.user_id) if row else None


def optional_user(request: Request, session: Session = Depends(get_session)) -> User | None:
    """Dependency: the logged-in user, or None."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    row = session.exec(select(LoginSession).where(LoginSession.token_hash == hash_token(token))).first()
    if not row or row.expires_at < datetime.now(timezone.utc):
        return None
    return session.get(User, row.user_id)


def require_user(user: User | None = Depends(optional_user)) -> User:
    """Dependency: the logged-in user, or 401."""
    if user is None:
        raise HTTPException(status_code=401, detail="Log in first")
    return user


def token_user(request: Request, session: Session = Depends(get_session)) -> User:
    """Dependency: the user of an API token sent as 'Authorization: Bearer <token>', or 401.
    Used by the headless agent route that the eval script calls."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    user = user_from_api_token(session, token.strip()) if scheme.lower() == "bearer" and token.strip() else None
    if user is None:
        raise HTTPException(status_code=401, detail="Send 'Authorization: Bearer <token>'")
    return user
