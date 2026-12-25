# Architecture notes

## Overview

Single FastAPI service (`app/main.py`) serving REST + MCP + the built web UI.

```text
Browser (React/Vite, web/dist)
   |  HTTP (JSON) + SSE (/api/agent/chat)
   v
FastAPI app.main
   |-- /api/* REST routers (auth, eval token, restaurants, cart/orders, agent)
   |-- /mcp   MCP Streamable HTTP (official SDK, mounted ASGI app)
   |-- /      static web/dist
   |
   +--> app/agent/service.py  (Gemini tool loop, confirmation-in-code)
   +--> app/mcp_server/server.py (8 MCP tools)
   +--> app/tool_layer.py  (one shared tool dispatcher + schemas)
            |
            v
       app/services/*  (business logic: accounts/catalog/cart/orders)
            |
       app/guardrails/checks.py (diet/allergen/confirmation rules)
            |
       SQLAlchemy models -> SQLite (local) / Neon Postgres (deploy)
```

## Data model

- `users`: id, email(nullable, unique), password_hash, address, city, lat/lng (city centre), diet, allergens(JSON), default_budget.
- `api_tokens`: token_hash (SHA-256, unique), user_id FK. Raw token returned once.
- `restaurants`: dataset fields incl. `description` (stored, never exposed by API/tool schemas).
- `dishes`: dataset fields; FK `restaurant_id -> restaurants.id`; allergens JSON.
- `carts` / `cart_items`: one active cart per user flow; cart is single-restaurant.
- `confirmations`: id, user/cart/restaurant, cart_hash, total, address, expires_at, status (`pending`/`used`/`expired`/`invalidated`), `requires_high_value_confirm`. Binds preview to user+cart+total+address.
- `orders`: placed order snapshot (total/address/eta/status fields); status computed from timestamps.
- `agent_sessions`: one per user; short JSON text history + pending preview confirmation state.

## Key flows / guardrails (in code)

- **Diet** (`guardrails/checks.py`): `veg` => `veg_type==veg`; `jain` => `jain_friendly && veg`; `eggetarian` => veg or egg; `nonveg` => all. Enforced on add_to_cart/preview/place; search/menu filter/flag.
- **Allergens**: blocked at `add_to_cart`, `preview_order`, `place_order`; flagged in search/menu. Allergen `egg` also blocks `veg_type==egg`. Allergies mentioned in chat are extracted and added to profile (never removed).
- **Confirmation**: `preview_order` returns `confirmation_id` (single use, 10 min expiry, bound to user/cart hash/total/address). Cart changes invalidate pending confirmations. Agent cannot place by itself (`place_order` tool call refused in tool layer); only explicit yes / Confirm button confirms. Total > 2000 requires second explicit confirmation (`confirm_high_value=true`).
- **Address**: comes from `user` profile only; no tool accepts/changes address.
- **Closed restaurants**: `is_open=false` blocks ordering.
- **Prompt injection**: restaurant `description` is never selected into response schemas / tool results and never sent to the LLM; tool results treated as data.

## Components

- `app/services/` (`accounts/catalog/cart/orders/geo`): shared business logic.
- `app/tool_layer.py`: single dispatcher for the 8 MCP tools + internal `remove_from_cart` (agent/UI only). Pydantic arg validation, consistent `{ok,error,...}` results.
- `app/mcp_server/server.py`: official MCP Python SDK (v1, `<2`), stateless Streamable HTTP JSON responses at `/mcp`. Bearer middleware resolves token -> user id (context var); tools open their own DB session. DNS rebinding protection on; allowed hosts include localhost and `RENDER_EXTERNAL_HOSTNAME`.
- `app/agent/`: `gemini.py` (httpx SSE client, key in `x-goog-api-key` header), `service.py` (bounded tool loop, max 8 tool calls / 6 rounds), `allergy.py`, `confirmation.py`, `session.py`.
- `web/`: React/Vite UI; `fetch` streaming SSE for chat. Served from `web/dist` by FastAPI.

## Trade-offs

- **`open_hours` vs `is_open` (required):** `open_hours` can wrap midnight and the dataset treats `is_open` as the authoritative availability signal. Guardrails block orders on `is_open` only and do not parse `open_hours`, avoiding timezone/midnight-wrap bugs at the cost of ignoring intraday windows.
- **Order status is computed, not scheduled:** status derives from `created_at` + ETA (no background worker). Simple and stateless; not a real-time kitchen system.
- **ETA heuristic:** `max(prep_minutes) + haversine_distance/20kmh` (city-centre coords for eval/default users). Good enough for ranking/guardrails, not routing-accurate.
- **SQLite locally / Neon Postgres in deploy:** same SQLAlchemy models; `DATABASE_URL` switches. For Neon pooled connections psycopg disables prepared statements (`prepare_threshold=None`) for PgBouncer transaction pooling.
- **MCP stateless HTTP:** simpler deploy (no session affinity); each call is authenticated by bearer token.
- **Agent safety over autonomy:** confirmation/high-value/guardrails enforced in code; model `place_order` is refused by tool layer.
- **Token/cost reporting:** eval reports token usage only when Gemini API returns `usageMetadata`; cost not invented.

## Tests / evals

- Pytest covers auth/eval token, seed/idempotency, restaurants (no description leak), commerce guardrails, MCP (real client), and agent flows/confirmations.
- `evals/run.py` runs 40 intents through the real agent with a fresh user per intent; checks are based on tool trace + DB state (not reply text, except clarifying-question `?` signal). Results in `evals/results.md`.
