# Architecture notes

## Phase 1

- Single FastAPI service. `app/services/` holds business logic so REST, MCP, and the agent can call the same functions.
- `DATABASE_URL` selects SQLite locally or Neon Postgres in deployment. `DATABASE_URL_UNPOOLED` (direct, non-pooler) is used only for local schema creation and bulk seeding against Neon.
- Tokens are random 32-byte strings; only their SHA-256 hashes are stored in `api_tokens`. Raw tokens are returned once.
- Passwords use stdlib PBKDF2-HMAC-SHA256 (600,000 iterations, per-user salt).
- `description` is stored in `restaurants` as inert data and excluded from every response schema and query; dataset descriptions contain prompt injections.
- Eval tokens always create a fresh user and ignore unknown request fields, so no client can obtain a token for another user.
- City centre coordinates populate `users.lat`/`lng` for the 6 dataset cities; default address for eval users is their city.

## Phase 2

- `app/services/catalog.py`, `cart.py`, `orders.py` hold all commerce logic. REST, MCP, and the future agent call these same functions.
- `app/guardrails/checks.py` holds diet and allergen rules. `ServiceError(code, message)` is raised by services and returned by MCP tools as `{ok: false, error: {code, message}}` inside the typed result.
- MCP runs at `/mcp` with the official SDK (v1, pinned `<2`), stateless Streamable HTTP, JSON responses. `app/mcp_server/server.py` mounts the ASGI app after REST routes. A bearer middleware resolves the token to a user and stores only the user id in a context variable; tools open their own DB session.
- MCP transport keeps DNS rebinding protection on. Allowed `Host` values are localhost and `RENDER_EXTERNAL_HOSTNAME` (set by Render), read when the server starts. `/mcp` is served directly with no trailing-slash redirect.
- Confirmation ids are rows in `confirmations`: bound to user, cart hash, total, and address, expire after 10 minutes, are single use, and are marked `invalidated` on any cart change or new preview.
- Order status is computed from `created_at` and `eta_minutes` (placed until 20% of ETA, preparing until 60%, out_for_delivery until ETA, then delivered). Cancel is allowed only while the computed status is placed or preparing. No background worker exists.
- ETA = max `prep_minutes` of ordered dishes + travel time using haversine distance at 20 km/h, rounded up.
- Search flags restaurants that contain any dish with a profile allergen; menu flags each dish. Matching dishes in search exclude user allergens and restricted diets; the menu shows all dishes with `orderable` and flags.
- The address always comes from the user profile; no tool accepts an address.
- For Neon's pooled connection, psycopg disables prepared statements (`prepare_threshold=None`) to work with PgBouncer transaction pooling.

## Phase 3

- `app/tool_layer.py` is the one shared layer for tools. MCP tools in `app/mcp_server/server.py` and the chat agent both call `call_tool(db, user, name, args)`, so input validation, service calls, and error shapes are the same. MCP still exposes exactly the 8 fixed tools. `remove_from_cart` is an internal service/tool used only by the agent and the web cart panel so chat can swap a dish; it is not exposed on MCP.
- `app/agent/gemini.py` is a small httpx client for `streamGenerateContent?alt=sse` on Gemini Flash. The default model is `gemini-3.5-flash-lite` (override with `GEMINI_MODEL`); `gemini-2.5-flash` returns 404 for new API keys. The key comes from `GEMINI_API_KEY` and travels in the `x-goog-api-key` header so it stays out of request URLs and logs.
- `app/agent/service.py` runs a bounded tool loop with Gemini: at most 8 tool calls per turn and 6 model rounds. HTTP 429 becomes `RATE_LIMITED`; timeouts, network errors, 5xx, bad keys, and missing keys become clean SSE `error` events. The browser gets SSE events: `text`, `tool_call`, `tool_result`, `preview`, `cart`, `order`, `error`, `done`.
- `app/models.py` adds `agent_sessions`, one per user, storing a short text transcript and the pending preview. Tables are created at startup with `create_all` so the new table appears on an existing database.
- Confirmation guardrail is in code, not in the prompt. A clear yes (`app/agent/confirmation.py`) or the Confirm button (`POST /api/agent/confirm`) is required. A clear yes to a pending preview is handled in code before Gemini runs. If the model calls `place_order` itself, the tool layer refuses with `USER_CONFIRMATION_REQUIRED`. A total above 2000 takes two explicit confirmations: the first marks the pending preview as confirmed and asks again; the second places with `confirm_high_value=true`. Cart changes clear the pending preview and invalidate the confirmation row.
- Allergies said in chat are extracted with plain patterns (`app/agent/allergy.py`) and added with `accounts.add_allergens` before the model runs. Nothing can remove an allergen.
- The web UI is React/Vite in `web/`, built to `web/dist`, and served by FastAPI at `/` and `/assets`. Chat uses `fetch` streaming to read SSE. The cart panel reads `GET /api/cart` and can remove an item with `DELETE /api/cart/items/{dish_id}`.

## Trade-off: `open_hours` vs `is_open`

`open_hours` can wrap midnight, and the dataset's `is_open` flag is the authoritative availability signal. Guardrails in later phases will block orders on `is_open` only and will not parse `open_hours`, avoiding timezone and midnight-wrap errors at the cost of ignoring intraday opening windows.
