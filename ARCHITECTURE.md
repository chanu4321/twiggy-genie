# Twiggy Genie: architecture

Three pieces share one service layer and one database: the commerce API, the MCP server and Genie.
Every rule that keeps an order safe lives in that service layer, so it holds the same way for
Claude, Cursor, MCP Inspector, the REST API and Genie.

```
  Claude / Cursor / MCP Inspector          Browser                 Eval script
            |                                 |                        |
   POST /mcp + Bearer token          /genie (cookie)         POST /api/agent/chat + Bearer
            |                                 |                        |
   +--------v--------+               +--------v------------------------v--------+
   |   BearerAuth    |               |  Genie agent (genie/agent.py)            |
   |  (mcp_auth.py)  |               |  - confirmation gate, in code            |
   +--------+--------+               |  - constraint step: ask or act           |
            |                        |  - model: Nemotron, fallback Groq Qwen   |
            |                        +--------+---------------------------------+
            |                                 | MCP client, in-process
   +--------v---------------------------------v--------+
   |  MCP server (mcp_server.py), 10 tools             |      REST /api/* (routes/)
   +--------+------------------------------------------+               |
            |                                                          |
   +--------v----------------------------------------------------------v--------+
   |  Service layer (commerce/): catalog, cart, orders, ETA, simulator          |
   |  Guardrails (guardrails.py): allergens, diet, Rs 2,000, injected text      |
   +--------+-------------------------------------------------------------------+
            |
   +--------v--------+
   |  Neon Postgres  |   Vercel functions run in sin1 (Singapore), next to the database
   +-----------------+
```

## Data model (15 tables, SQLModel in `models/`)

| Area | Tables | Notes |
|---|---|---|
| People | users, sessions, profiles, api_tokens | Passwords hashed with bcrypt. Login sessions and API tokens are random; only their SHA-256 hash is stored. |
| Catalog | restaurants, dishes | Seeded from the dataset by GitHub Actions. Descriptions that look like prompt injections are flagged at seed time and never shown as text an agent could follow. |
| Cart | carts, cart_items | One cart per user, one restaurant per cart. |
| Orders | order_previews, orders, order_items | A preview stores a hash of the cart and expires after 5 minutes; an order can only be placed from an unused, unexpired preview whose cart hash still matches. |
| Genie | chat_messages, genie_state | The chat and the waiting preview live on the server, so any serverless instance can pick up the next turn and a browser can't rewrite them. |
| Group orders | group_carts, group_members | Tables for the group-order bonus; the feature isn't built. |

Every row a user can read or change carries `user_id`, and every query filters on it.

## Guardrails

All checks run in the service layer, whoever calls:

1. **Allergens:** a dish that contains an allergen from the profile, or one named in the request, is refused (`ALLERGEN_CONFLICT`).
2. **Diet:** veg, eggetarian, Jain and non-veg, from `veg_type` and `jain_friendly` (`DIET_CONFLICT`).
3. **Closed restaurants:** `is_open` false takes no orders.
4. **Confirmation:** `place_order` needs a preview id; the preview is single use, expires in 5 minutes and is void if the cart changed.
5. **Rs 2,000:** above it, `place_order` also needs `high_value_ack`.
6. **Injected text:** restaurant descriptions are returned as `description_untrusted`, or left out when flagged.

Genie adds three of its own, also in code, never in the prompt alone:

- The model is never given `place_order`. A preview waits in `genie_state` and is placed only on the user's own yes (or a Confirm tap), with a second yes above Rs 2,000.
- Allergens said in the chat are added to every search, menu and add-to-cart call.
- A price limit said in the chat can only go up when the user's own words say so, and Genie can't preview a cart above it.

## Decisions and trade-offs

| Decision | Why | Cost |
|---|---|---|
| One service layer under REST, MCP and Genie | One place for every rule; a fix lands everywhere | The MCP tools are thin, so their behaviour is only as good as the service layer |
| Stateless Streamable HTTP for `/mcp` | Serverless instances share nothing between requests | No server-to-client notifications; tracking is polled with `track_order` |
| Genie calls the MCP server in-process | Same tools, schemas and refusals, without a second HTTP request per tool call | Genie doesn't go through BearerAuth; it uses the signed-in session instead |
| Constraint step before tools (`note_constraints`) | Whether to ask or act is a rule that a test can check | One extra model call per turn |
| Free Nemotron, Groq fallback | Free to run until Jan 31 | Rate limits: 1,000 free calls a day on OpenRouter, a daily cap per user in Genie |
| Evals scored in code from the dataset | No model grading a model; a server bug can't hide a violation | Only checks what the intent's `expect` names |
| Functions in Singapore next to Neon | A tool call went from about 3 s to 0.13 s | Further from users outside Asia |
| Keep-alive comments on the chat stream | Phones drop a silent connection while the model thinks | A few bytes every 10 seconds |

## Request flow: one Genie order

1. The user writes "something spicy under 300, no peanuts". Genie checks the daily limit, loads the profile, the chat's constraints and any waiting preview.
2. If a preview is waiting and the message is a plain yes, code places it, and the model is never called.
3. Otherwise the model must call `note_constraints` first; code merges the limits and decides ask or act.
4. The model searches, adds a dish and calls `preview_order`, each through the MCP server, with the chat allergens added by code.
5. The preview card shows; the user says yes or taps Confirm, and step 2 places the order.
6. The page opens a tracking stream that pushes each status change until DELIVERED.
