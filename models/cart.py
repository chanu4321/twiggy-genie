"""One open cart per user, holding dishes from one restaurant."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel

from models._types import time_field


class Cart(SQLModel, table=True):
    __tablename__ = "carts"
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True, ondelete="CASCADE")
    restaurant_id: Optional[str] = Field(default=None, foreign_key="restaurants.id")
    updated_at: datetime = time_field()


class CartItem(SQLModel, table=True):
    __tablename__ = "cart_items"
    id: Optional[int] = Field(default=None, primary_key=True)
    cart_id: int = Field(foreign_key="carts.id", index=True, ondelete="CASCADE")
    dish_id: str = Field(foreign_key="dishes.id")
    qty: int
    unit_price: int
    notes: Optional[str] = None
