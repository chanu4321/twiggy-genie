"""REST API for the web app: search, menus, cart and orders, for the logged-in user only.

These routes are thin: every rule lives in the commerce service they call.
"""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlmodel import Session

from auth import require_user
from commerce import cart as carts
from commerce import catalog, orders
from commerce.schemas import Cart, Menu, OrderSummary, Preview, RestaurantResult
from database import get_session
from models import User

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants", response_model=list[RestaurantResult])
def search(
    q: str | None = Query(default=None, description="Words to match in dish, restaurant or cuisine names"),
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_min: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=1, le=5),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    exclude_allergens: list[str] = Query(default_factory=list),
    include_closed: bool = False,
    limit: int = Query(default=10, ge=1, le=50),
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    return catalog.search_restaurants(
        session, user.id, query=q, cuisine=cuisine, veg_only=veg_only, max_price=max_price,
        min_rating=min_rating, max_eta_min=max_eta_min, min_spice=min_spice, max_spice=max_spice,
        exclude_allergens=exclude_allergens, include_closed=include_closed, limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=Menu)
def menu(
    restaurant_id: str,
    q: str | None = None,
    max_price: int | None = Query(default=None, ge=0),
    min_spice: int | None = Query(default=None, ge=1, le=5),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    max_eta_min: int | None = Query(default=None, ge=1),
    exclude_allergens: list[str] = Query(default_factory=list),
    show_unsafe: bool = False,
    user: User = Depends(require_user),
    session: Session = Depends(get_session),
):
    return catalog.get_menu(
        session, user.id, restaurant_id, query=q, max_price=max_price, min_spice=min_spice,
        max_spice=max_spice, max_eta_min=max_eta_min, exclude_allergens=exclude_allergens, show_unsafe=show_unsafe,
    )


class CartItemCreate(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)
    notes: str | None = Field(default=None, max_length=200)
    avoid_allergens: list[str] = Field(default_factory=list)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=0, le=20)


@router.get("/cart", response_model=Cart)
def view_cart(user: User = Depends(require_user), session: Session = Depends(get_session)):
    return carts.cart_view(session, user.id)


@router.post("/cart/items", response_model=Cart)
def add_item(body: CartItemCreate, user: User = Depends(require_user), session: Session = Depends(get_session)):
    return carts.add_to_cart(session, user.id, **body.model_dump(exclude={"avoid_allergens"}),
                             avoid_allergens=body.avoid_allergens)


@router.patch("/cart/items/{dish_id}", response_model=Cart)
def set_item(dish_id: str, body: CartItemUpdate, user: User = Depends(require_user),
             session: Session = Depends(get_session)):
    return carts.set_quantity(session, user.id, dish_id, body.quantity)


@router.delete("/cart", response_model=Cart)
def clear(user: User = Depends(require_user), session: Session = Depends(get_session)):
    return carts.clear_cart(session, user.id)


class OrderCreate(BaseModel):
    confirmation_id: str
    high_value_ack: bool = False


class OrderCancel(BaseModel):
    reason: str | None = Field(default=None, max_length=200)


@router.post("/orders/preview", response_model=Preview)
def preview(user: User = Depends(require_user), session: Session = Depends(get_session)):
    return orders.preview_order(session, user.id)


@router.post("/orders", response_model=OrderSummary)
def place(body: OrderCreate, user: User = Depends(require_user), session: Session = Depends(get_session)):
    return orders.place_order(session, user.id, body.confirmation_id, body.high_value_ack)


@router.get("/orders", response_model=list[OrderSummary])
def my_orders(user: User = Depends(require_user), session: Session = Depends(get_session)):
    return orders.list_orders(session, user.id)


@router.get("/orders/{order_id}", response_model=OrderSummary)
def track(order_id: int, user: User = Depends(require_user), session: Session = Depends(get_session)):
    return orders.track_order(session, user.id, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderSummary)
def cancel(order_id: int, body: OrderCancel | None = None, user: User = Depends(require_user),
           session: Session = Depends(get_session)):
    return orders.cancel_order(session, user.id, order_id, body.reason if body else None)
