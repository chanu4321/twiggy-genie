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

## Run locally

```bash
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://...      # any Postgres
python -m scripts.setup_db                # create tables
python -m scripts.seed                    # load restaurants and dishes
uvicorn main:app --reload
```

Tests need a Postgres database too: set `TEST_DATABASE_URL` and run `pytest`.

See [DATASET_NOTES.md](DATASET_NOTES.md) for what the dataset holds and the decisions taken from it.
