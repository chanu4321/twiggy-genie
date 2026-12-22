"""Preview, place, track and cancel. place_order only works with a valid confirmation id."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlmodel import Session, select

from commerce.cart import _cart, _items, cart_view, clear_cart
from commerce.catalog import _profile
from commerce.errors import CommerceError
from commerce.schemas import CartLine, OrderSummary, Preview
from commerce.simulator import CANCELLABLE, order_status
from guardrails import HIGH_VALUE_LIMIT, cart_hash, dish_problems
from models import Order, OrderItem, OrderPreview, Restaurant

PREVIEW_MINUTES = 5


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def _current_hash(session: Session, user_id: int) -> tuple[str, list, object]:
    cart = _cart(session, user_id, create=False)
    rows = _items(session, cart) if cart else []
    lines = [(dish.id, item.qty, item.unit_price) for item, dish in rows]
    total = sum(q * p for _, q, p in lines)
    return cart_hash(cart.restaurant_id if cart else None, lines, total), rows, cart


def preview_order(session: Session, user_id: int, now: datetime | None = None) -> Preview:
    """Re-check every line, then issue a confirmation id bound to this exact cart for 5 minutes."""
    view = cart_view(session, user_id)  # also checks the profile exists
    if not view.lines:
        raise CommerceError("CART_EMPTY", "The cart is empty, so there's nothing to preview.")
    blocking = [w for w in view.warnings if "error" in w]
    if blocking:
        raise CommerceError(blocking[0]["error"], "Something in the cart breaks a rule; remove it first.",
                            problems=blocking)

    digest, _, _ = _current_hash(session, user_id)
    preview = OrderPreview(
        confirmation_id=uuid.uuid4().hex,
        user_id=user_id,
        cart_hash=digest,
        total=view.total,
        created_at=_now(now),
        expires_at=_now(now) + timedelta(minutes=PREVIEW_MINUTES),
    )
    session.add(preview)
    session.commit()
    return Preview(
        confirmation_id=preview.confirmation_id,
        expires_at=preview.expires_at.isoformat(),
        cart=view,
        total=view.total,
        eta_min=view.eta_min,
        warnings=view.warnings,
        needs_high_value_ack=view.total > HIGH_VALUE_LIMIT,
    )


def place_order(session: Session, user_id: int, confirmation_id: str, high_value_ack: bool = False,
                now: datetime | None = None) -> OrderSummary:
    """Place the previewed cart. Every check here is in code, whatever the caller was told."""
    now = _now(now)
    profile = _profile(session, user_id)
    preview = session.get(OrderPreview, (confirmation_id or "").strip())
    # Another user's id gets the same answer as a made-up one, so ids can't be probed.
    if preview is None or preview.user_id != user_id:
        raise CommerceError("CONFIRMATION_INVALID", "That confirmation id isn't valid. Call preview_order first.")
    expires_at = preview.expires_at if preview.expires_at.tzinfo else preview.expires_at.replace(tzinfo=timezone.utc)
    if preview.used_at is not None:
        raise CommerceError("CONFIRMATION_USED", "That confirmation id was already used. Preview again.")
    if expires_at <= now:
        raise CommerceError("CONFIRMATION_EXPIRED", "That confirmation id has expired. Preview again.",
                            expired_at=expires_at.isoformat())

    digest, rows, cart = _current_hash(session, user_id)
    if not rows or digest != preview.cart_hash:
        raise CommerceError("CART_CHANGED", "The cart changed after the preview. Preview again before placing.")
    if preview.total > HIGH_VALUE_LIMIT and not high_value_ack:
        raise CommerceError("HIGH_VALUE_ACK_REQUIRED",
                            f"The total is Rs {preview.total}, above Rs {HIGH_VALUE_LIMIT}. Ask the user again, "
                            "then call place_order with high_value_ack=true.", total=preview.total)

    restaurant = session.get(Restaurant, cart.restaurant_id)
    for _, dish in rows:  # the rules are checked one last time, at the moment of ordering
        problems = dish_problems(dish, restaurant, profile.diet, profile.allergens)
        if problems:
            raise CommerceError(problems[0]["error"], "Something in the cart breaks a rule.", problems=problems)

    # Mark the id used in the same transaction that creates the order, and only if nobody beat us to it.
    used = session.exec(
        update(OrderPreview)
        .where(OrderPreview.confirmation_id == preview.confirmation_id, OrderPreview.used_at.is_(None))
        .values(used_at=now)
    )
    if used.rowcount != 1:
        session.rollback()
        raise CommerceError("CONFIRMATION_USED", "That confirmation id was already used. Preview again.")

    view = cart_view(session, user_id)
    prep = max(dish.prep_minutes for _, dish in rows)
    order = Order(
        user_id=user_id, restaurant_id=restaurant.id, confirmation_id=preview.confirmation_id,
        subtotal=view.subtotal, delivery_fee=view.delivery_fee, total=view.total,
        prep_min=prep, eta_min=view.eta_min, address=profile.address or f"{profile.city}", placed_at=now,
    )
    session.add(order)
    session.flush()
    for item, dish in rows:
        session.add(OrderItem(order_id=order.id, dish_id=dish.id, name=dish.name, veg_type=dish.veg_type,
                              allergens=dish.allergens, qty=item.qty, unit_price=item.unit_price))
    session.commit()
    clear_cart(session, user_id)
    return order_summary(session, user_id, order.id, now=now)


def _own_order(session: Session, user_id: int, order_id: int) -> Order:
    order = session.get(Order, order_id)
    if order is None or order.user_id != user_id:
        raise CommerceError("ORDER_NOT_FOUND", f"No order {order_id} for this user.", order_id=order_id)
    return order


def order_summary(session: Session, user_id: int, order_id: int, now: datetime | None = None) -> OrderSummary:
    order = _own_order(session, user_id, order_id)
    restaurant = session.get(Restaurant, order.restaurant_id)
    items = session.exec(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)).all()
    state = order_status(order.placed_at, order.prep_min, order.eta_min, order.cancelled_at, now=now)
    placed = order.placed_at if order.placed_at.tzinfo else order.placed_at.replace(tzinfo=timezone.utc)
    return OrderSummary(
        order_id=order.id, restaurant_id=restaurant.id, restaurant_name=restaurant.name,
        status=state["status"], total=order.total, placed_at=placed.isoformat(), eta_min=order.eta_min,
        eta_minutes_left=state["eta_minutes_left"], expected_delivery_at=state["expected_delivery_at"],
        timeline=state["timeline"],
        items=[CartLine(dish_id=i.dish_id, name=i.name, qty=i.qty, unit_price=i.unit_price,
                        line_total=i.qty * i.unit_price, veg_type=i.veg_type, allergens=i.allergens) for i in items],
    )


def track_order(session: Session, user_id: int, order_id: int, now: datetime | None = None) -> OrderSummary:
    return order_summary(session, user_id, order_id, now=now)


def cancel_order(session: Session, user_id: int, order_id: int, reason: str | None = None,
                 now: datetime | None = None) -> OrderSummary:
    """Only before OUT_FOR_DELIVERY, and only your own order."""
    now = _now(now)
    order = _own_order(session, user_id, order_id)
    state = order_status(order.placed_at, order.prep_min, order.eta_min, order.cancelled_at, now=now)
    if state["status"] not in CANCELLABLE:
        raise CommerceError("CANNOT_CANCEL", f"The order is {state['status']} and can't be cancelled now.",
                            status=state["status"])
    order.cancelled_at = now
    order.cancel_reason = (reason or "")[:200] or None
    session.add(order)
    session.commit()
    return order_summary(session, user_id, order_id, now=now)


def list_orders(session: Session, user_id: int, limit: int = 10, now: datetime | None = None) -> list[OrderSummary]:
    ids = session.exec(
        select(Order.id).where(Order.user_id == user_id).order_by(Order.placed_at.desc()).limit(limit)
    ).all()
    return [order_summary(session, user_id, i, now=now) for i in ids]
