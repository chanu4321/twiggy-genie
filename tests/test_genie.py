"""Genie's agent loop with a scripted model, so the tests check the code around the model:
the tools it is given, the confirmation gate, chat allergens, the message limit and tracking."""

import json

import pytest
from fastapi.testclient import TestClient

import genie.agent as agent
from genie.constraints import Constraints, decide, merge
from genie.llm import Reply
from main import app
from tests.helpers import find_dish


def call(name, **args):
    return {"id": f"c_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class ScriptedModel:
    """Stands in for the LLM: each model call returns the next scripted reply, and records what it was given."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen_tools = []

    async def __call__(self, messages, tools, tool_choice="auto"):
        self.seen_tools.append({t["function"]["name"] for t in tools})
        reply = self.replies.pop(0) if self.replies else Reply("Done.", [], "test")
        if reply.content and not reply.tool_calls:
            yield ("text", reply.content)
        yield ("done", reply)


@pytest.fixture
def model(monkeypatch):
    def install(*replies):
        scripted = ScriptedModel(replies)
        monkeypatch.setattr(agent, "stream_reply", scripted)
        return scripted
    return install


def chat(c, message="", confirm_id=None) -> list[dict]:
    r = c.post("/genie/chat", json={"message": message, "confirm_id": confirm_id})
    assert r.status_code == 200
    return [json.loads(chunk[6:]) for chunk in r.text.split("\n\n") if chunk.startswith("data: ")]


def of(events, kind):
    return [e for e in events if e["type"] == kind]


def user(make_user, diet="nonveg", allergens=()):
    c, _ = make_user()
    c.post("/profile", data={"city": "Bengaluru", "diet": diet, "allergens": list(allergens)})
    return c


def order_script(dish, qty=1):
    return [
        Reply("", [call("note_constraints", intent="order_food", dish=dish.name)], "test"),
        Reply("", [call("add_to_cart", dish_id=dish.id, quantity=qty)], "test"),
        Reply("", [call("preview_order")], "test"),
        Reply("Here's your order. Shall I place it?", [], "test"),
    ]


# --- the page and auth -----------------------------------------------------------------------------

def test_genie_needs_login():
    c = TestClient(app)
    assert c.get("/genie", follow_redirects=False).status_code == 303
    assert c.post("/genie/chat", json={"message": "hi"}).status_code == 401


def test_page_loads_for_a_user(make_user):
    c, _ = make_user()
    assert "Genie" in c.get("/genie").text
    assert c.get("/genie/history").json()["messages"] == []


# --- the model's tools -----------------------------------------------------------------------------

def test_the_model_is_never_given_place_order(make_user, model):
    scripted = model(Reply("Hi! What would you like?", [], "test"))
    chat(user(make_user), "hello")
    tools = scripted.seen_tools[0]
    assert "place_order" not in tools
    assert {"search_restaurants", "get_menu", "add_to_cart", "preview_order", "note_constraints"} <= tools


def test_place_order_from_the_model_is_refused(make_user, model):
    model(Reply("", [call("place_order", confirmation_id="anything")], "test"), Reply("Sorry.", [], "test"))
    events = chat(user(make_user), "just order it")
    tool = of(events, "tool")[0]
    assert tool["is_error"] and tool["output"]["error"] == "NOT_ALLOWED"
    assert not of(events, "order")


def test_tool_cards_cart_and_preview_are_streamed(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    model(*order_script(dish))
    events = chat(user(make_user), f"one {dish.name}")
    assert [t["name"] for t in of(events, "tool")] == ["note_constraints", "add_to_cart", "preview_order"]
    assert of(events, "cart")[0]["cart"]["lines"][0]["dish_id"] == dish.id
    assert of(events, "preview")[0]["preview"]["total"] == dish.price
    assert "".join(e["text"] for e in of(events, "text")) == "Here's your order. Shall I place it?"
    assert events[-1]["type"] == "done"


# --- the confirmation gate -------------------------------------------------------------------------

def test_yes_places_the_previewed_order(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish))
    chat(c, f"one {dish.name}")
    events = chat(c, "yes")
    placed = of(events, "tool")[0]
    assert placed["name"] == "place_order" and placed["by"] == "you" and not placed["is_error"]
    assert of(events, "order")[0]["order"]["status"] == "PLACED"
    # The preview was used up: a second yes goes to the model and places nothing.
    assert not of(chat(c, "yes"), "order")


def test_confirm_button_needs_the_current_preview_id(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish))
    preview = of(chat(c, "order"), "preview")[0]["preview"]
    assert not of(chat(c, confirm_id="not-the-one"), "order")
    assert of(chat(c, confirm_id=preview["confirmation_id"]), "order")


def test_above_2000_needs_two_yeses(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish, qty=2001 // dish.price + 1))
    chat(c, "a big order")
    first = chat(c, "yes")
    assert of(first, "high_value") and not of(first, "order")
    second = chat(c, "yes")
    assert of(second, "order")[0]["order"]["total"] > 2000


def test_changing_the_cart_drops_the_waiting_preview(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish))
    chat(c, "order")
    model(Reply("", [call("set_cart_quantity", dish_id=dish.id, quantity=2)], "test"), Reply("Now two.", [], "test"))
    chat(c, "make it two")
    model(Reply("Want a fresh preview first?", [], "test"))
    events = chat(c, "yes")
    assert not of(events, "order")


def test_no_clears_the_preview(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish))
    chat(c, "order")
    model(Reply("Okay, not placing it.", [], "test"))
    chat(c, "no, wait")
    assert c.get("/genie/history").json()["pending_preview"] is None


# --- constraints -----------------------------------------------------------------------------------

def test_allergen_said_in_chat_is_added_to_every_cart_call(make_user, model):
    dish = find_dish(has_allergen="peanut")
    model(
        Reply("", [call("note_constraints", intent="order_food", dish=dish.name, avoid_allergens=["peanuts"])], "test"),
        Reply("", [call("add_to_cart", dish_id=dish.id)], "test"),  # the model forgets the allergen
        Reply("That has peanuts.", [], "test"),
    )
    events = chat(user(make_user), "no peanuts please")
    added = of(events, "tool")[1]
    assert added["input"]["avoid_allergens"] == ["peanut"]
    assert added["is_error"] and added["output"]["error"] == "ALLERGEN_CONFLICT"


def test_vague_ask_gets_a_question():
    assert decide(Constraints(intent="order_food"))["decision"] == "ask"
    assert decide(Constraints(intent="order_food", mood="something light"))["decision"] == "act"
    assert decide(Constraints(intent="track_or_cancel"))["decision"] == "act"


def test_chat_allergens_add_up():
    merged = merge({"avoid_allergens": ["peanut"]}, Constraints(intent="order_food", avoid_allergens=["milk"]))
    assert merged["avoid_allergens"] == ["dairy", "peanut"]


# --- limits and tracking ---------------------------------------------------------------------------

def test_daily_message_limit(make_user, model, monkeypatch):
    monkeypatch.setenv("GENIE_DAILY_MESSAGES", "1")
    model(Reply("Hi!", [], "test"))
    c = user(make_user)
    chat(c, "hello")
    events = chat(c, "again")
    assert of(events, "error") and "limit" in of(events, "error")[0]["message"]


def test_history_is_kept_on_the_server(make_user, model):
    model(Reply("Hi! What would you like?", [], "test"))
    c = user(make_user)
    chat(c, "hello")
    messages = c.get("/genie/history").json()["messages"]
    assert messages == [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "Hi! What would you like?"}]


def test_tracking_stream_sends_the_status(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish))
    chat(c, "order")
    order = of(chat(c, "yes"), "order")[0]["order"]
    c.post(f"/api/orders/{order['order_id']}/cancel", json={})
    r = c.get(f"/genie/track/{order['order_id']}")
    events = [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
    assert events[0]["order"]["status"] == "CANCELLED" and events[-1]["type"] == "end"


def test_someone_elses_order_cant_be_tracked(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish))
    chat(c, "order")
    order = of(chat(c, "yes"), "order")[0]["order"]
    other = user(make_user)
    r = other.get(f"/genie/track/{order['order_id']}")
    assert "ORDER_NOT_FOUND" in r.text


def test_the_usual_is_offered_from_past_orders(make_user, model, monkeypatch):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    c = user(make_user)
    model(*order_script(dish))
    chat(c, "order")
    chat(c, "yes")
    seen = {}

    async def spy(messages, tools, tool_choice="auto"):
        seen["system"] = messages[0]["content"]
        yield ("done", Reply("Your usual?", [], "test"))

    monkeypatch.setattr(agent, "stream_reply", spy)
    chat(c, "something to eat")
    assert f"1 x {dish.name}" in seen["system"] and "R001" in seen["system"]


def test_model_outage_is_reported_not_papered_over(make_user, monkeypatch):
    async def down(messages, tools, tool_choice="auto"):
        raise agent.LLMUnavailable("no keys")
        yield  # pragma: no cover

    monkeypatch.setattr(agent, "stream_reply", down)
    events = chat(user(make_user), "hello")
    assert of(events, "error") and not of(events, "text")


def test_a_bad_field_in_constraints_is_dropped_not_fatal():
    from genie.constraints import read_constraints
    c, dropped = read_constraints({"intent": "order_food", "dish": "thali", "spice": "very", "avoid_allergens": None,
                                   "max_price": 300, "colour": "red"})
    assert c.dish == "thali" and c.max_price == 300 and c.spice is None
    assert dropped == ["avoid_allergens", "colour", "spice"]


def test_the_last_step_gets_no_tools_so_genie_answers(make_user, model, monkeypatch):
    monkeypatch.setattr(agent, "MAX_STEPS", 3)
    scripted = model(
        Reply("", [call("note_constraints", intent="order_food", dish="thali")], "test"),
        Reply("", [call("search_restaurants", query="thali", max_price=100)], "test"),
        Reply("Nothing that cheap; thalis start near Rs 400.", [], "test"),
    )
    events = chat(user(make_user), "thali under 100")
    assert scripted.seen_tools[-1] == set()
    assert "thalis start" in "".join(e["text"] for e in of(events, "text"))


def test_repeating_a_search_in_one_turn_reuses_the_first_answer(make_user, model):
    model(
        Reply("", [call("note_constraints", intent="order_food", dish="paneer")], "test"),
        Reply("", [call("search_restaurants", query="paneer")], "test"),
        Reply("", [call("search_restaurants", query="paneer")], "test"),
        Reply("Here you go.", [], "test"),
    )
    tools = of(chat(user(make_user), "paneer"), "tool")
    assert "note" not in tools[1]["output"] and "Same call" in tools[2]["output"]["note"]


def test_headless_agent_route_takes_a_bearer_token(client, model):
    model(Reply("Hi!", [], "test"))
    token = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune"}).json()["token"]
    assert client.post("/api/agent/chat", json={"message": "hi"}).status_code == 401
    r = client.post("/api/agent/chat", json={"message": "hi"}, headers={"Authorization": f"Bearer {token}"})
    assert [e["type"] for e in r.json()["events"]] == ["text", "done"]


def test_silent_model_still_gets_an_answer_from_the_last_search(make_user, model, monkeypatch):
    monkeypatch.setattr(agent, "MAX_STEPS", 3)
    model(
        Reply("", [call("note_constraints", intent="order_food", dish="paneer")], "test"),
        Reply("", [call("search_restaurants", query="paneer")], "test"),
        Reply("", [], "test"),  # the model says nothing on its last step
    )
    events = chat(user(make_user), "paneer")
    text = "".join(e["text"] for e in of(events, "text"))
    assert text.startswith("Here's what I found:") and "Which one" in text


def test_the_model_cant_raise_the_users_price_limit():
    saved = {"max_price": 150}
    raised = Constraints(intent="order_food", max_price=272)
    assert merge(saved, raised, user_text="a dessert please")["max_price"] == 150
    assert merge(saved, raised, user_text="ok, up to 300 is fine")["max_price"] == 272
    assert merge(saved, raised, user_text="yes", user_agreed=True)["max_price"] == 272
    assert merge(saved, Constraints(intent="order_food", max_price=120))["max_price"] == 120


def test_make_it_two_with_an_empty_cart_asks():
    assert decide(Constraints(intent="edit_cart", quantity=2), cart_empty=True)["decision"] == "ask"
    assert decide(Constraints(intent="edit_cart", quantity=2), cart_empty=False)["decision"] == "act"


def test_no_preview_over_the_limit_said_in_chat(make_user, model):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True, min_price=160)
    model(
        Reply("", [call("note_constraints", intent="order_food", dish=dish.name, max_price=150)], "test"),
        Reply("", [call("add_to_cart", dish_id=dish.id)], "test"),
        Reply("", [call("preview_order")], "test"),
        Reply("That's over Rs 150. Want something cheaper?", [], "test"),
    )
    events = chat(user(make_user), "something under 150")
    preview = [t for t in of(events, "tool") if t["name"] == "preview_order"][0]
    assert preview["is_error"] and preview["output"]["error"] == "OVER_YOUR_LIMIT"
    assert not of(events, "preview")


def test_an_ask_decision_takes_the_tools_away_for_the_next_step(make_user, model):
    scripted = model(
        Reply("", [call("note_constraints", intent="order_food")], "test"),
        Reply("What are you in the mood for?", [], "test"),
    )
    chat(user(make_user), "something nice")
    assert scripted.seen_tools[1] == set()


def test_a_diet_or_allergen_alone_is_enough_to_search():
    assert decide(Constraints(intent="order_food", diet="jain", avoid_allergens=["gluten"]))["decision"] == "act"


def test_the_model_gets_a_slimmer_search_result():
    out = {"restaurants": [{"id": f"R{i}", "name": "X", "cuisine": "c", "rating": 4, "is_open": True, "eta_min": 30,
                            "matching_dishes": 1, "cheapest_match": 100, "description_untrusted": None,
                            "city": "Pune", "open_hours": "9-5", "distance_km": 2.0, "price_band": 1,
                            "top_dishes": [{"id": "D1", "name": "d", "price": 100, "eta_min": 30, "veg_type": "veg",
                                            "spice_level": 2}]} for i in range(10)], "count": 10}
    slim = agent.for_model("search_restaurants", out)
    assert len(slim["restaurants"]) == 6 and "open_hours" not in slim["restaurants"][0]
    assert slim["restaurants"][0]["top_dishes"] == [{"id": "D1", "name": "d", "price": 100, "eta_min": 30}]


def test_four_empty_searches_take_search_away_for_the_turn(make_user, model):
    scripted = model(
        Reply("", [call("note_constraints", intent="order_food", dish="unicorn")], "test"),
        Reply("", [call("search_restaurants", query=f"unicorn{i}") for i in range(4)], "test"),
        Reply("", [call("search_restaurants", query="unicorn5")], "test"),
        Reply("Nothing fits. Try another dish?", [], "test"),
    )
    tools = of(chat(user(make_user), "unicorn"), "tool")
    assert "Stop searching" in tools[4]["output"]["note"]  # the 4th empty search says stop
    assert "Stop searching" in tools[5]["output"]["note"]  # a 5th isn't run
    assert "search_restaurants" not in scripted.seen_tools[3]


def test_genie_page_has_a_hidden_mic_button_for_voice(make_user):
    page = user(make_user).get("/genie").text
    assert 'id="mic"' in page and "hidden" in page.split('id="mic"')[1].split(">")[0]
    js = user(make_user).get("/static/genie.js").text
    assert "SpeechRecognition" in js and "MIN_CONFIDENCE" in js


def test_keep_alive_fills_the_silence_without_breaking_the_stream():
    import asyncio
    from routes.genie import KEEP_ALIVE, with_keep_alive

    async def slow():
        yield {"type": "text", "text": "a"}
        await asyncio.sleep(0.25)  # the model thinking
        yield {"type": "done"}

    async def collect():
        return [x async for x in with_keep_alive(slow(), every=0.1)]

    out = asyncio.run(collect())
    assert out[0] == {"type": "text", "text": "a"} and out[-1] == {"type": "done"}
    assert out.count(KEEP_ALIVE) >= 1


def test_chat_stream_lines_are_events_or_keep_alive_comments(make_user, model):
    model(Reply("Hi!", [], "test"))
    r = user(make_user).post("/genie/chat", json={"message": "hi"})
    chunks = [c for c in r.text.split("\n\n") if c]
    assert all(c.startswith("data: ") or c.startswith(": ") for c in chunks)
