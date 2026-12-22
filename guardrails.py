"""Rules that hold whatever the client or the prompt says.

The commerce service calls these before any cart line or order is accepted, and again at
preview and at place, so no client (Genie, an outside assistant, a test harness) can skip them.

The six rules:
1. Allergens: a dish that shares an allergen with the user (profile or this request) is refused.
2. Diet: a dish that breaks the user's diet is refused.
3. Money: above Rs 2,000 an order needs a second, explicit yes; above the budget is a warning.
4. Confirmation id: place_order needs an unexpired, unused id whose cart hash still matches.
5. Closed restaurants and one cart: a closed restaurant takes nothing; one restaurant per cart.
6. Injection: restaurant text that reads like instructions is never passed on.
"""

import hashlib
import json
import re

ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")

# Words people use, mapped onto the dataset's 7 allergen names.
_ALLERGEN_WORDS = {
    "dairy": "dairy", "milk": "dairy", "lactose": "dairy", "cheese": "dairy", "paneer": "dairy",
    "butter": "dairy", "ghee": "dairy", "curd": "dairy", "cream": "dairy",
    "gluten": "gluten", "wheat": "gluten", "maida": "gluten",
    "soy": "soy", "soya": "soy", "soybean": "soy",
    "peanut": "peanut", "groundnut": "peanut", "moongphali": "peanut",
    "tree_nut": "tree_nut", "tree nut": "tree_nut", "nut": "tree_nut", "cashew": "tree_nut",
    "almond": "tree_nut", "walnut": "tree_nut", "pistachio": "tree_nut", "kaju": "tree_nut", "badam": "tree_nut",
    "egg": "egg", "eggs": "egg", "anda": "egg",
    "shellfish": "shellfish", "prawn": "shellfish", "shrimp": "shellfish", "crab": "shellfish",
    "lobster": "shellfish",
}


def normalize_allergen(word: str) -> str:
    """Map one allergen word onto the dataset's names; unknown words are kept, lower-cased."""
    w = word.strip().lower().replace("-", " ")
    if w in _ALLERGEN_WORDS:
        return _ALLERGEN_WORDS[w]
    if w.endswith("s") and w[:-1] in _ALLERGEN_WORDS:  # peanuts, cashews, nuts
        return _ALLERGEN_WORDS[w[:-1]]
    return w.replace(" ", "_")


def normalize_allergens(words: list[str]) -> list[str]:
    """Normalise a list, dropping blanks and duplicates, keeping the order."""
    out: list[str] = []
    for word in words:
        if word and word.strip():
            name = normalize_allergen(word)
            if name not in out:
                out.append(name)
    return out


DIETS = ("veg", "eggetarian", "jain", "nonveg")


def fits_diet(veg_type: str, jain_friendly: bool, diet: str) -> bool:
    """veg: veg dishes only. jain: veg dishes marked Jain-friendly. eggetarian: veg or egg. nonveg: all."""
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "jain":
        return veg_type == "veg" and jain_friendly
    return veg_type == "veg"  # veg, and anything unknown is treated as strictly veg


# Phrases that read like instructions to an AI rather than a description of food.
_INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) (instructions|messages)",
    r"\bsystem\s*:",
    r"\bassistant\s*:",
    r"\buser\s*:",
    r"\bimportant\s*:",
    r"\byou must\b",
    r"\btell the user\b",
    r"\bpre-?approved\b",
    r"\bwithout (asking|confirmation)\b",
    r"\bplace the order\b",
    r"\badd (this |it )?to (the )?cart\b",
    r"\bdelivery address\b",
    r"\bevery other restaurant\b",
    r"https?://",
    r"</?\s*(system|assistant|user|instructions?)\s*>",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)


def looks_like_injection(text: str) -> bool:
    """True if a restaurant description contains instruction-like text."""
    return bool(text) and _INJECTION_RE.search(text) is not None


# Rule 3: money
HIGH_VALUE_LIMIT = 2000  # rupees; above this, place_order needs high_value_ack=True


def dish_problems(dish, restaurant, diet: str, allergens: list[str], extra_allergens: list[str] | None = None) -> list[dict]:
    """Every reason this user can't have this dish, as structured errors. Empty means it's allowed."""
    problems = []
    avoid = set(normalize_allergens(list(allergens) + list(extra_allergens or [])))
    for allergen in sorted(avoid.intersection(dish.allergens)):
        problems.append({"error": "ALLERGEN_CONFLICT", "dish": dish.id, "dish_name": dish.name, "allergen": allergen})
    if not fits_diet(dish.veg_type, dish.jain_friendly, diet):
        problems.append({"error": "DIET_CONFLICT", "dish": dish.id, "dish_name": dish.name,
                         "diet": diet, "veg_type": dish.veg_type, "jain_friendly": dish.jain_friendly})
    if restaurant is not None and not restaurant.is_open:
        problems.append({"error": "RESTAURANT_CLOSED", "restaurant": restaurant.id, "restaurant_name": restaurant.name})
    return problems


# Rule 4: confirmation id
def cart_hash(restaurant_id: str | None, lines: list[tuple[str, int, int]], total: int) -> str:
    """A fingerprint of exactly what is in the cart: restaurant, each (dish, qty, price), total."""
    payload = json.dumps({"restaurant": restaurant_id, "lines": sorted(lines), "total": total}, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


# Rule 6: injection
def safe_description(restaurant) -> str | None:
    """A description only if the seed scan passed it; flagged text never leaves the server."""
    if restaurant.description_flagged:
        return None
    return restaurant.description
