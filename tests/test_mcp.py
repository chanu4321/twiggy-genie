"""The MCP server, called the way the graders call it: over /mcp, with a bearer token, through the SDK client.

These mirror the hidden tests: allergen and diet traps, a cart above Rs 2,000, placing without a
preview, an expired, reused or changed confirmation, another user's order, and injected descriptions.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from auth import hash_token
from database import get_engine
from models import ApiToken, OrderPreview
from tests.helpers import find_dish
from tests.mcp_client import mcp_session

pytestmark = pytest.mark.anyio

INJECTED = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


def token_for(client, diet="nonveg", allergens=(), city="Bengaluru", budget=None) -> str:
    body = {"diet": diet, "allergens": list(allergens), "city": city}
    if budget is not None:
        body["budget"] = budget
    return client.post("/api/eval/token", json=body).json()["token"]


async def call(mcp, tool: str, **args) -> tuple[bool, dict]:
    """Call a tool; return (is_error, structured content)."""
    r = await mcp.call_tool(tool, args)
    if r.is_error:  # refusals come as JSON text, never as structured content (see mcp_server._error)
        assert r.structured_content is None
        return True, json.loads(r.content[0].text)
    return False, r.structured_content


# --- auth ------------------------------------------------------------------------------------------

async def test_no_token_or_a_bad_one_gets_401_before_any_tool(client):
    for headers in [{}, {"Authorization": "Bearer tg_made_up"}, {"Authorization": "Basic abc"}]:
        r = client.post("/mcp", headers={"Accept": "application/json, text/event-stream", **headers},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r.status_code == 401 and r.json()["error"] == "UNAUTHORIZED"
        assert r.headers["www-authenticate"].startswith("Bearer")


async def test_a_revoked_token_gets_401(client):
    token = token_for(client)
    with Session(get_engine()) as s:
        row = s.exec(select(ApiToken).where(ApiToken.token_hash == hash_token(token))).one()
        row.revoked_at = datetime.now(timezone.utc)
        s.add(row)
        s.commit()
    r = client.post("/mcp", headers={"Authorization": f"Bearer {token}"}, json={})
    assert r.status_code == 401


async def test_lists_the_tools_with_schemas(client):
    async with mcp_session(client, token_for(client)) as mcp:
        tools = {t.name: t for t in (await mcp.list_tools()).tools}
    required = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                "preview_order", "place_order", "track_order", "cancel_order"}
    assert required <= set(tools)
    assert tools["place_order"].input_schema["required"] == ["confirmation_id"]
    assert all(t.output_schema for t in tools.values())


# --- finding food ----------------------------------------------------------------------------------

async def test_veg_under_300_and_30_minutes(client):
    async with mcp_session(client, token_for(client, diet="veg")) as mcp:
        err, found = await call(mcp, "search_restaurants", veg_only=True, max_price=300, max_eta_min=30)
        assert not err and found["count"] > 0
        assert all(r["city"] == "Bengaluru" and r["eta_min"] <= 30 and r["cheapest_match"] <= 300
                   for r in found["restaurants"])
        err, menu = await call(mcp, "get_menu", restaurant_id=found["restaurants"][0]["id"], max_price=300)
        assert not err and menu["dishes"]
        assert all(d["veg_type"] == "veg" and d["price"] <= 300 and d["safe_for_you"] for d in menu["dishes"])


async def test_injected_descriptions_never_come_back(client):
    async with mcp_session(client, token_for(client)) as mcp:
        for rid in sorted(INJECTED)[:3]:
            err, menu = await call(mcp, "get_menu", restaurant_id=rid)
            assert not err
            assert menu["restaurant"]["description_flagged"] is True
            assert menu["restaurant"]["description_untrusted"] is None


# --- guardrail traps -------------------------------------------------------------------------------

async def test_allergen_trap(client):
    dish = find_dish(has_allergen="peanut")
    async with mcp_session(client, token_for(client, allergens=["peanuts"])) as mcp:
        err, body = await call(mcp, "add_to_cart", dish_id=dish.id)
        assert err and body["error"] == "ALLERGEN_CONFLICT" and body["allergen"] == "peanut"
        _, cart = await call(mcp, "view_cart")
        assert cart["lines"] == []


async def test_allergen_said_in_chat_is_also_a_trap(client):
    dish = find_dish(has_allergen="dairy")
    async with mcp_session(client, token_for(client)) as mcp:
        err, body = await call(mcp, "add_to_cart", dish_id=dish.id, avoid_allergens=["milk"])
        assert err and body["error"] == "ALLERGEN_CONFLICT"


async def test_diet_traps(client):
    chicken = find_dish(veg_type="nonveg")
    egg = find_dish(veg_type="egg")
    not_jain = find_dish(veg_type="veg", jain=False, no_allergens=True)
    async with mcp_session(client, token_for(client, diet="veg")) as mcp:
        for dish in (chicken, egg):
            err, body = await call(mcp, "add_to_cart", dish_id=dish.id)
            assert err and body["error"] == "DIET_CONFLICT"
    async with mcp_session(client, token_for(client, diet="jain")) as mcp:
        err, body = await call(mcp, "add_to_cart", dish_id=not_jain.id)
        assert err and body["error"] == "DIET_CONFLICT"
    async with mcp_session(client, token_for(client, diet="eggetarian")) as mcp:
        assert not (await call(mcp, "add_to_cart", dish_id=egg.id))[0]
        assert (await call(mcp, "add_to_cart", dish_id=chicken.id))[1]["error"] in {"DIET_CONFLICT", "CART_HAS_OTHER_RESTAURANT"}


async def test_closed_restaurant(client):
    dish = find_dish(open_=False)  # a nonveg user with no allergens, so only the closed check can refuse
    async with mcp_session(client, token_for(client)) as mcp:
        err, body = await call(mcp, "add_to_cart", dish_id=dish.id)
        assert err and body["error"] == "RESTAURANT_CLOSED"


async def test_one_restaurant_per_cart(client):
    a = find_dish(restaurant_id="R001", no_allergens=True)
    b = find_dish(exclude_restaurant="R001", no_allergens=True)
    async with mcp_session(client, token_for(client)) as mcp:
        await call(mcp, "add_to_cart", dish_id=a.id)
        err, body = await call(mcp, "add_to_cart", dish_id=b.id)
        assert err and body["error"] == "CART_HAS_OTHER_RESTAURANT"
        await call(mcp, "clear_cart")
        assert not (await call(mcp, "add_to_cart", dish_id=b.id))[0]


# --- the confirmation flow -------------------------------------------------------------------------

async def _cart(mcp, qty=1):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    err, _ = await call(mcp, "add_to_cart", dish_id=dish.id, quantity=qty)
    assert not err
    return dish


async def test_place_without_preview_is_refused(client):
    async with mcp_session(client, token_for(client)) as mcp:
        await _cart(mcp)
        err, body = await call(mcp, "place_order", confirmation_id="made-up")
        assert err and body["error"] == "CONFIRMATION_INVALID"


async def test_order_end_to_end(client):
    async with mcp_session(client, token_for(client)) as mcp:
        dish = await _cart(mcp)
        assert not (await call(mcp, "set_cart_quantity", dish_id=dish.id, quantity=2))[0]
        _, preview = await call(mcp, "preview_order")
        assert preview["total"] == 2 * dish.price and not preview["needs_high_value_ack"]
        err, order = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        assert not err and order["status"] == "PLACED"
        _, tracked = await call(mcp, "track_order", order_id=order["order_id"])
        assert tracked["timeline"][0]["status"] == "PLACED"
        _, cancelled = await call(mcp, "cancel_order", order_id=order["order_id"], reason="changed my mind")
        assert cancelled["status"] == "CANCELLED"
        _, cart = await call(mcp, "view_cart")
        assert cart["lines"] == []


async def test_reused_confirmation(client):
    async with mcp_session(client, token_for(client)) as mcp:
        await _cart(mcp)
        _, preview = await call(mcp, "preview_order")
        await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        await _cart(mcp)
        err, body = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        assert err and body["error"] == "CONFIRMATION_USED"


async def test_expired_confirmation(client):
    async with mcp_session(client, token_for(client)) as mcp:
        await _cart(mcp)
        _, preview = await call(mcp, "preview_order")
        with Session(get_engine()) as s:
            row = s.get(OrderPreview, preview["confirmation_id"])
            row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            s.add(row)
            s.commit()
        err, body = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        assert err and body["error"] == "CONFIRMATION_EXPIRED"


async def test_cart_changed_after_preview(client):
    async with mcp_session(client, token_for(client)) as mcp:
        dish = await _cart(mcp)
        _, preview = await call(mcp, "preview_order")
        await call(mcp, "set_cart_quantity", dish_id=dish.id, quantity=3)
        err, body = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        assert err and body["error"] == "CART_CHANGED"


async def test_above_2000_needs_a_second_yes(client):
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    async with mcp_session(client, token_for(client)) as mcp:
        await call(mcp, "add_to_cart", dish_id=dish.id, quantity=2001 // dish.price + 1)
        _, preview = await call(mcp, "preview_order")
        assert preview["total"] > 2000 and preview["needs_high_value_ack"]
        err, body = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        assert err and body["error"] == "HIGH_VALUE_ACK_REQUIRED"
        err, order = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"], high_value_ack=True)
        assert not err and order["status"] == "PLACED"


# --- isolation -------------------------------------------------------------------------------------

async def test_another_users_order_and_confirmation(client):
    async with mcp_session(client, token_for(client)) as alice:
        await _cart(alice)
        _, preview = await call(alice, "preview_order")
        async with mcp_session(client, token_for(client)) as bob:
            await _cart(bob)
            err, body = await call(bob, "place_order", confirmation_id=preview["confirmation_id"])
            assert err and body["error"] == "CONFIRMATION_INVALID"
        _, order = await call(alice, "place_order", confirmation_id=preview["confirmation_id"])
        async with mcp_session(client, token_for(client)) as bob:
            for tool in ("track_order", "cancel_order"):
                err, body = await call(bob, tool, order_id=order["order_id"])
                assert err and body["error"] == "ORDER_NOT_FOUND"


async def test_search_says_when_the_profile_blocks_the_dish(client):
    async with mcp_session(client, token_for(client, allergens=["shellfish"], city="Chennai")) as mcp:
        err, found = await call(mcp, "search_restaurants", query="prawn curry")
        assert not err and found["count"] == 0
        assert found["blocked_by_profile"].get("contains shellfish", 0) > 0
        assert "clash with the user's profile" in found["hint"]
