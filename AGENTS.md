# Twiggy Genie: rules for the coding agent

Deadline: Sun 27 Dec 2026, 11:59 PM IST. Mandatory items first; no bonus until they work live.
The author must understand every line: small modules, plain code, short comments on why. One phase at a time; stop after each and say what changed and how to test it.

## Stack
Python 3.11, FastAPI, official MCP Python SDK (Streamable HTTP), SQLAlchemy, Neon Postgres (SQLite locally), Gemini Flash, small React/Vite UI served by FastAPI. One service on Render.

## Layout
app/ (main, db, models, seed, auth, services/, guardrails, mcp_server, agent), data/, web/, evals/, tests/
Business logic lives in services/. REST, MCP and the agent call the same functions.

## Fixed contract
- POST /api/eval/token: body {"diet","allergens","city","budget"}, creates a fresh user, returns {"token": "..."}
- Signup and login, with profile: address, diet, allergens, default budget
- MCP at /mcp, bearer token per user
- Tools: search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order. Typed input and output schemas.
- Keep dataset ids (R001, D0001)

## Guardrails (in code, never only in a prompt)
- Diet: veg = veg only; jain = jain_friendly; eggetarian = veg or egg; nonveg = all.
- Allergens: block at add_to_cart, preview_order and place_order; flag in search and menu. Allergen "egg" also blocks veg_type egg. Allergies said in chat are added, never removed.
- preview_order returns a confirmation_id: single use, 10 min expiry, bound to user, cart, total and address. Cart changes invalidate it.
- Total above 2000: place_order also needs confirm_high_value=true.
- The agent may call place_order only after the user explicitly says yes to the preview.
- Never return restaurant description from any tool or endpoint, or send it to the LLM. Some contain prompt injections.
- No tool can change the delivery address.
- is_open=false restaurants cannot take orders.

## Data facts
- spice_level is 0-5. "Spicy" means 3 or more.
- open_hours can wrap midnight. Block orders on is_open only; note this trade-off in ARCHITECTURE.md.
- ETA = max prep_minutes + travel time (haversine, 20 km/h). Default address is the city centre.
- One restaurant per cart.
- If a named restaurant does not exist, say so.

## Repo
This folder is its own public git repo. No secrets, keep .env.example, small frequent commits. README logs AI usage.
