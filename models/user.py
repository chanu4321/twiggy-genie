"""Users, their login sessions, their profile and their MCP tokens."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel

from models._types import text_list_field, time_field


class User(SQLModel, table=True):
    __tablename__ = "users"
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(unique=True, index=True)
    password_hash: Optional[str] = None  # empty for eval-token users
    is_eval: bool = False
    created_at: datetime = time_field()


class LoginSession(SQLModel, table=True):
    """A web login. The cookie holds a random token; only its SHA-256 hash is stored."""

    __tablename__ = "sessions"
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    token_hash: str = Field(unique=True, index=True)
    created_at: datetime = time_field()
    expires_at: datetime = time_field(default_now=False)


class Profile(SQLModel, table=True):
    __tablename__ = "profiles"
    user_id: int = Field(foreign_key="users.id", primary_key=True, ondelete="CASCADE")
    name: str = ""
    diet: str = "nonveg"  # veg | eggetarian | jain | nonveg
    allergens: list[str] = text_list_field()
    default_budget: Optional[int] = None
    city: str
    address: str = ""
    lat: float
    lng: float


class ApiToken(SQLModel, table=True):
    """A bearer token for /mcp. Only its SHA-256 hash is stored."""

    __tablename__ = "api_tokens"
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    token_hash: str = Field(unique=True, index=True)
    label: str = ""
    created_at: datetime = time_field()
    revoked_at: Optional[datetime] = time_field(nullable=True, default_now=False)
