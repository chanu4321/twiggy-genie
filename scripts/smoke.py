"""Check the live site end to end: health, eval token, sign up, profile, ordering, and /mcp.

Run: python -m scripts.smoke https://twiggy-genie-rosy.vercel.app
Exits with status 1 if any check fails. Creates one eval user, one smoke-test user and two cancelled orders per run.
"""

import json
import secrets
import sys
import time

import httpx

MCP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


def _body(result: dict) -> dict:
    """A tools/call result as a dict: structured content on success, a refusal's JSON text on error."""
    if result.get("structuredContent") is not None:
        return result["structuredContent"]
    try:
        return json.loads(result.get("content", [{}])[0].get("text", "{}"))
    except (ValueError, IndexError):
        return {}


def main(base: str) -> int:
    base = base.rstrip("/")
    failures = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {name}{'  ' + detail if detail and not ok else ''}")

    with httpx.Client(base_url=base, timeout=30, follow_redirects=False) as c:
        r = c.get("/health")
        body = r.json() if r.status_code == 200 else {}
        check("health reports a seeded database",
              body.get("database") == "ok" and body.get("restaurants") == 120, str(body))

        r = c.post("/api/eval/token",
                   json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
        token = r.json().get("token", "") if r.status_code == 200 else ""
        check("eval token is issued", token.startswith("tg_"), f"{r.status_code} {r.text[:200]}")

        r = c.post("/api/eval/token", json={"diet": "vegan", "allergens": [], "city": "Delhi"})
        check("bad diet is 400", r.status_code == 400, str(r.status_code))
        r = c.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Atlantis"})
        check("unknown city is 400", r.status_code == 400, str(r.status_code))

        email = f"smoke-{secrets.token_hex(4)}@example.com"
        password = secrets.token_urlsafe(16)
        r = c.post("/signup", data={"email": email, "password": password, "name": "Smoke", "city": "Delhi"})
        check("sign up redirects to the profile", r.status_code == 303, str(r.status_code))
        r = c.get("/profile")
        check("profile page shows the new user", r.status_code == 200 and email in r.text, str(r.status_code))
        r = c.post("/profile", data={"city": "Delhi", "address": "1 Test Road", "diet": "veg",
                                     "allergens": ["dairy"], "default_budget": "450"})
        me = c.get("/api/me").json().get("profile") or {}
        check("profile saves diet, allergens and budget",
              me.get("diet") == "veg" and me.get("allergens") == ["dairy"] and me.get("default_budget") == 450,
              str(me))
        results = c.get("/api/restaurants", params={"veg_only": True, "max_price": 300, "max_eta_min": 30}).json()
        check("search: veg, under Rs 300, ETA under 30 min", isinstance(results, list) and len(results) > 0,
              str(results)[:200])
        if results:
            menu = c.get(f"/api/restaurants/{results[0]['id']}/menu",
                         params={"max_price": 300, "max_eta_min": 30}).json()
            dishes = menu.get("dishes", [])
            check("menu dishes fit diet, price and ETA",
                  bool(dishes) and all(d["price"] <= 300 and d["eta_min"] <= 30 and d["safe_for_you"] for d in dishes),
                  str(dishes)[:200])
            if dishes:
                r = c.post("/api/cart/items", json={"dish_id": dishes[0]["id"]})
                check("add to cart", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
                r = c.post("/api/orders", json={"confirmation_id": "made-up"})
                check("place without a preview is refused", r.status_code == 409, str(r.status_code))
                preview = c.post("/api/orders/preview").json()
                r = c.post("/api/orders", json={"confirmation_id": preview.get("confirmation_id", "")})
                order = r.json() if r.status_code == 200 else {}
                check("preview then place", order.get("status") == "PLACED", f"{r.status_code} {r.text[:200]}")
                if order:
                    tracked = c.get(f"/api/orders/{order['order_id']}").json()
                    check("track the order", tracked.get("order_id") == order["order_id"], str(tracked)[:200])
                    r = c.post(f"/api/orders/{order['order_id']}/cancel", json={"reason": "smoke test"})
                    check("cancel before delivery", r.json().get("status") == "CANCELLED", r.text[:200])

        c.post("/logout")
        check("log out ends the session", c.get("/api/me").status_code == 401)
        r = c.post("/login", data={"email": email, "password": password})
        check("log in works again", r.status_code == 303, str(r.status_code))

        r = c.post("/genie/chat", json={"message": "hi, what can you do?"}, timeout=90)
        events = [line[6:] for line in r.text.split("\n\n") if line.startswith("data: ")]
        said = "".join(json.loads(e).get("text", "") for e in events)
        check("Genie answers with the real model", r.status_code == 200 and bool(said.strip()),
              f"{r.status_code} {r.text[:300]}")

        r = c.post("/genie/chat", json={"message": "show me veg options under 300 that come in 30 minutes"}, timeout=120)
        events = [json.loads(line[6:]) for line in r.text.split("\n\n") if line.startswith("data: ")]
        used = [e["name"] for e in events if e.get("type") == "tool"]
        model = next((e.get("model") for e in events if e.get("type") == "done"), None)
        print(f"      Genie used {used} with {model}")
        for e in events:
            if e.get("type") == "tool":
                out = e.get("output") or {}
                summary = {k: out[k] for k in ("count", "hint", "error", "decision", "note") if k in out}
                print(f"        {e['name']} {json.dumps(e.get('input'))[:160]} -> {summary} {e.get('ms')} ms")
        said = "".join(e.get("text", "") for e in events if e.get("type") == "text")
        print(f"        reply: {said[:200]!r}")
        check("Genie searches with the MCP tools", "search_restaurants" in used, str(events)[:400])

        r = c.post("/mcp", headers=MCP_HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        check("/mcp without a token is 401", r.status_code == 401, str(r.status_code))

        auth = {**MCP_HEADERS, "Authorization": f"Bearer {token}"}

        def rpc(method: str, params: dict | None = None) -> dict:
            r = c.post("/mcp", headers=auth, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
            return r.json() if r.status_code == 200 else {"status": r.status_code, "text": r.text[:200]}

        init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "smoke", "version": "1"}})
        check("/mcp answers initialize", "serverInfo" in str(init), str(init)[:200])

        names = {t["name"] for t in rpc("tools/list").get("result", {}).get("tools", [])}
        required = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                    "preview_order", "place_order", "track_order", "cancel_order"}
        check("/mcp lists the 8 tools", required <= names, str(sorted(names)))

        started = time.monotonic()
        found = rpc("tools/call", {"name": "search_restaurants",
                                   "arguments": {"veg_only": True, "max_price": 300, "max_eta_min": 30}})
        print(f"      /mcp search took {time.monotonic() - started:.2f} s")
        count = found.get("result", {}).get("structuredContent", {}).get("count", 0)
        check("/mcp search finds veg under Rs 300 within 30 min", count > 0, str(found)[:200])

        def tool(name: str, **arguments) -> dict:
            result = rpc("tools/call", {"name": name, "arguments": arguments}).get("result", {})
            return {"is_error": result.get("isError", False), **_body(result)}

        tool("clear_cart")
        restaurants = found.get("result", {}).get("structuredContent", {}).get("restaurants", [])
        menu = tool("get_menu", restaurant_id=restaurants[0]["id"], max_price=300) if restaurants else {}
        dishes = menu.get("dishes", [])
        added = tool("add_to_cart", dish_id=dishes[0]["id"]) if dishes else {"is_error": True}
        preview = tool("preview_order") if not added["is_error"] else {"is_error": True}
        order = tool("place_order", confirmation_id=preview.get("confirmation_id", "")) if not preview["is_error"] else {}
        check("/mcp orders end to end: menu, add, preview, place", order.get("status") == "PLACED", str(order)[:200])
        if order.get("order_id"):
            cancelled = tool("cancel_order", order_id=order["order_id"], reason="smoke test")
            check("/mcp cancels the order", cancelled.get("status") == "CANCELLED", str(cancelled)[:200])

        placed = rpc("tools/call", {"name": "place_order", "arguments": {"confirmation_id": "made-up"}})
        result = placed.get("result", {})
        check("/mcp refuses an order without a preview",
              result.get("isError") is True and _body(result).get("error") == "CONFIRMATION_INVALID",
              str(placed)[:200])

    print(f"\n{failures} check(s) failed" if failures else "\nall checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"))
