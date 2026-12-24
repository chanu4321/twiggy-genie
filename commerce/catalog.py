"""Search and menus. Dishes that break the user's profile never count as matches."""

import re

from sqlmodel import Session, select

from commerce.errors import CommerceError
from commerce.eta import distance_km, eta_minutes
from commerce.schemas import DishBrief, DishResult, Menu, RestaurantResult
from guardrails import dish_problems, normalize_allergens, safe_description
from models import Dish, Profile, Restaurant


# Words that say how, not what: they would match nothing useful in dish or restaurant names.
STOPWORDS = {
    "veg", "vegetarian", "nonveg", "non", "food", "something", "some", "meal", "dinner", "lunch", "breakfast",
    "snack", "order", "want", "please", "possible", "with", "and", "for", "the", "under", "around", "near",
    "rs", "rupees", "cheap", "quick", "fast", "good", "best", "nice", "any", "if", "me", "my",
    "spicy", "spice", "hot", "mild", "tasty", "office", "people", "two", "get",
}


# Words people use for a kind of dish that no dish name contains.
SYNONYMS = {
    "dessert": ["dessert", "gulab", "jamun", "rasmalai", "custard", "brownie", "chocolate", "kheer", "chikki"],
    "sweet": ["dessert", "gulab", "jamun", "rasmalai", "custard", "brownie", "chocolate", "kheer", "chikki"],
    "mithai": ["gulab", "jamun", "rasmalai", "chikki"],
    "noodle": ["noodles", "hakka"],
    "breakfast": ["dosa", "idli", "upma", "poha", "paratha", "vada"],
    # "Healthy" is one of the dataset's cuisines; these dishes elsewhere are the lighter ones too.
    "healthy": ["healthy", "salad", "quinoa", "sprouts", "millet", "grilled", "idli", "upma"],
    "light": ["healthy", "salad", "quinoa", "sprouts", "millet", "grilled", "idli", "upma"],
}


def query_words(query: str | None) -> list[str]:
    """The words of a search worth matching: lower case, letters only, no filler words, kinds of dish
    spelled out ("dessert" becomes gulab jamun, rasmalai and the rest)."""
    out: list[str] = []
    for w in re.findall(r"[a-z]+", (query or "").lower()):
        kind = SYNONYMS.get(w.rstrip("s"))  # a kind of dish is spelled out even if it's also a filler word
        if kind is None and (len(w) <= 2 or w in STOPWORDS):
            continue
        for word in kind or [w]:
            if word not in out:
                out.append(word)
    return out


def _hits(d: Dish, r: Restaurant, words: list[str], names: bool = False) -> int:
    """How many of the words appear in the dish name or the cuisine, and with names=True the restaurant's
    name too. Names are a fallback only: the dataset's names don't describe the food ("Dosa Cafe 21"
    serves street food), so a name match alone would show a whole unrelated menu."""
    haystack = f"{d.name} {r.cuisine} {r.name if names else ''}".lower()
    return sum(1 for w in words if w in haystack)


def _profile(session: Session, user_id: int) -> Profile:
    profile = session.get(Profile, user_id)
    if profile is None:
        raise CommerceError("PROFILE_MISSING", "This user has no profile yet.")
    return profile


def _reasons(problems: list[dict]) -> list[str]:
    out = []
    for p in problems:
        if p["error"] == "ALLERGEN_CONFLICT":
            out.append(f"contains {p['allergen']}")
        elif p["error"] == "DIET_CONFLICT":
            out.append(f"not {p['diet']} ({p['veg_type']}{', not Jain' if p['diet'] == 'jain' else ''})")
    return out


def _restaurant_result(r: Restaurant, profile: Profile, prep: int, matching: int, cheapest: int | None,
                       top: list[Dish] | None = None) -> RestaurantResult:
    return RestaurantResult(
        id=r.id, name=r.name, city=r.city, cuisine=r.cuisine, rating=r.rating, price_band=r.price_band,
        is_open=r.is_open, open_hours=r.open_hours,
        distance_km=round(distance_km(r.lat, r.lng, profile.lat, profile.lng), 1),
        eta_min=eta_minutes(prep, r.lat, r.lng, profile.lat, profile.lng),
        matching_dishes=matching, cheapest_match=cheapest,
        description_untrusted=safe_description(r), description_flagged=r.description_flagged,
        top_dishes=[DishBrief(id=d.id, name=d.name, price=d.price, veg_type=d.veg_type, spice_level=d.spice_level,
                              eta_min=eta_minutes(d.prep_minutes, r.lat, r.lng, profile.lat, profile.lng))
                    for d in top or []],
    )


def _dish_result(d: Dish, r: Restaurant, profile: Profile, problems: list[dict]) -> DishResult:
    return DishResult(
        id=d.id, name=d.name, veg_type=d.veg_type, jain_friendly=d.jain_friendly, spice_level=d.spice_level,
        allergens=d.allergens, price=d.price, prep_minutes=d.prep_minutes, rating=d.rating,
        eta_min=eta_minutes(d.prep_minutes, r.lat, r.lng, profile.lat, profile.lng),
        safe_for_you=not problems, reasons=_reasons(problems),
    )


def _dish_matches(d: Dish, r: Restaurant, profile: Profile, *, query: str | None, max_price: int | None,
                  min_spice: int | None, max_spice: int | None, max_eta_min: int | None, names: bool = False) -> bool:
    if max_price is not None and d.price > max_price:
        return False
    if min_spice is not None and d.spice_level < min_spice:
        return False
    if max_spice is not None and d.spice_level > max_spice:
        return False
    if max_eta_min is not None and eta_minutes(d.prep_minutes, r.lat, r.lng, profile.lat, profile.lng) > max_eta_min:
        return False
    words = query_words(query)
    # Any word is enough: "paneer thali" finds paneer dishes and thalis; search ranks dishes matching more words first.
    if words and _hits(d, r, words, names) == 0:
        return False
    return True


def search_restaurants(
    session: Session,
    user_id: int,
    *,
    query: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_min: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    exclude_allergens: list[str] | None = None,
    include_closed: bool = False,
    limit: int = 10,
) -> list[RestaurantResult]:
    """Restaurants in the user's city with at least one dish that fits every filter and the profile."""
    profile = _profile(session, user_id)
    stmt = select(Restaurant).where(Restaurant.city == profile.city)
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if not include_closed:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    restaurants = session.exec(stmt).all()
    if not restaurants:
        return []

    extra = normalize_allergens(exclude_allergens or [])
    dishes = session.exec(select(Dish).where(Dish.restaurant_id.in_([r.id for r in restaurants]))).all()
    by_restaurant: dict[str, list[Dish]] = {}
    for d in dishes:
        by_restaurant.setdefault(d.restaurant_id, []).append(d)

    words = query_words(query)

    def run(names: bool) -> list[RestaurantResult]:
        results, best_hits = [], {}
        for r in restaurants:
            matches = []
            for d in by_restaurant.get(r.id, []):
                if veg_only and d.veg_type != "veg":
                    continue
                # The profile check ignores is_open: closed restaurants are shown (if asked for) but never match orders.
                if dish_problems(d, None, profile.diet, profile.allergens, extra):
                    continue
                if _dish_matches(d, r, profile, query=query, max_price=max_price, min_spice=min_spice,
                                 max_spice=max_spice, max_eta_min=max_eta_min, names=names):
                    matches.append(d)
            if matches:
                ranked = sorted(matches, key=lambda d: (-_hits(d, r, words, names), -(d.rating or 0), d.price))
                results.append(_restaurant_result(r, profile, min(d.prep_minutes for d in matches),
                                                  len(matches), min(d.price for d in matches), top=ranked[:3]))
                best_hits[r.id] = max((_hits(d, r, words, names) for d in matches), default=0)
        results.sort(key=lambda x: (-best_hits[x.id], -x.rating, x.eta_min))
        return results[:limit]

    # Food words only. A restaurant's name counts when no dish or cuisine matches and the query reads like
    # a name ("dosa cafe 21": two words or more, all in one restaurant's name). "dosa" alone never matches
    # the name "Dosa Cafe 21", whose menu has no dosa.
    found = run(names=False)
    if found or len(words) < 2:
        return found
    if not any(all(w in r.name.lower() for w in words) for r in restaurants):
        return []
    return run(names=True)


def get_menu(
    session: Session,
    user_id: int,
    restaurant_id: str,
    *,
    query: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_min: int | None = None,
    exclude_allergens: list[str] | None = None,
    show_unsafe: bool = False,
) -> Menu:
    """A restaurant's dishes for this user. Unsafe dishes are left out unless show_unsafe, and then flagged."""
    profile = _profile(session, user_id)
    r = session.get(Restaurant, restaurant_id.strip().upper())
    if r is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"No restaurant with id {restaurant_id}.", restaurant=restaurant_id)
    extra = normalize_allergens(exclude_allergens or [])
    dishes = session.exec(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id)).all()

    shown, hidden = [], 0
    for d in dishes:
        if not _dish_matches(d, r, profile, query=query, max_price=max_price,
                             min_spice=min_spice, max_spice=max_spice, max_eta_min=max_eta_min):
            continue
        problems = dish_problems(d, None, profile.diet, profile.allergens, extra)
        if problems and not show_unsafe:
            hidden += 1
            continue
        shown.append(_dish_result(d, r, profile, problems))

    safe = [d for d in shown if d.safe_for_you]
    prep = min((d.prep_minutes for d in safe), default=min((d.prep_minutes for d in dishes), default=0))
    return Menu(
        restaurant=_restaurant_result(r, profile, prep, len(safe), min((d.price for d in safe), default=None)),
        dishes=shown,
        hidden_unsafe=hidden,
    )


def profile_blocks(session: Session, user_id: int, query: str | None) -> dict[str, int]:
    """When a search finds nothing: how many dishes in the user's city match the words but clash with
    their profile, by reason (an allergen or the diet). Lets an agent say why instead of searching again."""
    words = query_words(query)
    if not words:
        return {}
    profile = _profile(session, user_id)
    rows = session.exec(select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)
                        .where(Restaurant.city == profile.city)).all()
    reasons: dict[str, int] = {}
    for d, r in rows:
        if _hits(d, r, words) == 0:
            continue
        for problem in dish_problems(d, None, profile.diet, profile.allergens):
            key = f"contains {problem['allergen']}" if problem["error"] == "ALLERGEN_CONFLICT" else f"not {profile.diet}"
            reasons[key] = reasons.get(key, 0) + 1
    return reasons
