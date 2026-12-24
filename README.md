# Twiggy Genie

Phase 1: FastAPI skeleton, database models, idempotent seed, eval tokens, M1 signup/login, and safe restaurant listing.

## Setup (Python 3.11)

```bash
uv venv --python 3.11 .venv
source .venv/bin/activate
uv pip install -r requirements.txt
cp .env.example .env   # local SQLite is the default
python -m app.seed
uvicorn app.main:app --reload
```

## Seed against Neon (run once from your machine)

Set `DATABASE_URL_UNPOOLED` to the direct (non-pooler) Neon connection string in `.env`, then run `python -m app.seed`. This creates the tables and bulk-upserts all 120 restaurants and 3,000 dishes. It is idempotent.

## Tests

```bash
pytest -q
```

## Deploy

`render.yaml` defines one web service reading `DATABASE_URL` from your Neon pooled connection string. There is no pre-deploy command and no seeding on deploy.

## AI usage log

- Phase 1 (2026-12-24): implemented with AI assistance (OpenCode / Big Pickle) from `AGENTS.md`, `data/README.md`, and the user's Phase 1 instructions; all code reviewed locally and verified by pytest.
- Phase 2 (2026-12-25): commerce services, guardrails, and MCP server implemented with AI assistance (Freebuff); verified by pytest and a real MCP client against the running app.
