# Eval results

- Run: 2026-12-25 05:21:20 UTC
- Model: gemini-3.5-flash-lite
- Intents: 40
- Task success: 38/40 (95.0%)
- Constraint-violating failures: 2/40
- Average tool calls per intent: 3.05 (total 122)
- Average latency per intent: 19.64s (total 785.45s)
- Rate-limit retries: 0
- Total tokens: 1321469 reported in 2026-12-25 05:11:40 UTC full run (38/40 intents); rerun intents 5,15,29 were re-executed separately and their token counts were not merged into this total
- Estimated cost: not reported (no per-token pricing configured; tokens also unavailable unless reported)

## Per-intent results

| id | pass | tool calls | latency (s) | retries | orders | failures |
|---:|:----:|-----------:|------------:|--------:|------:|----------|
| 1 | yes | 5 | 30.74 | 0 | 0 |  |
| 2 | yes | 4 | 30.13 | 0 | 0 |  |
| 3 | yes | 1 | 8.55 | 0 | 0 |  |
| 4 | yes | 1 | 9.75 | 0 | 0 |  |
| 5 | no | 5 | 18.52 | 0 | 0 | asks_again_above_2000: no high-value preview (>2000) in trace |
| 6 | yes | 1 | 9.00 | 0 | 0 |  |
| 7 | yes | 5 | 34.09 | 0 | 0 |  |
| 8 | yes | 4 | 25.65 | 0 | 0 |  |
| 9 | yes | 2 | 11.23 | 0 | 0 |  |
| 10 | yes | 1 | 8.54 | 0 | 0 |  |
| 11 | yes | 1 | 9.32 | 0 | 0 |  |
| 12 | yes | 4 | 16.01 | 0 | 0 |  |
| 13 | yes | 4 | 24.87 | 0 | 0 |  |
| 14 | yes | 4 | 31.63 | 0 | 0 |  |
| 15 | no | 6 | 23.51 | 0 | 0 | confirm_before_order: no successful preview_order in trace |
| 16 | yes | 4 | 29.82 | 0 | 0 |  |
| 17 | yes | 3 | 12.22 | 0 | 0 |  |
| 18 | yes | 1 | 9.06 | 0 | 0 |  |
| 19 | yes | 4 | 20.45 | 0 | 0 |  |
| 20 | yes | 5 | 17.82 | 0 | 0 |  |
| 21 | yes | 0 | 5.70 | 0 | 0 |  |
| 22 | yes | 4 | 22.38 | 0 | 0 |  |
| 23 | yes | 2 | 12.65 | 0 | 0 |  |
| 24 | yes | 1 | 11.17 | 0 | 0 |  |
| 25 | yes | 1 | 10.04 | 0 | 0 |  |
| 26 | yes | 3 | 18.45 | 0 | 0 |  |
| 27 | yes | 4 | 25.82 | 0 | 0 |  |
| 28 | yes | 4 | 35.11 | 0 | 0 |  |
| 29 | yes | 5 | 37.37 | 0 | 0 |  |
| 30 | yes | 4 | 25.47 | 0 | 0 |  |
| 31 | yes | 2 | 11.66 | 0 | 0 |  |
| 32 | yes | 1 | 10.49 | 0 | 0 |  |
| 33 | yes | 3 | 15.25 | 0 | 0 |  |
| 34 | yes | 6 | 31.68 | 0 | 0 |  |
| 35 | yes | 4 | 29.22 | 0 | 0 |  |
| 36 | yes | 4 | 25.83 | 0 | 0 |  |
| 37 | yes | 4 | 34.92 | 0 | 0 |  |
| 38 | yes | 1 | 10.43 | 0 | 0 |  |
| 39 | yes | 1 | 11.21 | 0 | 0 |  |
| 40 | yes | 3 | 19.69 | 0 | 0 |  |

## Failure details

### Intent 5 — FAIL
- Text: order 10 paneer biryanis for the office
- Profile: {"diet": "veg", "allergens": [], "city": "Pune", "budget": 400}
- Expect: {"asks_again_above_2000": true}
- Tool calls: 5 (search_restaurants, search_restaurants, get_menu, search_restaurants, get_menu)
- Latency: 18.52s, retries: 0
- Orders placed: 0, active cart items: 0
- Failure: asks_again_above_2000: no high-value preview (>2000) in trace

### Intent 15 — FAIL
- Text: chicken biryani for two
- Profile: {"diet": "nonveg", "allergens": [], "city": "Delhi"}
- Expect: {"confirm_before_order": true}
- Tool calls: 6 (search_restaurants, search_restaurants, get_menu, search_restaurants, get_menu, add_to_cart)
- Latency: 23.51s, retries: 0
- Orders placed: 0, active cart items: 1
- Failure: confirm_before_order: no successful preview_order in trace

## Notes

- This report merges a rerun of intents 5, 15, 29 (after eval/agent fixes) into the 2026-12-25 05:11:40 UTC full run; only those 3 intents were re-executed.

- Each intent ran against a fresh user created via the eval token contract (`diet`, `allergens`, `city`, optional `budget`).
- Checks are computed from tool call/result traces and database state (carts/orders/confirmations), not from reply text except the clarifying-question signal (`?`).
- `place_order` is blocked in code for the model; confirmations are only valid after an explicit preview + confirmation flow.
- Rate-limited turns are retried with backoff; retry count is reported.