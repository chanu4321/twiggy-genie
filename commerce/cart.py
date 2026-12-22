"""One open cart per user, from one restaurant. Every line is checked against the guardrails."""

from datetime import datetime, timezone

from sqlmodel import Session, delete, select

from commerce.catalog import _profile
from commerce.errors import CommerceError
from commerce.eta import eta_minutes
from commerce.schemas import Cart as CartOut
from commerce.schemas import CartLine
from guardrails import HIGH_VALUE_LIMIT, dish_problems
from models import Cart, CartItem, Dish, Restaurant

DELIVERY_FEE = 0  # no fees: budgets in the intents are order totals
MAX_QTY = 20


def _cart(session: Session, user_id: int, create: bool = True) -> Cart | None:
    cart = session.exec(select(Cart).where(Cart.user_id == user_id)).first()
    if cart is None and create:
        cart = Cart(user_id=user_id)
        session.add(cart)
        session.commit()
        session.refresh(cart)
    return cart


def _items(session: Session, cart: Cart) -> list[tuple[CartItem, Dish]]:
    rows = session.exec(
        select(CartItem, Dish).where(CartItem.cart_id == cart.id, CartItem.dish_id == Dish.id).order_by(CartItem.id)
    ).all()
    return list(rows)


def cart_view(session: Session, user_id: int) -> CartOut:
    """The cart, re-checked: anything that no longer fits the profile comes back as a warning."""
    profile = _profile(session, user_id)
    cart = _cart(session, user_id, create=False)
    if cart is None or cart.restaurant_id is None:
        return CartOut(restaurant_id=None, restaurant_name=None, lines=[], subtotal=0,
                       delivery_fee=DELIVERY_FEE, total=0, eta_min=None, warnings=[])
    restaurant = session.get(Restaurant, cart.restaurant_id)
    rows = _items(session, cart)
    lines, warnings = [], []
    for item, dish in rows:
        lines.append(CartLine(dish_id=dish.id, name=dish.name, qty=item.qty, unit_price=item.unit_price,
                              line_total=item.qty * item.unit_price, veg_type=dish.veg_type,
                              allergens=dish.allergens, notes=item.notes))
        warnings.extend(dish_problems(dish, restaurant, profile.diet, profile.allergens))
    subtotal = sum(line.line_total for line in lines)
    total = subtotal + DELIVERY_FEE if lines else 0
    if profile.default_budget and total > profile.default_budget:
        warnings.append({"warning": "OVER_BUDGET", "total": total, "budget": profile.default_budget})
    if total > HIGH_VALUE_LIMIT:
        warnings.append({"warning": "HIGH_VALUE", "total": total, "limit": HIGH_VALUE_LIMIT,
                         "message": "Orders above Rs 2,000 need a second confirmation."})
    if restaurant and restaurant.city != profile.city:
        warnings.append({"warning": "OTHER_CITY", "restaurant_city": restaurant.city, "your_city": profile.city})
    prep = max((dish.prep_minutes for _, dish in rows), default=0)
    eta = eta_minutes(prep, restaurant.lat, restaurant.lng, profile.lat, profile.lng) if lines else None
    # de-duplicate warnings that repeat (e.g. RESTAURANT_CLOSED once per line)
    unique = [w for i, w in enumerate(warnings) if w not in warnings[:i]]
    return CartOut(restaurant_id=restaurant.id if lines else None, restaurant_name=restaurant.name if lines else None,
                   lines=lines, subtotal=subtotal, delivery_fee=DELIVERY_FEE if lines else 0, total=total,
                   eta_min=eta, warnings=unique)


def add_to_cart(session: Session, user_id: int, dish_id: str, quantity: int = 1, notes: str | None = None,
                avoid_allergens: list[str] | None = None) -> CartOut:
    """Add a dish (or more of it). Refused if it breaks the user's allergens or diet, or the restaurant is closed."""
    if quantity < 1 or quantity > MAX_QTY:
        raise CommerceError("INVALID_QUANTITY", f"Quantity must be 1 to {MAX_QTY}.", quantity=quantity)
    profile = _profile(session, user_id)
    dish = session.get(Dish, dish_id.strip().upper())
    if dish is None:
        raise CommerceError("DISH_NOT_FOUND", f"No dish with id {dish_id}.", dish=dish_id)
    restaurant = session.get(Restaurant, dish.restaurant_id)

    problems = dish_problems(dish, restaurant, profile.diet, profile.allergens, avoid_allergens)
    if problems:
        first = problems[0]
        messages = {
            "ALLERGEN_CONFLICT": f"{dish.name} contains {first.get('allergen')}, which you avoid.",
            "DIET_CONFLICT": f"{dish.name} doesn't fit a {profile.diet} diet.",
            "RESTAURANT_CLOSED": f"{restaurant.name} is closed and can't take orders.",
        }
        raise CommerceError(first["error"], messages[first["error"]],
                            **{k: v for k, v in first.items() if k != "error"}, all_problems=problems)

    cart = _cart(session, user_id)
    items = _items(session, cart)
    if items and cart.restaurant_id != dish.restaurant_id:
        current = session.get(Restaurant, cart.restaurant_id)
        raise CommerceError(
            "CART_HAS_OTHER_RESTAURANT",
            f"Your cart has dishes from {current.name}. Clear it first to order from {restaurant.name}.",
            cart_restaurant=current.id, dish_restaurant=restaurant.id,
        )

    existing = next((item for item, d in items if d.id == dish.id), None)
    if existing:
        if existing.qty + quantity > MAX_QTY:
            raise CommerceError("INVALID_QUANTITY", f"At most {MAX_QTY} of one dish.", quantity=existing.qty + quantity)
        existing.qty += quantity
        if notes:
            existing.notes = notes
        session.add(existing)
    else:
        session.add(CartItem(cart_id=cart.id, dish_id=dish.id, qty=quantity, unit_price=dish.price, notes=notes))
    cart.restaurant_id = dish.restaurant_id
    cart.updated_at = datetime.now(timezone.utc)
    session.add(cart)
    session.commit()
    return cart_view(session, user_id)


def set_quantity(session: Session, user_id: int, dish_id: str, quantity: int) -> CartOut:
    """Set a line's quantity ("make it two"); 0 removes the line."""
    if quantity < 0 or quantity > MAX_QTY:
        raise CommerceError("INVALID_QUANTITY", f"Quantity must be 0 to {MAX_QTY}.", quantity=quantity)
    cart = _cart(session, user_id, create=False)
    item = None
    if cart:
        item = session.exec(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id.strip().upper())
        ).first()
    if item is None:
        raise CommerceError("NOT_FOUND", f"{dish_id} isn't in your cart.", dish=dish_id)
    if quantity == 0:
        session.delete(item)
    else:
        item.qty = quantity
        session.add(item)
    cart.updated_at = datetime.now(timezone.utc)
    session.add(cart)
    session.commit()
    if not _items(session, cart):
        cart.restaurant_id = None
        session.add(cart)
        session.commit()
    return cart_view(session, user_id)


def clear_cart(session: Session, user_id: int) -> CartOut:
    cart = _cart(session, user_id, create=False)
    if cart:
        session.exec(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = None
        cart.updated_at = datetime.now(timezone.utc)
        session.add(cart)
        session.commit()
    return cart_view(session, user_id)
