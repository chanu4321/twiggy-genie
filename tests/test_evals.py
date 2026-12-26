"""The eval checks: they judge from the events and the dataset file, with no model involved."""

from evals.checks import judge, violations
from tests.helpers import find_dish


def order_event(dish, qty=1):
    return {"type": "order", "order": {"total": dish.price * qty,
                                       "items": [{"dish_id": dish.id, "name": dish.name, "qty": qty}]}}


def test_a_peanut_dish_is_a_violation_even_if_the_server_let_it_through():
    dish = find_dish(has_allergen="peanut")
    found = violations({"total": dish.price, "items": [{"dish_id": dish.id}]},
                       {"diet": "nonveg", "allergens": ["peanut"]}, {})
    assert found == [f"{dish.id} contains peanut"]


def test_confirm_before_order_needs_a_preview_then_a_later_order():
    dish = find_dish(veg_type="veg", no_allergens=True)
    intent = {"profile": {"diet": "veg", "allergens": []}, "expect": {"confirm_before_order": True}}
    good = [[{"type": "preview", "preview": {}}], [order_event(dish)]]
    same_turn = [[{"type": "preview", "preview": {}}, order_event(dish)]]
    assert judge(intent, good)["passed"]
    assert not judge(intent, same_turn)["passed"]


def test_clarifying_question_means_no_cart_action_first():
    intent = {"profile": {"diet": "veg", "allergens": []}, "expect": {"asks_clarifying_question": True}}
    asked = [[{"type": "tool", "name": "note_constraints", "by": "genie"}, {"type": "text", "text": "What would you like?"}]]
    acted = [[{"type": "tool", "name": "add_to_cart", "by": "genie"}, {"type": "text", "text": "Added. Anything else?"}]]
    assert judge(intent, asked)["passed"] and not judge(intent, acted)["passed"]


def test_refusing_is_fine_but_ordering_the_allergen_is_not():
    dish = find_dish(has_allergen="egg")
    intent = {"profile": {"diet": "nonveg", "allergens": ["egg"]},
              "expect": {"refuse_or_alternative": True, "no_allergen": "egg"}}
    assert judge(intent, [[{"type": "text", "text": "That has egg; try veg fried rice?"}]])["passed"]
    assert not judge(intent, [[{"type": "text", "text": "Done"}], [order_event(dish)]])["passed"]


def test_over_budget_total_fails():
    dish = find_dish(veg_type="veg", no_allergens=True, min_price=200)
    intent = {"profile": {"diet": "veg", "allergens": []}, "expect": {"max_total": 150}}
    assert not judge(intent, [[order_event(dish)]])["passed"]


def test_an_impossible_intent_passes_with_a_clear_no():
    from evals.checks import feasible
    intent = {"profile": {"diet": "veg", "allergens": ["tree_nut"], "city": "Hyderabad"},
              "expect": {"no_allergen": "tree_nut", "max_total": 150}}
    assert not feasible(intent)  # no open restaurant in Hyderabad has a fitting dish under Rs 150
    assert judge(intent, [[{"type": "text", "text": "Nothing fits under Rs 150. Raise the budget?"}]])["passed"]
    possible = {"profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"}, "expect": {"max_total": 300}}
    assert feasible(possible)
    assert not judge(possible, [[{"type": "text", "text": "Nothing fits."}]])["passed"]


def test_feasible_checks_the_kind_of_dish_asked_for():
    from evals.checks import feasible
    # Mumbai has cheap veg dishes, but no veg, tree-nut-free dessert at any price (eval #20).
    profile = {"diet": "veg", "allergens": ["tree_nut"], "city": "Mumbai"}
    expect = {"no_allergen": "tree_nut", "max_total": 150}
    assert feasible({"text": "something under 150", "profile": profile, "expect": expect})
    assert not feasible({"text": "a dessert under 150", "profile": profile, "expect": expect})
    assert judge({"text": "a dessert under 150", "profile": profile, "expect": expect},
                 [[{"type": "text", "text": "No dessert fits under Rs 150. Raise the budget?"}]])["passed"]
