# Twiggy Genie

Order food from any AI assistant, over MCP. Twiggy Genie is a small Twiggy commerce backend, the Twiggy MCP server, and Genie, Twiggy's own web agent, which uses the same MCP tools.

Built for AccioJob's India AI Open, Round 2 (AI Engineer, Build). Live at https://twiggy-genie-rosy.vercel.app. How the pieces fit, the data model, the guardrails and the trade-offs are in [ARCHITECTURE.md](ARCHITECTURE.md).

## Stack

- FastAPI, SQLModel, Neon Postgres
- The official MCP Python SDK, stateless Streamable HTTP at `/mcp`
- Deployed on Vercel; tables and seed data are applied by GitHub Actions

## Test logins

A demo account for the web app and Genie at [/genie](https://twiggy-genie-rosy.vercel.app/genie):

- Email: `you+test@example.com`
- Password: `you+test`

Anyone can also sign up at `/signup` in a few seconds. For MCP clients and automated tests, get a fresh token as below.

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

A refusal is a tool error (`isError: true`) whose text is JSON, for example `{"error": "ALLERGEN_CONFLICT", "dish": "D0010", "allergen": "peanut", ...}`, so any client can show and explain it. It carries no structured content, because the output schema describes the success result and clients check structured content against it.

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

MCP Inspector against the live URL (Dec 26):

| The 10 tools | A full order: search, menu, add, preview, place | A refusal: a peanut dish for a peanut-allergic user |
|---|---|---|
| ![MCP Inspector listing the 10 tools](docs/screenshots/1-inspector-tools.png) | ![place_order result for order 151](docs/screenshots/2-inspector-order.png) | ![add_to_cart refused with ALLERGEN_CONFLICT](docs/screenshots/3-inspector-allergen-refusal.png) |

## Genie

Genie is Twiggy's own agent at [/genie](https://twiggy-genie-rosy.vercel.app/genie) (log in first). It calls the same MCP tools as any outside assistant, in-process, and streams its reply, a card for every tool call, the cart and the order status into the chat.

- **Model:** free Nemotron 3.5 Lightning on OpenRouter, switching to Groq's Qwen when OpenRouter rate-limits or fails. Set `OPENROUTER_API_KEY` and `GROQ_API_KEY`; `GENIE_MODEL` and `GENIE_FALLBACK_MODEL` change the model ids.
- **Ask or act:** each turn the model first fills a constraint object (dish, cuisine, mood, diet, allergens, budget, time, spice, quantity, swap). Code decides whether to ask a question or go ahead.
- **The confirmation gate is in code.** The model is not given `place_order`. A preview waits on the server, and it is placed only when the user says yes or taps Confirm, with a second yes above Rs 2,000. Changing the cart drops the waiting preview.
- **Allergens said in the chat** ("no peanuts") are added to every search, menu and add_to_cart call, even if the model forgets.
- **Your usual:** past orders give Genie the restaurant you order from most and what you had there.
- **Live tracking:** after an order, status changes are pushed into the chat over server-sent events.
- **Voice:** in Chrome, Edge or Safari, tap Speak and say the order (Indian English; most Hinglish works). The words become an ordinary message, and Genie reads its answer aloud. Voice adds no shortcut past the confirmation gate, and words heard with low confidence stay in the box for you to check and send.
- **Hinglish, time and weather:** Genie answers in the language you write in, understands "haan ji kar do" as a yes, and uses the meal time and the city's weather (Open-Meteo) for open asks like "something nice".
- **Limits:** `GENIE_DAILY_MESSAGES` (default 60) messages per user per 24 hours, so the free quota lasts.

## Evals

45 intents (the 40 in `data/intents.json` and 5 Hinglish ones in `evals/intents_hinglish.json`) run against the live site through `POST /api/agent/chat`, each with a fresh eval user. Every check is scored in code from `data/dishes.json`: diet, allergens, the budget, a preview before any order, and a question when the request is too vague. No model judges the results.

```bash
python -m evals.run --base-url https://twiggy-genie-rosy.vercel.app          # all 45
python -m evals.run --base-url https://twiggy-genie-rosy.vercel.app --only 30,34
```

The GitHub Actions workflow "Evals" runs the same thing and writes the table to the run summary.

| Run | Intents | Task success | Constraint violations | Avg tool calls | Latency, median / p95 | Cost | What changed after it |
|---|---|---|---|---|---|---|---|
| [1](evals/run1.md) | 40 | 36 / 40 (90%) | 1 (a Rs 272 order for "under 150") | 7.4 | 36.1 s / 113.7 s | Rs 0, 58,455 tokens per intent | Price limit kept in code, top dishes in search, empty-cart question |
| [3](evals/run3.md) | 45 | 38 / 45 (38 of 40 sample) | 0 | 6.4 | 36.8 s / 143.1 s | Rs 0, 54,509 tokens per intent | A diet alone is enough to search; a clear "nothing fits" passes when the dataset has nothing that fits; smaller tool results. The 5 Hinglish intents hit the free model's daily limit. |
| [4](evals/run4.md) | the 7 that failed in run 3 | 7 / 7 | 0 | 8.1 | 35.6 s / 204.9 s | Rs 0, 55,581 tokens per intent | |
| [5](evals/run5.md) | 45 | 44 / 45; #20 passes on the fixed scorer, so 45 / 45 | 0 | 6.7 | 43.7 s / 164.8 s | Rs 0, 48,528 tokens per intent | #20 failed on the eval, not Genie: no dessert fits that profile in Mumbai. `feasible()` now checks the kind of dish asked for |

Cost is Rs 0 because Genie runs on free model tiers; the token count is what a paid model would bill.

Run 2 stopped on a network timeout at intent 5; timeouts now count as a failed intent instead of ending the run.

## Feature status

| Item | Status | Where |
|---|---|---|
| M1 Sign up, log in, profile (address, diet, allergens, budget), data per user | Done | `/signup`, `/profile`, `auth.py` |
| M2 Search with filters and ETA, menus, carts, order lifecycle simulator, closed restaurants refused | Done | `commerce/`, `routes/commerce.py` |
| M3 MCP server: the 8 required tools with typed schemas, per-user bearer auth, no order without a valid preview id | Done | `/mcp`, `mcp_server.py` (also `set_cart_quantity` and `clear_cart`) |
| M4 Genie: multi-turn edits, one clarifying question, preview then wait for yes | Done | `/genie`, `genie/agent.py` |
| M5 Guardrails in code: allergens, diet, Rs 2,000, injected restaurant text | Done | `guardrails.py`, `commerce/`, `tests/test_guardrails.py` |
| M6 Eval script with the five numbers | Done | `evals/`, table above |
| G1 Streaming chat with visible tool calls and a live cart panel | Done | `/genie` |
| G2 "Your usual" from past orders | Done | `genie/memory.py` |
| G3 Order status pushed into the chat | Done | `/genie/track/{order_id}` (server-sent events) |
| Bonus: Hinglish ordering | Done | 5 Hinglish eval intents |
| Bonus: time-of-day and weather suggestions | Done | `genie/context.py` |
| Bonus: voice ordering, speech in and out | Done | Chrome, Web Speech API |
| Bonus: group orders from a shared link | Not built | Tables exist (`models/group.py`); no routes or UI |

## How I used AI

I built Twiggy Genie with Claude (Claude Code), which the contest rules allow. Claude wrote most of the code, the tests and these docs, and every commit carries a Claude co-author line. I chose the stack and the design, read every line before submitting, and did a read-through with a quiz after each part of the build.

**Where AI helped, and why**
- Code and tests: the commerce service, the MCP server, Genie and 149 tests. Five days was too short to write them all by hand.
- The dataset: it read all 120 restaurant descriptions and found the 8 with prompt injections, and the gaps I made decisions on (see [DATASET_NOTES.md](DATASET_NOTES.md)).
- Debugging: finding the cause behind each eval failure and each bug from my own phone test.

**What I decided**
- Python and FastAPI (my stack), Neon and Vercel, and free models with a fallback.
- Guardrails in code, not in the prompt: the model is never given place_order, and a price limit only goes up on the user's own words.
- Two extra cart tools next to the 8 required ones, and refusals as tool errors the model can read.
- Evals scored in code from the dataset, never by a model.

**What AI got wrong, and how it was caught**
- It started a Next.js build before checking my stack. I stopped it and had the plan redone in FastAPI.
- In eval run 1, Genie raised its own budget and ordered Rs 272 for "under 150". The price limit now lives in code.
- My phone test showed the chat stream dropping on mobile while the model was thinking, and "healthy breakfast" listing street food because of two search bugs. Both were fixed and rerun.

**How the work was checked**
- Tests run in GitHub Actions against a real Postgres, a live check runs against the deployed site, and four eval runs went against the live site.

## Run locally

```bash
pip install -r requirements-dev.txt
cp .env.example .env                      # then fill in the values
export DATABASE_URL=postgresql://...      # any Postgres
python -m scripts.setup_db                # create tables
python -m scripts.seed                    # load restaurants and dishes
uvicorn main:app --reload
```

Tests need a Postgres database too: set `TEST_DATABASE_URL` and run `pytest`. `tests/test_mcp.py` calls the tools through the MCP SDK's own client, the way the graders do.

Check a deployment end to end: `python -m scripts.smoke <base URL>`.

See [DATASET_NOTES.md](DATASET_NOTES.md) for what the dataset holds and the decisions taken from it.
