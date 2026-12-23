"""The constraint step: each turn the model fills this object, and code decides whether to ask or act.

The model is good at reading "something light, no peanuts, under 300, quick". Deciding whether
that is enough to go on is a rule, so it lives here, where it can be tested.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from guardrails import normalize_allergens


class Constraints(BaseModel):
    intent: Literal["order_food", "edit_cart", "track_or_cancel", "question", "other"] = Field(
        default="order_food", description="What the user wants this turn")
    dish: str | None = Field(default=None, description="A dish or item they named, e.g. 'paneer tikka'")
    cuisine: str | None = None
    mood: str | None = Field(default=None, description="A loose wish such as 'something light' or 'comfort food'")
    avoid_allergens: list[str] = Field(default_factory=list, description="Allergens they said to avoid in this chat")
    max_price: int | None = Field(default=None, ge=0, description="Budget for the whole order, in rupees")
    max_eta_min: int | None = Field(default=None, ge=1, description="How soon they want it, in minutes")
    spice: Literal["mild", "medium", "hot"] | None = None
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = Field(
        default=None, description="A diet they named in this message, e.g. 'jain food'")
    quantity: int | None = Field(default=None, ge=1, le=20)
    swap_out: str | None = Field(default=None, description="An item in the cart they want replaced")
    wants_usual: bool = Field(default=False, description="They asked for their usual or a past order")


def read_constraints(args: dict) -> tuple[Constraints, list[str]]:
    """Validate what the model sent, dropping any field it got wrong instead of failing the whole step.
    Returns the constraints and the names of the fields that were dropped."""
    data = {k: v for k, v in args.items() if v is not None and k in Constraints.model_fields}
    dropped = sorted(set(args) - set(data))
    for _ in range(len(data) + 1):
        try:
            return Constraints.model_validate(data), dropped
        except ValidationError as exc:
            bad = {str(err["loc"][0]) for err in exc.errors() if err["loc"]}
            if not bad:
                break
            dropped += sorted(bad)
            data = {k: v for k, v in data.items() if k not in bad}
    return Constraints(), dropped + sorted(data)


def decide(c: Constraints, cart_empty: bool = False) -> dict:
    """Ask when a food order has nothing to search on, or a cart edit has no cart; act otherwise.
    A diet or an allergen counts as something to search on: "jain food, gluten free" can be searched."""
    if c.intent == "order_food" and not c.wants_usual and not any(
        [c.dish, c.cuisine, c.mood, c.spice, c.max_price, c.max_eta_min, c.diet, c.avoid_allergens]
    ):
        return {"decision": "ask",
                "instruction": "Ask one short question: what they feel like, or a cuisine. Don't search yet."}
    if c.intent == "edit_cart" and cart_empty:
        return {"decision": "ask",
                "instruction": "The cart is empty. Ask what they'd like (e.g. 'two of what?'). Don't add anything yet."}
    return {"decision": "act", "instruction": "Go ahead with the tools."}


def numbers_in(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", text or "")]


def merge(saved: dict, c: Constraints, user_text: str = "", user_agreed: bool = False) -> dict:
    """Allergens said in chat add up for the rest of the chat; the other limits follow the latest turn.

    A price limit can only go up when the user says so: their message names an amount at least that
    high, or it is a plain yes to raising it. The model alone can't loosen the user's budget."""
    merged = dict(saved)
    merged["avoid_allergens"] = sorted(set(saved.get("avoid_allergens", [])) | set(normalize_allergens(c.avoid_allergens)))
    for key in ("max_eta_min", "spice"):
        value = getattr(c, key)
        if value is not None:
            merged[key] = value
    if c.max_price is not None:
        old = saved.get("max_price")
        raised = old is not None and c.max_price > old
        if not raised or user_agreed or any(n >= c.max_price for n in numbers_in(user_text)):
            merged["max_price"] = c.max_price
    return merged
