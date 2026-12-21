"""Bonus: group orders from a shared link."""

from datetime import datetime
from typing import Optional

from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from models._types import text_list_field, time_field


class GroupCart(SQLModel, table=True):
    __tablename__ = "group_carts"
    id: Optional[int] = Field(default=None, primary_key=True)
    share_token: str = Field(unique=True, index=True)
    host_user_id: int = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    restaurant_id: Optional[str] = Field(default=None, foreign_key="restaurants.id")
    created_at: datetime = time_field()
    expires_at: datetime = time_field(default_now=False)
    closed_at: Optional[datetime] = time_field(nullable=True, default_now=False)


class GroupMember(SQLModel, table=True):
    __tablename__ = "group_members"
    id: Optional[int] = Field(default=None, primary_key=True)
    group_cart_id: int = Field(foreign_key="group_carts.id", index=True, ondelete="CASCADE")
    name: str
    allergens: list[str] = text_list_field()
    items: list[dict] = Field(default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]"))
    created_at: datetime = time_field()
