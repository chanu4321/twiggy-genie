"""Genie's chat history, its waiting preview and the chat's constraints, stored per user.

All of it lives in Postgres because each request may run on a different serverless instance.
These functions are plain and synchronous; the agent calls them on a worker thread.
"""

import os
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, func, select

from database import get_engine
from models import ChatMessage, GenieState, Profile

HISTORY_LIMIT = 30  # messages sent back to the model each turn


def daily_limit() -> int:
    """Messages a user may send Genie in 24 hours, so the free model quota lasts until Jan 31."""
    try:
        return int(os.environ.get("GENIE_DAILY_MESSAGES", "60"))
    except ValueError:
        return 60


def messages_today(user_id: int) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    with Session(get_engine()) as s:
        return s.exec(select(func.count()).select_from(ChatMessage).where(
            ChatMessage.user_id == user_id, ChatMessage.role == "user", ChatMessage.created_at >= since,
        )).one()


def profile_of(user_id: int) -> dict | None:
    with Session(get_engine()) as s:
        p = s.get(Profile, user_id)
        return None if p is None else {
            "name": p.name, "diet": p.diet, "allergens": list(p.allergens), "budget": p.default_budget,
            "city": p.city, "address": p.address,
        }


def history(user_id: int) -> list[dict]:
    """The last messages in OpenAI chat format, starting at a user message so no tool result is orphaned."""
    with Session(get_engine()) as s:
        rows = s.exec(select(ChatMessage).where(ChatMessage.user_id == user_id)
                      .order_by(ChatMessage.id.desc()).limit(HISTORY_LIMIT)).all()
    rows = list(reversed(rows))
    while rows and rows[0].role != "user":
        rows.pop(0)
    out = []
    for m in rows:
        msg = {"role": m.role, "content": m.content}
        if m.tool_calls:
            msg["tool_calls"] = m.tool_calls
        if m.tool_call_id:
            msg["tool_call_id"] = m.tool_call_id
        out.append(msg)
    return out


def save(user_id: int, messages: list[dict]) -> None:
    with Session(get_engine()) as s:
        for m in messages:
            s.add(ChatMessage(user_id=user_id, role=m["role"], content=m.get("content") or "",
                              tool_calls=m.get("tool_calls"), tool_call_id=m.get("tool_call_id")))
        s.commit()


def visible_history(user_id: int, limit: int = 40) -> list[dict]:
    """What the chat page shows on load: the user's words and Genie's replies, no tool plumbing."""
    with Session(get_engine()) as s:
        rows = s.exec(select(ChatMessage).where(ChatMessage.user_id == user_id, ChatMessage.content != "",
                                                ChatMessage.role.in_(["user", "assistant"]))
                      .order_by(ChatMessage.id.desc()).limit(limit)).all()
    return [{"role": m.role, "content": m.content} for m in reversed(rows)]


def get_state(user_id: int) -> dict:
    with Session(get_engine()) as s:
        st = s.get(GenieState, user_id)
        return {"pending_preview": st.pending_preview if st else None, "constraints": dict(st.constraints) if st else {}}


def set_state(user_id: int, **changes) -> None:
    with Session(get_engine()) as s:
        st = s.get(GenieState, user_id) or GenieState(user_id=user_id)
        for key, value in changes.items():
            setattr(st, key, value)
        s.add(st)
        s.commit()


def clear_chat(user_id: int) -> None:
    with Session(get_engine()) as s:
        for m in s.exec(select(ChatMessage).where(ChatMessage.user_id == user_id)).all():
            s.delete(m)
        st = s.get(GenieState, user_id)
        if st:
            s.delete(st)
        s.commit()


def usual(user_id: int) -> dict | None:
    """The user's usual: the restaurant they ordered from most in their last 10 orders, and what they got
    there last time. Cancelled orders don't count. None when there's no history."""
    from collections import Counter

    from models import Order, OrderItem, Restaurant

    with Session(get_engine()) as s:
        past = s.exec(select(Order).where(Order.user_id == user_id, Order.cancelled_at.is_(None))
                      .order_by(Order.placed_at.desc()).limit(10)).all()
        if not past:
            return None
        top, times = Counter(o.restaurant_id for o in past).most_common(1)[0]
        last = next(o for o in past if o.restaurant_id == top)
        items = s.exec(select(OrderItem).where(OrderItem.order_id == last.id)).all()
        restaurant = s.get(Restaurant, top)
        return {"restaurant_id": top, "restaurant": restaurant.name, "times": times,
                "items": [{"dish_id": i.dish_id, "name": i.name, "qty": i.qty} for i in items]}
