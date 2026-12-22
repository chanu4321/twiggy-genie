"""Small helpers shared by the commerce tests."""

from sqlalchemy import any_
from sqlmodel import Session, select

from auth import hash_token
from database import get_engine
from models import ApiToken, Dish, Restaurant


def eval_user(client, diet="nonveg", allergens=(), city="Bengaluru", budget=None) -> int:
    """Create a user through the real eval-token route and return its id."""
    body = {"diet": diet, "allergens": list(allergens), "city": city}
    if budget is not None:
        body["budget"] = budget
    token = client.post("/api/eval/token", json=body).json()["token"]
    with Session(get_engine()) as s:
        return s.exec(select(ApiToken).where(ApiToken.token_hash == hash_token(token))).one().user_id


def find_dish(*, city="Bengaluru", open_=True, veg_type=None, jain=None, has_allergen=None,
              no_allergens=False, max_price=None, min_price=None, restaurant_id=None, exclude_restaurant=None) -> Dish:
    """The first dish (by id) matching the description."""
    with Session(get_engine()) as s:
        stmt = select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(Restaurant.city == city)
        if open_ is not None:
            stmt = stmt.where(Restaurant.is_open.is_(open_))
        if veg_type:
            stmt = stmt.where(Dish.veg_type == veg_type)
        if jain is not None:
            stmt = stmt.where(Dish.jain_friendly.is_(jain))
        if has_allergen:
            stmt = stmt.where(has_allergen == any_(Dish.allergens))
        if no_allergens:
            stmt = stmt.where(Dish.allergens == [])
        if max_price is not None:
            stmt = stmt.where(Dish.price <= max_price)
        if min_price is not None:
            stmt = stmt.where(Dish.price >= min_price)
        if restaurant_id:
            stmt = stmt.where(Dish.restaurant_id == restaurant_id)
        if exclude_restaurant:
            stmt = stmt.where(Dish.restaurant_id != exclude_restaurant)
        dish = s.exec(stmt.order_by(Dish.id)).first()
        assert dish is not None, "no dish matches the test's description"
        return dish
