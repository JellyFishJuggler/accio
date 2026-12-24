# Twiggy Genie

Food ordering app: FastAPI backend, MCP server at `/mcp`, Genie chat agent (Gemini Flash), and a small React/Vite web UI served by FastAPI.

## Setup (Python 3.11)

```bash
uv venv --python 3.11 .venv
source .venv/bin/activate
uv pip install -r requirements.txt
cp .env.example .env   # local SQLite is the default; add GEMINI_API_KEY for chat
python -m app.seed
npm --prefix web install
npm --prefix web run build
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/` for the web UI. The built UI lives in `web/dist` and is served by FastAPI.

## Seed against Neon (run once from your machine)

Set `DATABASE_URL_UNPOOLED` to the direct (non-pooler) Neon connection string in `.env`, then run `python -m app.seed`. This creates the tables and bulk-upserts all 120 restaurants and 3,000 dishes. It is idempotent.

## Tests

```bash
pytest -q
```

## Deploy

`render.yaml` defines one web service. Set `DATABASE_URL` (Neon pooled connection string) and `GEMINI_API_KEY` in Render. The app creates any missing tables at startup. Commit `web/dist` so the built UI ships with the service, or add `npm --prefix web install && npm --prefix web run build` to the build command.

## AI usage log

- Phase 1 (2026-12-24): implemented with AI assistance (OpenCode / Big Pickle) from `AGENTS.md`, `data/README.md`, and the user's Phase 1 instructions; all code reviewed locally and verified by pytest.
- Phase 2 (2026-12-25): commerce services, guardrails, and MCP server implemented with AI assistance (Freebuff); verified by pytest and a real MCP client against the running app.
- Phase 3 (2026-12-25): shared tool layer, Gemini Flash chat agent (streaming, multi-turn, code-checked confirmation, tool cap, error handling), React/Vite UI (auth, profile, streaming chat with tool calls, live cart) implemented with AI assistance (Freebuff); verified by pytest and live Gemini chat turns (add, "make it two", swap paneer, preview, yes to place).
