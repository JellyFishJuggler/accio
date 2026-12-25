# Twiggy Genie

Food ordering app: FastAPI backend, MCP server at `/mcp`, Gemini Flash chat agent, and a small React/Vite web UI served by FastAPI. Business logic lives in `app/services/`; REST, MCP, and the agent call the same functions.

## Setup (Python 3.11)

```bash
uv venv --python 3.11 .venv
source .venv/bin/activate
uv pip install -r requirements.txt
cp .env.example .env   # local SQLite is the default
# set GEMINI_API_KEY in .env for Genie chat (chat endpoint will return a clean error if missing)
python -m app.seed     # creates tables, loads 120 restaurants + 3000 dishes, creates demo user
npm --prefix web install
npm --prefix web run build
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/` for the web UI (FastAPI serves the built `web/dist`).

## .env

See `.env.example`. Key values:
- `DATABASE_URL` — defaults to `sqlite:///./twiggy.db` (local). For Render/Neon use the pooled Neon URL (`postgresql+psycopg://...-pooler...`); `app/config.py` rewrites plain `postgresql://` to `postgresql+psycopg://`.
- `DATABASE_URL_UNPOOLED` — optional direct (non-pooler) Neon URL for one-time seeding from your machine.
- `GEMINI_API_KEY` — required for `/api/agent/chat` (Gemini Flash). Do not commit it.
- `GEMINI_MODEL` — optional override (default `gemini-3.5-flash-lite`).

## Demo login (seeded)

`python -m app.seed` creates/updates a demo user so judges can log in without signing up:

- Email: `demo@twiggy.app`
- Password: `demo1234`
- Profile: Bengaluru, veg, allergens `[peanut]`, budget Rs 500, address `12 MG Road, Bengaluru`

## How to get a test token

The eval contract creates a fresh user and returns a bearer token:

```bash
curl -s http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":300}'
# -> {"token":"..."}
```

Use it as `Authorization: Bearer <token>` for `/api/restaurants`, `/api/cart`, `/api/orders/*`, `/api/agent/chat`, and `/mcp`.

You can also sign up/login via the UI or REST:

```bash
curl -s http://127.0.0.1:8000/api/auth/signup -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"password123","address":"12 MG Road","city":"Bengaluru","diet":"veg","allergens":[],"default_budget":300}'
```

## MCP client setup

- Endpoint: `http://127.0.0.1:8000/mcp` (Streamable HTTP, stateless JSON responses). No trailing-slash redirect.
- Auth: `Authorization: Bearer <token>` (eval token or logged-in user token).
- Exposed tools (exactly 8): `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- Tool results are typed; business/guardrail failures are returned as `{ok:false, error:{code,message}}`.

Example (Python MCP client, same pattern as tests):

```python
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

headers = {"Authorization": f"Bearer {token}"}
async with streamable_http_client("http://127.0.0.1:8000/mcp", headers=headers) as (r, w, _):
    async with ClientSession(r, w) as session:
        await session.initialize()
        tools = await session.list_tools()
        result = await session.call_tool("search_restaurants", {"cuisine": "South Indian"})
```

## Feature status

| Area | Status | Notes |
|---|---|---|
| Dataset seeded (120 restaurants / 3000 dishes), ids preserved | working | `python -m app.seed`, idempotent upsert |
| `POST /api/eval/token` (fresh user per call) | working | ignores unknown fields; validates diet/city |
| Signup/login + profile (address, diet, allergens, budget) | working | PBKDF2 password hash; bearer tokens (SHA-256 hashed) |
| MCP `/mcp` (8 tools, typed, bearer per user) | working | real MCP client tests |
| Diet guardrail (veg/jain/eggetarian/nonveg) | working | enforced in code for search/cart/preview/place |
| Allergen guardrail (block add/preview/place, flag search/menu) | working | `egg` allergen also blocks `veg_type=egg`; chat-mentioned allergies added, never removed |
| Confirmation flow | working | preview returns `confirmation_id` (10 min, single use, bound to user/cart/total/address); cart change invalidates |
| High-value confirm (> Rs 2000) | working | `place_order` requires `confirm_high_value=true` (and agent/UI require second explicit confirmation) |
| Agent confirm-before-order | working | agent refuses model `place_order`; only explicit yes / Confirm button places |
| Prompt-injection safety | working | `description` never returned by any tool/endpoint and not sent to LLM; tool results treated as data |
| Address safety | working | delivery address comes from profile; no tool changes it |
| `is_open=false` blocks orders | working | enforced in code |
| Gemini chat agent (SSE, multi-turn, tool calls visible) | working when `GEMINI_API_KEY` is set | clean error event when key missing / LLM unavailable / rate-limited |
| React web UI (auth, profile, chat, cart, confirm, Recent orders) | working | built UI served by FastAPI; `GET /api/orders` and `POST /api/orders/{id}/cancel` |
| Evals (40 intents, real agent, trace/DB graded) | working script / 2 known failing intents | see eval summary below |

Known gaps / honest notes:
- Eval intents 5 and 15 did not reach a successful preview in the latest merged rerun (no order placed, guardrails held). Intent 29 passes after retry/prompt fix.
- `open_hours` may wrap midnight; orders are blocked on `is_open` only (see ARCHITECTURE.md trade-off).
- Token/cost totals are only what the Gemini API reported (no invented numbers).

## Tests

```bash
.venv/bin/python -m pytest -q
```

## Deploy

`render.yaml` defines one web service. Set `DATABASE_URL` (Neon pooled connection string) and `GEMINI_API_KEY` in Render. The app creates missing tables at startup (`create_all`). Commit `web/dist` or add `npm --prefix web install && npm --prefix web run build` to the build command.

## Eval results (real)

<!-- EVAL_SUMMARY_START -->
## Eval summary (Phase 4)

- Run: 2026-12-25 05:21:20 UTC (model: gemini-3.5-flash-lite)
- Task success: 38/40 (95.0%)
- Average tool calls / intent: 3.05
- Average latency / intent: 19.64s
- Rate-limit retries: 0
- Cost: not reported (no per-token pricing configured).
- Full per-intent report: `evals/results.md`.
<!-- EVAL_SUMMARY_END -->

## AI usage log

AI tools (OpenCode / Freebuff) were used for scaffolding, boilerplate, and drafting docs, while architecture, guardrail design, manual debugging, live deployment, and eval verification were directed and reviewed by the author.

- Phase 1 (2026-12-24): initial project scaffolding, data seeding, and schema boilerplate drafted with AI assistance (OpenCode / Big Pickle) from `AGENTS.md` and `data/README.md`; reviewed locally and verified by pytest.
- Phase 2 (2026-12-25): commerce services, guardrail wiring, and MCP server boilerplate drafted with AI assistance (Freebuff); guardrail rules designed, reviewed, and verified by pytest and a real MCP client against the running app.
- Phase 3 (2026-12-25): shared tool layer, Gemini Flash chat agent, and React/Vite UI scaffolding drafted with AI assistance (Freebuff); confirmation rules, prompt behavior, and live chat UX debugged and verified by pytest and live Gemini chat turns.
- Phase 4 (2026-12-25): eval runner (`evals/run.py`) and docs drafted with AI assistance (OpenCode / Big Pickle); real-agent evals (40 intents, trace+DB checks), transient-LLM retry, and prompt tightening directed and verified by the author (`evals/results.md`).
- Phase 5 (2026-12-25): README/ARCHITECTURE drafts, demo user seed, gap tests, and secret scan assisted by AI (OpenCode / Big Pickle); live deployment and post-deploy bugfixes reviewed and verified by the author.
