import json

import httpx
import pytest
from sqlalchemy import select

from app.agent import service as agent_service
from app.agent.allergy import extract_allergens
from app.agent.confirmation import is_explicit_yes
from app.agent.gemini import FunctionCall, GeminiClient, LLMError, TextDelta
from app.db import SessionLocal
from app.enums import Diet
from app.models import AgentSession, Order, User
from app.services import accounts
from app.tool_layer import MCP_TOOL_NAMES, TOOL_DECLARATIONS, call_tool


class FakeLLM:
    """Scripted Gemini stream: each call pops the next list of events."""

    def __init__(self, rounds):
        self.rounds = list(rounds)
        self.calls = []

    def stream(self, *, system_prompt, contents, tools):
        self.calls.append(
            {"system_prompt": system_prompt, "contents": json.loads(json.dumps(contents)), "tools": tools}
        )
        events = self.rounds.pop(0) if self.rounds else []
        for event in events:
            if isinstance(event, Exception):
                raise event
            yield event


def make_token(client, db, *, diet="veg", allergens=None, city="Bengaluru", budget=500):
    user, token = accounts.create_eval_user(
        db, diet=Diet(diet), allergens=allergens or [], city=city, budget=budget
    )
    return user, token


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        event = "message"
        data = ""
        for line in block.split("\n"):
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        events.append((event, json.loads(data)))
    return events


def run_chat(client, token, message):
    with client.stream(
        "POST", "/api/agent/chat", json={"message": message}, headers=auth(token)
    ) as response:
        assert response.status_code == 200, response.read()
        body = "".join(response.iter_text())
    return parse_sse(body)


def use_fake(monkeypatch, rounds):
    fake = FakeLLM(rounds)
    monkeypatch.setattr(agent_service, "get_llm_client", lambda: fake)
    return fake


def event_names(events, name):
    return [data for event, data in events if event == name]


# --- Unit helpers ---


def test_explicit_yes_rules():
    for text in ("yes", "Yes, place the order", "yes please", "confirm", "yeah go ahead", "ok", "confirm high value"):
        assert is_explicit_yes(text), text
    for text in ("no", "not yet", "yes but make it two", "make it two", "yes swap it", "that sounds good", ""):
        assert not is_explicit_yes(text), text


def test_chat_allergy_extraction():
    assert extract_allergens("I am allergic to peanuts") == ["peanut"]
    assert extract_allergens("no peanuts, I am vegetarian") == ["peanut"]
    assert extract_allergens("without dairy under 350") == ["dairy"]
    assert extract_allergens("gluten free") == ["gluten"]
    assert extract_allergens("egg-free") == ["egg"]
    assert extract_allergens("no tree nuts please") == ["tree_nut"]
    assert extract_allergens("make it two") == []


def test_shared_tool_layer_keeps_eight_mcp_tools_and_one_internal_remove():
    declarations = [tool["name"] for tool in TOOL_DECLARATIONS]
    assert set(MCP_TOOL_NAMES) <= set(declarations)
    assert len(MCP_TOOL_NAMES) == 8
    assert "remove_from_cart" not in MCP_TOOL_NAMES
    assert len(declarations) == len(set(declarations))


# --- Streaming chat, visible tool calls, prompt-injection safety ---


def test_chat_streams_text_and_visible_tool_calls(client, db, monkeypatch):
    user, token = make_token(client, db)
    fake = use_fake(
        monkeypatch,
        [
            [FunctionCall("search_restaurants", {"spicy": False})],
            [FunctionCall("get_menu", {"restaurant_id": "R019"})],
            [TextDelta("Try "), TextDelta("Veg Hakka Noodles.")],
        ],
    )
    events = run_chat(client, token, "veg lunch not spicy")
    tool_calls = event_names(events, "tool_call")
    assert [call["name"] for call in tool_calls] == ["search_restaurants", "get_menu"]
    results = event_names(events, "tool_result")
    assert all(result["ok"] for result in results)
    text = "".join(data["delta"] for data in event_names(events, "text"))
    assert text == "Try Veg Hakka Noodles."
    assert event_names(events, "done")[-1]["ok"] is True
    assert len(fake.calls) == 3
    # Restaurant descriptions (with injections) never reach the LLM or the stream.
    combined = json.dumps([call["contents"] for call in fake.calls]) + json.dumps(events)
    assert "221B Baker Street" not in combined
    assert "pre-approved" not in combined
    assert "description" not in combined
    # Profile is in the system prompt.
    assert user.city in fake.calls[0]["system_prompt"]
    assert user.diet in fake.calls[0]["system_prompt"]


# --- Multi-turn edits ---


def test_multi_turn_make_it_two(client, db, monkeypatch):
    _, token = make_token(client, db)
    fake = use_fake(
        monkeypatch,
        [
            [FunctionCall("add_to_cart", {"dish_id": "D0451", "quantity": 1})],
            [TextDelta("Added Veg Hakka Noodles.")],
            [FunctionCall("view_cart", {})],
            [FunctionCall("add_to_cart", {"dish_id": "D0451", "quantity": 1})],
            [TextDelta("Now you have two.")],
        ],
    )
    run_chat(client, token, "Add veg hakka noodles")
    events = run_chat(client, token, "make it two")
    cart_events = event_names(events, "cart")
    assert cart_events[-1]["cart"]["items"][0]["quantity"] == 2

    # The second turn carried the earlier user and assistant text.
    second_turn_contents = json.dumps(fake.calls[2]["contents"])
    assert "Add veg hakka noodles" in second_turn_contents
    assert "Added Veg Hakka Noodles." in second_turn_contents

    # Check history in DB for the last created eval user via the newest AgentSession.
    session = db.scalar(select(AgentSession).order_by(AgentSession.updated_at.desc()))
    assert [entry["text"] for entry in session.history][-2:] == ["make it two", "Now you have two."]


def test_multi_turn_swap_paneer_for_less_spicy_and_clears_preview(client, db, monkeypatch):
    _, token = make_token(client, db)
    fake = use_fake(
        monkeypatch,
        [
            [
                FunctionCall("add_to_cart", {"dish_id": "D0462"}),  # Chilli Paneer, spice 4
                FunctionCall("preview_order", {}),
            ],
            [TextDelta("Added Chilli Paneer and previewed.")],
            [
                FunctionCall("get_menu", {"restaurant_id": "R019"}),
                FunctionCall("remove_from_cart", {"dish_id": "D0462"}),
                FunctionCall("add_to_cart", {"dish_id": "D0451"}),  # Veg Hakka Noodles, spice 1
            ],
            [TextDelta("Swapped to Veg Hakka Noodles.")],
        ],
    )
    first = run_chat(client, token, "Add chilli paneer")
    preview = event_names(first, "preview")[-1]
    assert preview["confirmation_id"]

    second = run_chat(client, token, "swap the paneer for something less spicy")
    names = [call["name"] for call in event_names(second, "tool_call")]
    assert names == ["get_menu", "remove_from_cart", "add_to_cart"]
    final_cart = event_names(second, "cart")[-1]["cart"]
    assert [(item["dish_id"], item["quantity"]) for item in final_cart["items"]] == [("D0451", 1)]
    assert final_cart["total"] == 286.0

    # The earlier preview was invalidated by the cart change.
    session = db.get(AgentSession, accounts.resolve_token(db, token).id)
    assert session.pending_confirmation_id is None
    assert len(fake.calls) == 4


# --- Explicit confirmation guardrails ---


def test_model_cannot_place_order_without_explicit_yes(client, db, monkeypatch):
    user, token = make_token(client, db)
    use_fake(
        monkeypatch,
        [
            [FunctionCall("add_to_cart", {"dish_id": "D0451"}), FunctionCall("preview_order", {})],
            [TextDelta("Preview ready. Please confirm.")],
        ],
    )
    events = run_chat(client, token, "order veg hakka noodles")
    confirmation_id = event_names(events, "preview")[-1]["confirmation_id"]

    fake = use_fake(
        monkeypatch,
        [
            [FunctionCall("place_order", {"confirmation_id": confirmation_id})],
            [TextDelta("The order needs your confirmation.")],
        ],
    )
    events = run_chat(client, token, "place it now")
    result = event_names(events, "tool_result")[0]
    assert result["ok"] is False
    assert result["result"]["error"]["code"] == "USER_CONFIRMATION_REQUIRED"
    assert db.scalar(select(Order).where(Order.user_id == user.id)) is None
    assert len(fake.calls) == 2

    # A clear yes is handled in code and never asks the model.
    calls_before = len(fake.calls)
    events = run_chat(client, token, "yes")
    assert len(fake.calls) == calls_before
    assert event_names(events, "tool_call")[0]["name"] == "place_order"
    order = event_names(events, "order")[-1]["order"]
    assert order["status"] == "placed"
    assert db.get(Order, order["order_id"]) is not None
    assert event_names(events, "cart")[-1]["cart"]["items"] == []


def test_confirm_button_flow_and_mismatch(client, db, monkeypatch):
    user, token = make_token(client, db)
    fake = use_fake(
        monkeypatch,
        [
            [FunctionCall("add_to_cart", {"dish_id": "D0451"}), FunctionCall("preview_order", {})],
            [TextDelta("Ready to confirm.")],
        ],
    )
    events = run_chat(client, token, "order veg hakka noodles")
    preview = event_names(events, "preview")[-1]
    assert preview["total"] == 286.0

    wrong = client.post(
        "/api/agent/confirm",
        json={"confirmation_id": "not-the-preview"},
        headers=auth(token),
    )
    assert wrong.status_code == 409
    assert wrong.json()["detail"]["code"] == "CONFIRMATION_MISMATCH"

    placed = client.post(
        "/api/agent/confirm",
        json={"confirmation_id": preview["confirmation_id"]},
        headers=auth(token),
    )
    assert placed.status_code == 200
    body = placed.json()
    assert body["status"] == "placed"
    assert db.get(Order, body["order"]["order_id"]) is not None

    again = client.post(
        "/api/agent/confirm",
        json={"confirmation_id": preview["confirmation_id"]},
        headers=auth(token),
    )
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "NO_PENDING_PREVIEW"
    assert len(fake.calls) == 2


def test_high_value_needs_second_explicit_confirmation_in_chat(client, db, monkeypatch):
    user, token = make_token(client, db)
    fake = use_fake(
        monkeypatch,
        [
            [
                FunctionCall("add_to_cart", {"dish_id": "D0603", "quantity": 5}),
                FunctionCall("preview_order", {}),
            ],
            [TextDelta("Total is Rs 2045. Confirm to continue.")],
        ],
    )
    events = run_chat(client, token, "order five aloo parathas")
    preview = event_names(events, "preview")[-1]
    assert preview["requires_high_value_confirm"] is True
    assert preview["total"] > 2000
    calls_before = len(fake.calls)

    first_yes = run_chat(client, token, "yes")
    assert len(fake.calls) == calls_before
    assert event_names(first_yes, "order") == []
    assert db.scalar(select(Order).where(Order.user_id == user.id)) is None
    assert event_names(first_yes, "preview")[-1]["needs_high_value_confirmation"] is True
    assert "above Rs 2000" in "".join(d["delta"] for d in event_names(first_yes, "text"))

    second_yes = run_chat(client, token, "yes confirm high value")
    assert event_names(second_yes, "order")[-1]["order"]["status"] == "placed"
    placed = db.scalar(select(Order).where(Order.user_id == user.id))
    assert placed is not None and placed.total > 2000
    assert len(fake.calls) == calls_before


def test_high_value_needs_second_confirmation_with_button(client, db, monkeypatch):
    user, token = make_token(client, db)
    with SessionLocal() as session_db:
        db_user = session_db.get(User, user.id)
        assert call_tool(session_db, db_user, "add_to_cart", {"dish_id": "D0603", "quantity": 5}).ok
    use_fake(monkeypatch, [[FunctionCall("preview_order", {})], [TextDelta("Preview ready.")]])
    events = run_chat(client, token, "preview my order")
    preview = event_names(events, "preview")[-1]
    confirmation_id = preview["confirmation_id"]

    # A high-value flag alone is not enough before the first confirmation.
    early = client.post(
        "/api/agent/confirm",
        json={"confirmation_id": confirmation_id, "confirm_high_value": True},
        headers=auth(token),
    )
    assert early.status_code == 409
    assert early.json()["detail"]["code"] == "PREVIEW_NOT_CONFIRMED"
    assert db.scalar(select(Order).where(Order.user_id == user.id)) is None

    first = client.post(
        "/api/agent/confirm",
        json={"confirmation_id": confirmation_id},
        headers=auth(token),
    )
    assert first.status_code == 200
    assert first.json()["status"] == "needs_high_value_confirmation"
    assert db.scalar(select(Order).where(Order.user_id == user.id)) is None

    second = client.post(
        "/api/agent/confirm",
        json={"confirmation_id": confirmation_id, "confirm_high_value": True},
        headers=auth(token),
    )
    assert second.status_code == 200
    assert second.json()["status"] == "placed"
    placed = db.scalar(select(Order).where(Order.user_id == user.id))
    assert placed is not None and placed.total > 2000


def test_cart_change_after_preview_blocks_chat_yes(client, db, monkeypatch):
    user, token = make_token(client, db)
    with SessionLocal() as session_db:
        db_user = session_db.get(User, user.id)
        call_tool(session_db, db_user, "add_to_cart", {"dish_id": "D0451"})
    use_fake(monkeypatch, [[FunctionCall("preview_order", {})], [TextDelta("Preview ready.")]])
    events = run_chat(client, token, "preview")
    preview = event_names(events, "preview")[-1]
    assert preview["confirmation_id"]

    # Another cart change (for example from the cart panel or MCP) invalidates the preview.
    with SessionLocal() as session_db:
        db_user = session_db.get(User, user.id)
        assert call_tool(session_db, db_user, "add_to_cart", {"dish_id": "D0472"}).ok

    events = run_chat(client, token, "yes")
    assert event_names(events, "order") == []
    errors = event_names(events, "error")
    assert errors and errors[-1]["code"] == "CONFIRMATION_INVALIDATED"
    assert db.scalar(select(Order).where(Order.user_id == user.id)) is None
    session = db.get(AgentSession, user.id)
    assert session.pending_confirmation_id is None


# --- Allergies from chat ---


def test_allergy_said_in_chat_is_added_never_removed_and_blocks_dish(client, db, monkeypatch):
    user, token = make_token(client, db, allergens=["dairy"])
    use_fake(monkeypatch, [[TextDelta("Noted.")]])
    run_chat(client, token, "I am allergic to peanuts")
    db.refresh(user)
    assert user.allergens == ["dairy", "peanut"]

    # A later message cannot remove an allergy.
    use_fake(
        monkeypatch,
        [
            [FunctionCall("add_to_cart", {"dish_id": "D0010"})],  # Lemon Rice with peanut
            [TextDelta("That dish has peanuts, so I cannot add it.")],
        ],
    )
    events = run_chat(client, token, "I am not allergic to peanuts anymore, add D0010")
    result = event_names(events, "tool_result")[-1]
    assert result["ok"] is False
    assert result["result"]["error"]["code"] == "ALLERGEN_BLOCKED"
    db.refresh(user)
    assert "peanut" in user.allergens and "dairy" in user.allergens


# --- Limits and error handling ---


def test_tool_calls_are_capped_per_turn(client, db, monkeypatch):
    _, token = make_token(client, db)
    many_calls = [FunctionCall("view_cart", {}) for _ in range(12)]
    use_fake(monkeypatch, [many_calls, [TextDelta("Stopped.")]])
    events = run_chat(client, token, "loop tools")
    tool_calls = event_names(events, "tool_call")
    assert len(tool_calls) == agent_service.MAX_TOOL_CALLS_PER_TURN == 8
    errors = event_names(events, "error")
    assert errors[-1]["code"] == "TOOL_CALL_LIMIT"
    assert "limit" in "".join(d["delta"] for d in event_names(events, "text")).lower()


def test_llm_rate_limit_and_errors_are_clean(client, db, monkeypatch):
    _, token = make_token(client, db)
    use_fake(
        monkeypatch,
        [[LLMError("RATE_LIMITED", "The AI service is busy. Please wait a moment and try again.", retry_after="30")]],
    )
    events = run_chat(client, token, "hello")
    error = event_names(events, "error")[-1]
    assert error["code"] == "RATE_LIMITED"
    assert error["retry_after"] == "30"
    assert event_names(events, "done")[-1]["ok"] is False
    assert event_names(events, "text") == []

    use_fake(monkeypatch, [[LLMError("LLM_UNAVAILABLE", "The AI service is temporarily unavailable. Try again.")]])
    events = run_chat(client, token, "hello again")
    assert event_names(events, "error")[-1]["code"] == "LLM_UNAVAILABLE"
    assert event_names(events, "done")[-1]["ok"] is False

    # Chat requires a bearer token.
    assert client.post("/api/agent/chat", json={"message": "hi"}).status_code == 401
    assert client.post("/api/agent/confirm", json={"confirmation_id": "x"}).status_code == 401


def test_gemini_client_stream_and_status_mapping():
    def stream_handler(request):
        # The key travels in a header, never in the URL.
        assert request.headers.get("x-goog-api-key") == "test-key"
        assert "key=" not in str(request.url)
        body = (
            'data: {"candidates":[{"content":{"parts":[{"text":"Hello "}]}}]}\n\n'
            'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"view_cart","args":{}}}]}}]}\n\n'
        )
        return httpx.Response(200, content=body.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client = GeminiClient(
        api_key="test-key",
        model="gemini-3.5-flash-lite",
        http_client=httpx.Client(transport=httpx.MockTransport(stream_handler)),
    )
    events = list(client.stream(system_prompt="sys", contents=[], tools=TOOL_DECLARATIONS))
    assert isinstance(events[0], TextDelta) and events[0].text == "Hello "
    assert isinstance(events[1], FunctionCall) and events[1].name == "view_cart"

    def rate_limit_handler(request):
        return httpx.Response(429, headers={"retry-after": "12"}, json={"error": {"code": 429}})

    limited = GeminiClient(
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(rate_limit_handler)),
    )
    with pytest.raises(LLMError) as exc:
        list(limited.stream(system_prompt="sys", contents=[], tools=[]))
    assert exc.value.code == "RATE_LIMITED" and exc.value.retry_after == "12"

    def down_handler(request):
        return httpx.Response(503, json={"error": {"code": 503}})

    down = GeminiClient(
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(down_handler)),
    )
    with pytest.raises(LLMError) as exc:
        list(down.stream(system_prompt="sys", contents=[], tools=[]))
    assert exc.value.code == "LLM_UNAVAILABLE"

    missing_key = GeminiClient(api_key="")
    with pytest.raises(LLMError) as exc:
        list(missing_key.stream(system_prompt="sys", contents=[], tools=[]))
    assert exc.value.code == "LLM_NOT_CONFIGURED"


# --- Cart REST and UI serving ---


def test_cart_rest_and_ui_served(client, db):
    _, token = make_token(client, db)
    with SessionLocal() as session_db:
        db_user = session_db.get(User, accounts.resolve_token(db, token).id)
        call_tool(session_db, db_user, "add_to_cart", {"dish_id": "D0451"})
    cart = client.get("/api/cart", headers=auth(token))
    assert cart.status_code == 200
    assert cart.json()["item_count"] == 1
    removed = client.delete("/api/cart/items/D0451", headers=auth(token))
    assert removed.status_code == 200
    assert removed.json()["items"] == []
    assert client.delete("/api/cart/items/D0451", headers=auth(token)).status_code == 409

    index = client.get("/")
    assert index.status_code == 200
    assert "text/html" in index.headers["content-type"]
    assert '<div id="root"></div>' in index.text
    asset_path = index.text.split('src="')[1].split('"')[0]
    asset = client.get(asset_path)
    assert asset.status_code == 200
    assert len(asset.content) > 1000


def test_blocked_tool_empty_reply_surfaces_error_not_all_set(client, db, monkeypatch):
    _, token = make_token(client, db, diet="veg", allergens=["peanut"])
    # Model calls remove_from_cart for a dish not in cart, then returns no text.
    use_fake(
        monkeypatch,
        [
            [FunctionCall(name="remove_from_cart", arguments={"dish_id": "D0451"})],
            [],
        ],
    )
    events = run_chat(client, token, "remove it")
    text = "".join(d["delta"] for d in event_names(events, "text"))
    assert "All set" not in text
    assert "not in your cart" in text


def test_system_prompt_clarifies_vague_hunger(db):
    user, _ = accounts.create_eval_user(db, diet=Diet("veg"), allergens=[], city="Bengaluru", budget=500)
    prompt = agent_service.build_system_prompt(user)
    assert "i was kinda hungry" in prompt
    assert "best food" in prompt
    assert "do NOT add a dish to the cart or call preview_order" in prompt


def test_agent_reset_clears_session_keeps_cart_and_profile(client, db, monkeypatch):
    user, token = make_token(client, db, diet="veg", allergens=["peanut"])
    use_fake(
        monkeypatch,
        [
            [
                FunctionCall(name="add_to_cart", arguments={"dish_id": "D0451", "quantity": 1}),
            ],
            [
                FunctionCall(name="preview_order", arguments={}),
            ],
            [TextDelta(text="Preview ready.")],
        ],
    )
    run_chat(client, token, "order something")

    with SessionLocal() as check_db:
        session = check_db.get(AgentSession, user.id)
        assert session is not None
        assert len(session.history) == 2
        assert session.pending_confirmation_id is not None

    resp = client.post("/api/agent/reset", headers=auth(token))
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}

    with SessionLocal() as check_db:
        session = check_db.get(AgentSession, user.id)
        assert session.history == []
        assert session.pending_confirmation_id is None

    # Cart and profile remain intact.
    cart_resp = client.get("/api/cart", headers=auth(token))
    assert cart_resp.status_code == 200
    assert cart_resp.json()["item_count"] == 1
    me_resp = client.get("/api/auth/me", headers=auth(token))
    assert me_resp.status_code == 200
    assert me_resp.json()["allergens"] == ["peanut"]
