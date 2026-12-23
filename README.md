# Twiggy Genie

Order food from any AI assistant, over MCP. Twiggy Genie is a small Twiggy commerce backend, the Twiggy MCP server, and Genie, Twiggy's own web agent, which uses the same MCP tools.

Built for AccioJob's India AI Open, Round 2 (AI Engineer, Build). Work in progress: this README grows with each day of the build.

## Stack

- FastAPI, SQLModel, Neon Postgres
- The official MCP Python SDK, stateless Streamable HTTP at `/mcp`
- Deployed on Vercel; tables and seed data are applied by GitHub Actions

## Get a test token

```bash
curl -X POST https://twiggy-genie-rosy.vercel.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

It creates a fresh user with that profile and returns `{"token": "..."}`. Use it as the bearer token for `/mcp`:

```
Authorization: Bearer <token>
```

Logged-in users can also create and revoke tokens on their profile page.

## MCP server

Endpoint: `https://twiggy-genie-rosy.vercel.app/mcp` (Streamable HTTP, stateless, JSON responses). Every request needs `Authorization: Bearer <token>`; a missing, unknown or revoked token gets 401 before any tool runs.

| Tool | Input | What the server enforces |
|---|---|---|
| `search_restaurants` | query, cuisine, veg_only, max_price, min_rating, max_eta_min, min_spice, max_spice, exclude_allergens, include_closed, limit | Only the user's city; dishes that clash with the profile never count as matches |
| `get_menu` | restaurant_id, filters, show_unsafe | Unsafe dishes hidden or marked `safe_for_you: false`; injected descriptions never returned |
| `add_to_cart` | dish_id, quantity, notes, avoid_allergens | Refuses allergen and diet clashes, closed restaurants, a second restaurant |
| `view_cart` | none | Warnings: over budget, above Rs 2,000, other city |
| `set_cart_quantity` | dish_id, quantity (0 removes) | Same checks as the cart |
| `clear_cart` | none | |
| `preview_order` | none | Re-checks every line; returns a `confirmation_id` bound to a hash of the cart, valid 5 minutes, once |
| `place_order` | confirmation_id, high_value_ack | Needs a valid, unexpired, unused id whose hash matches the cart now; above Rs 2,000 also needs `high_value_ack` |
| `track_order` | order_id | Own orders only |
| `cancel_order` | order_id, reason | Only before OUT_FOR_DELIVERY; own orders only |

A refusal is a tool error with structured content, for example `{"error": "ALLERGEN_CONFLICT", "dish": "D0042", "allergen": "peanut", ...}`, so any client can explain it.

List the tools with curl:

```bash
curl -X POST https://twiggy-genie-rosy.vercel.app/mcp \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'
```

Cursor (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "https://twiggy-genie-rosy.vercel.app/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

MCP Inspector: `npx @modelcontextprotocol/inspector`, transport "Streamable HTTP", the URL above, and the bearer token under Authentication.

## Genie

Genie is Twiggy's own agent at [/genie](https://twiggy-genie-rosy.vercel.app/genie) (log in first). It calls the same MCP tools as any outside assistant, in-process, and streams its reply, a card for every tool call, the cart and the order status into the chat.

- **Model:** free Nemotron 3.5 Lightning on OpenRouter, switching to Groq's Qwen when OpenRouter rate-limits or fails. Set `OPENROUTER_API_KEY` and `GROQ_API_KEY`; `GENIE_MODEL` and `GENIE_FALLBACK_MODEL` change the model ids.
- **Ask or act:** each turn the model first fills a constraint object (dish, cuisine, mood, allergens, budget, time, spice, quantity, swap). Code decides whether to ask a question or go ahead.
- **The confirmation gate is in code.** The model is not given `place_order`. A preview waits on the server, and it is placed only when the user says yes or taps Confirm, with a second yes above Rs 2,000. Changing the cart drops the waiting preview.
- **Allergens said in the chat** ("no peanuts") are added to every search, menu and add_to_cart call, even if the model forgets.
- **Your usual:** past orders give Genie the restaurant you order from most and what you had there.
- **Live tracking:** after an order, status changes are pushed into the chat over server-sent events.
- **Limits:** `GENIE_DAILY_MESSAGES` (default 60) messages per user per 24 hours, so the free quota lasts.

## Run locally

```bash
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://...      # any Postgres
python -m scripts.setup_db                # create tables
python -m scripts.seed                    # load restaurants and dishes
uvicorn main:app --reload
```

Tests need a Postgres database too: set `TEST_DATABASE_URL` and run `pytest`. `tests/test_mcp.py` calls the tools through the MCP SDK's own client, the way the graders do.

Check a deployment end to end: `python -m scripts.smoke <base URL>`.

See [DATASET_NOTES.md](DATASET_NOTES.md) for what the dataset holds and the decisions taken from it.
