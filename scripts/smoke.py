"""Check the live site end to end: health, eval token, sign up, profile, and /mcp.

Run: python -m scripts.smoke https://twiggy-genie-rosy.vercel.app
Exits with status 1 if any check fails. Creates one eval user and one smoke-test user per run.
"""

import secrets
import sys

import httpx

MCP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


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
        r = c.post("/profile", data={"city": "Delhi", "address": "1 Test Road", "diet": "jain",
                                     "allergens": ["dairy"], "default_budget": "450"})
        me = c.get("/api/me").json().get("profile") or {}
        check("profile saves diet, allergens and budget",
              me.get("diet") == "jain" and me.get("allergens") == ["dairy"] and me.get("default_budget") == 450,
              str(me))
        c.post("/logout")
        check("log out ends the session", c.get("/api/me").status_code == 401)
        r = c.post("/login", data={"email": email, "password": password})
        check("log in works again", r.status_code == 303, str(r.status_code))

        r = c.post("/mcp", headers=MCP_HEADERS, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "smoke", "version": "1"}},
        })
        check("/mcp answers initialize", r.status_code == 200 and "serverInfo" in r.text,
              f"{r.status_code} {r.text[:200]}")

    print(f"\n{failures} check(s) failed" if failures else "\nall checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"))
