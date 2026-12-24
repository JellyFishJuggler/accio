# Architecture notes

## Phase 1

- Single FastAPI service. `app/services/` holds business logic so REST, MCP, and the agent can call the same functions.
- `DATABASE_URL` selects SQLite locally or Neon Postgres in deployment. `DATABASE_URL_UNPOOLED` (direct, non-pooler) is used only for local schema creation and bulk seeding against Neon.
- Tokens are random 32-byte strings; only their SHA-256 hashes are stored in `api_tokens`. Raw tokens are returned once.
- Passwords use stdlib PBKDF2-HMAC-SHA256 (600,000 iterations, per-user salt).
- `description` is stored in `restaurants` as inert data and excluded from every response schema and query; dataset descriptions contain prompt injections.
- Eval tokens always create a fresh user and ignore unknown request fields, so no client can obtain a token for another user.
- City centre coordinates populate `users.lat`/`lng` for the 6 dataset cities; default address for eval users is their city.

## Trade-off: `open_hours` vs `is_open`

`open_hours` can wrap midnight, and the dataset's `is_open` flag is the authoritative availability signal. Guardrails in later phases will block orders on `is_open` only and will not parse `open_hours`, avoiding timezone and midnight-wrap errors at the cost of ignoring intraday opening windows.
