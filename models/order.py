"""Order previews (the confirmation flow), orders and their lines."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel

from models._types import text_list_field, time_field


class OrderPreview(SQLModel, table=True):
    """Written by preview_order. place_order needs this id, unexpired, unused, with a matching cart hash."""

    __tablename__ = "order_previews"
    confirmation_id: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    cart_hash: str
    total: int
    created_at: datetime = time_field()
    expires_at: datetime = time_field(default_now=False)
    used_at: Optional[datetime] = time_field(nullable=True, default_now=False)


class Order(SQLModel, table=True):
    """Status is worked out from placed_at by the simulator; cancelled_at overrides it."""

    __tablename__ = "orders"
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    restaurant_id: str = Field(foreign_key="restaurants.id")
    confirmation_id: str
    subtotal: int
    delivery_fee: int
    total: int
    prep_min: int
    eta_min: int
    address: str = ""
    placed_at: datetime = time_field(index=True)
    cancelled_at: Optional[datetime] = time_field(nullable=True, default_now=False)
    cancel_reason: Optional[str] = None


class OrderItem(SQLModel, table=True):
    """A snapshot of the dish at order time."""

    __tablename__ = "order_items"
    id: Optional[int] = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="orders.id", index=True, ondelete="CASCADE")
    dish_id: str
    name: str
    veg_type: str
    allergens: list[str] = text_list_field()
    qty: int
    unit_price: int
