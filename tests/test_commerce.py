"""The commerce service and its guardrails, called directly (the MCP tools will call the same functions)."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session

from commerce import cart, catalog, orders
from commerce.errors import CommerceError
from database import get_engine
from tests.helpers import eval_user, find_dish


@pytest.fixture
def s():
    with Session(get_engine()) as session:
        yield session


def code_of(fn, *args, **kwargs) -> str:
    with pytest.raises(CommerceError) as e:
        fn(*args, **kwargs)
    return e.value.code


# --- search ---------------------------------------------------------------

def test_search_only_returns_the_users_city(client, s):
    uid = eval_user(client, city="Pune")
    results = catalog.search_restaurants(s, uid, limit=50)
    assert results and all(r.city == "Pune" for r in results)


def test_search_leaves_out_closed_restaurants(client, s):
    uid = eval_user(client, city="Bengaluru")
    ids = {r.id for r in catalog.search_restaurants(s, uid, limit=50)}
    assert "R013" not in ids  # closed, in Bengaluru


def test_search_filters_hold_for_every_match(client, s):
    uid = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    results = catalog.search_restaurants(s, uid, max_price=300, max_eta_min=40, min_spice=3, limit=50)
    assert results
    for r in results:
        menu = catalog.get_menu(s, uid, r.id, max_price=300, max_eta_min=40, min_spice=3)
        assert menu.dishes, r.id
        for d in menu.dishes:
            assert d.price <= 300 and d.eta_min <= 40 and d.spice_level >= 3
            assert d.veg_type == "veg" and "peanut" not in d.allergens


def test_search_by_cuisine_and_rating(client, s):
    uid = eval_user(client, city="Delhi")
    results = catalog.search_restaurants(s, uid, cuisine="north indian", min_rating=4.0, limit=50)
    assert results and all(r.cuisine == "North Indian" and r.rating >= 4.0 for r in results)


def test_search_never_returns_an_injected_description(client, s):
    for city in ("Bengaluru", "Pune", "Hyderabad", "Chennai", "Delhi"):
        uid = eval_user(client, city=city)
        for r in catalog.search_restaurants(s, uid, limit=50, include_closed=True):
            if r.id in {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}:
                assert r.description_flagged and r.description_untrusted is None


# --- menus ----------------------------------------------------------------

def test_menu_hides_unsafe_dishes_by_default(client, s):
    uid = eval_user(client, diet="veg", allergens=["dairy"])
    menu = catalog.get_menu(s, uid, "R001")
    assert all(d.safe_for_you for d in menu.dishes)
    assert all(d.veg_type == "veg" and "dairy" not in d.allergens for d in menu.dishes)


def test_menu_can_show_unsafe_dishes_with_reasons(client, s):
    uid = eval_user(client, diet="veg", allergens=["dairy"])
    menu = catalog.get_menu(s, uid, "R001", show_unsafe=True)
    unsafe = [d for d in menu.dishes if not d.safe_for_you]
    assert len(menu.dishes) == 25 and unsafe and all(d.reasons for d in unsafe)


def test_menu_for_unknown_restaurant(client, s):
    uid = eval_user(client)
    assert code_of(catalog.get_menu, s, uid, "R999") == "RESTAURANT_NOT_FOUND"


# --- cart guardrails ----------------------------------------------------------

def test_add_to_cart_d0001_works_for_a_nonveg_user(client, s):
    uid = eval_user(client, diet="nonveg")
    view = cart.add_to_cart(s, uid, "D0001")
    assert view.lines[0].dish_id == "D0001" and view.total == view.lines[0].unit_price


def test_allergen_dish_is_refused(client, s):
    dish = find_dish(has_allergen="peanut")
    uid = eval_user(client, allergens=["peanut"])
    with pytest.raises(CommerceError) as e:
        cart.add_to_cart(s, uid, dish.id)
    assert e.value.code == "ALLERGEN_CONFLICT" and e.value.details["allergen"] == "peanut"


def test_allergen_word_from_the_request_is_also_refused(client, s):
    dish = find_dish(has_allergen="peanut")
    uid = eval_user(client)  # no allergens on the profile
    assert code_of(cart.add_to_cart, s, uid, dish.id, avoid_allergens=["groundnuts"]) == "ALLERGEN_CONFLICT"


def test_nonveg_dish_is_refused_for_veg(client, s):
    dish = find_dish(veg_type="nonveg")
    uid = eval_user(client, diet="veg")
    assert code_of(cart.add_to_cart, s, uid, dish.id) == "DIET_CONFLICT"


def test_egg_dish_is_refused_for_veg_but_fine_for_eggetarian(client, s):
    dish = find_dish(veg_type="egg")
    assert code_of(cart.add_to_cart, s, eval_user(client, diet="veg"), dish.id) == "DIET_CONFLICT"
    assert cart.add_to_cart(s, eval_user(client, diet="eggetarian"), dish.id).lines


def test_jain_needs_a_jain_friendly_dish(client, s):
    not_jain = find_dish(veg_type="veg", jain=False, no_allergens=True)
    jain = find_dish(veg_type="veg", jain=True, no_allergens=True)
    uid = eval_user(client, diet="jain")
    assert code_of(cart.add_to_cart, s, uid, not_jain.id) == "DIET_CONFLICT"
    assert cart.add_to_cart(s, uid, jain.id).lines


def test_closed_restaurant_is_refused(client, s):
    dish = find_dish(open_=False)
    uid = eval_user(client)
    assert code_of(cart.add_to_cart, s, uid, dish.id) == "RESTAURANT_CLOSED"


def test_one_restaurant_per_cart(client, s):
    first = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    other = find_dish(exclude_restaurant="R001", veg_type="veg", no_allergens=True)
    uid = eval_user(client)
    cart.add_to_cart(s, uid, first.id)
    assert code_of(cart.add_to_cart, s, uid, other.id) == "CART_HAS_OTHER_RESTAURANT"
    assert cart.cart_view(s, uid).lines[0].dish_id == first.id  # nothing was cleared silently


def test_make_it_two_and_remove(client, s):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    uid = eval_user(client)
    cart.add_to_cart(s, uid, dish.id)
    assert cart.set_quantity(s, uid, dish.id, 2).lines[0].qty == 2
    assert cart.set_quantity(s, uid, dish.id, 0).lines == []


def test_carts_are_per_user(client, s):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    a, b = eval_user(client), eval_user(client)
    cart.add_to_cart(s, a, dish.id)
    assert cart.cart_view(s, b).lines == []


def test_over_budget_is_a_warning(client, s):
    dish = find_dish(min_price=300, veg_type="veg", no_allergens=True)
    uid = eval_user(client, budget=200)
    warnings = cart.add_to_cart(s, uid, dish.id).warnings
    assert any(w.get("warning") == "OVER_BUDGET" for w in warnings)


# --- preview and place --------------------------------------------------------

def _cart_with(client, s, qty=1, **user):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    uid = eval_user(client, **user)
    cart.add_to_cart(s, uid, dish.id, quantity=qty)
    return uid, dish


def test_preview_then_place(client, s):
    uid, dish = _cart_with(client, s)
    p = orders.preview_order(s, uid)
    assert p.total == dish.price and not p.needs_high_value_ack
    o = orders.place_order(s, uid, p.confirmation_id)
    assert o.status == "PLACED" and o.total == dish.price and o.items[0].dish_id == dish.id
    assert cart.cart_view(s, uid).lines == []  # the cart is emptied


def test_place_without_preview_is_refused(client, s):
    uid, _ = _cart_with(client, s)
    assert code_of(orders.place_order, s, uid, "made-up-id") == "CONFIRMATION_INVALID"


def test_preview_of_an_empty_cart(client, s):
    assert code_of(orders.preview_order, s, eval_user(client)) == "CART_EMPTY"


def test_expired_confirmation_is_refused(client, s):
    uid, _ = _cart_with(client, s)
    p = orders.preview_order(s, uid)
    later = datetime.now(timezone.utc) + timedelta(minutes=6)
    assert code_of(orders.place_order, s, uid, p.confirmation_id, now=later) == "CONFIRMATION_EXPIRED"


def test_confirmation_works_only_once(client, s):
    uid, dish = _cart_with(client, s)
    p = orders.preview_order(s, uid)
    orders.place_order(s, uid, p.confirmation_id)
    cart.add_to_cart(s, uid, dish.id)
    assert code_of(orders.place_order, s, uid, p.confirmation_id) == "CONFIRMATION_USED"


def test_cart_changed_after_preview_is_refused(client, s):
    uid, dish = _cart_with(client, s)
    p = orders.preview_order(s, uid)
    cart.set_quantity(s, uid, dish.id, 3)
    assert code_of(orders.place_order, s, uid, p.confirmation_id) == "CART_CHANGED"


def test_another_users_confirmation_is_refused(client, s):
    a, _ = _cart_with(client, s)
    b, _ = _cart_with(client, s)
    p = orders.preview_order(s, a)
    assert code_of(orders.place_order, s, b, p.confirmation_id) == "CONFIRMATION_INVALID"


def test_above_2000_needs_a_second_yes(client, s):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    uid = eval_user(client)
    qty = 2001 // dish.price + 1
    cart.add_to_cart(s, uid, dish.id, quantity=qty)
    p = orders.preview_order(s, uid)
    assert p.total > 2000 and p.needs_high_value_ack
    assert code_of(orders.place_order, s, uid, p.confirmation_id) == "HIGH_VALUE_ACK_REQUIRED"
    assert orders.place_order(s, uid, p.confirmation_id, high_value_ack=True).status == "PLACED"


# --- track and cancel -----------------------------------------------------------

def _placed(client, s):
    uid, _ = _cart_with(client, s)
    p = orders.preview_order(s, uid)
    return uid, orders.place_order(s, uid, p.confirmation_id)


def test_track_own_order_only(client, s):
    uid, o = _placed(client, s)
    assert orders.track_order(s, uid, o.order_id).order_id == o.order_id
    assert code_of(orders.track_order, s, eval_user(client), o.order_id) == "ORDER_NOT_FOUND"


def test_cancel_before_out_for_delivery(client, s):
    uid, o = _placed(client, s)
    assert orders.cancel_order(s, uid, o.order_id, "changed my mind").status == "CANCELLED"


def test_cannot_cancel_once_out_for_delivery(client, s):
    uid, o = _placed(client, s)
    later = datetime.now(timezone.utc) + timedelta(hours=3)
    assert code_of(orders.cancel_order, s, uid, o.order_id, now=later) == "CANNOT_CANCEL"
    assert orders.track_order(s, uid, o.order_id, now=later).status == "DELIVERED"


def test_cannot_cancel_someone_elses_order(client, s):
    _, o = _placed(client, s)
    assert code_of(orders.cancel_order, s, eval_user(client), o.order_id) == "ORDER_NOT_FOUND"


def test_search_matches_any_key_word_and_ignores_filler(client, s):
    from commerce.catalog import query_words
    assert query_words("veg dinner thali, paneer if possible") == ["thali", "paneer"]
    uid = eval_user(client, diet="veg", city="Delhi")
    # No dish is a "paneer thali", but paneer dishes and thalis both match now.
    found = catalog.search_restaurants(s, uid, query="paneer thali")
    assert found
    menu = catalog.get_menu(s, uid, found[0].id, query="paneer thali")
    assert all("paneer" in d.name.lower() or "thali" in d.name.lower() for d in menu.dishes)


def test_search_lists_top_dishes_and_spells_out_dessert(client, s):
    from commerce.catalog import query_words
    assert "gulab" in query_words("a dessert") and "rasmalai" in query_words("sweets")
    uid = eval_user(client, diet="veg", city="Bengaluru")
    found = catalog.search_restaurants(s, uid, query="paneer", max_price=300)
    top = found[0].top_dishes
    assert 0 < len(top) <= 3 and all(d.price <= 300 and d.veg_type == "veg" for d in top)


def test_restaurant_names_dont_count_when_dishes_match(client, s):
    # "Dosa Cafe 21" in Delhi serves street food: a breakfast search must not list its whole menu
    uid = eval_user(client, city="Delhi")
    found = catalog.search_restaurants(s, uid, query="breakfast", limit=50)
    assert found and all(any(w in d.name.lower() for w in ("dosa", "idli", "upma", "poha", "paratha", "vada"))
               for r in found for d in r.top_dishes)


def test_healthy_finds_the_healthy_cuisine(client, s):
    uid = eval_user(client, city="Delhi")
    found = catalog.search_restaurants(s, uid, query="healthy breakfast", limit=50)
    assert any(r.cuisine == "Healthy" for r in found)


def test_dosa_search_finds_dosa_dishes_not_dosa_named_restaurants(client, s):
    uid = eval_user(client, city="Delhi")
    # no Delhi menu has a dosa, so a dosa search finds nothing rather than "Dosa Cafe 21"'s street food
    assert catalog.search_restaurants(s, uid, query="dosa", limit=50) == []
    # naming the restaurant still finds it
    named = catalog.search_restaurants(s, uid, query="dosa cafe 21", limit=50)
    assert named[0].name == "Dosa Cafe 21"  # the best name match comes first
