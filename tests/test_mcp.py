import json

from app.mcp_server.server import allowed_hosts, mcp
from app.services import accounts
from app.enums import Diet

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def test_mcp_route_requires_bearer_token(client):
    assert client.post("/mcp", json={}).status_code == 401
    assert (
        client.post("/mcp", json={}, headers={"Authorization": "Bearer bad-token"}).status_code
        == 401
    )
    response = client.post("/mcp", json={})
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_mcp_exposes_exactly_eight_typed_tools():
    tools = {tool.name: tool for tool in mcp._tool_manager.list_tools()}
    assert set(tools) == EXPECTED_TOOLS

    for tool in tools.values():
        schema = json.dumps(tool.parameters)
        # No tool accepts an address, and descriptions are never part of tool output schemas.
        assert "address" not in schema
        assert "description" not in schema

    assert "restaurant_id" in tools["get_menu"].parameters["properties"]
    assert "dish_id" in tools["add_to_cart"].parameters["properties"]
    assert "confirmation_id" in tools["place_order"].parameters["properties"]
    assert "confirm_high_value" in tools["place_order"].parameters["properties"]
    assert "order_id" in tools["track_order"].parameters["properties"]
    assert "order_id" in tools["cancel_order"].parameters["properties"]


def test_mcp_accepts_render_host_without_trailing_slash_redirect(client, db):
    _, token = accounts.create_eval_user(
        db, diet=Diet.VEG, allergens=[], city="Bengaluru", budget=500
    )
    assert "twiggy-test.onrender.com" in allowed_hosts()
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "Host": "twiggy-test.onrender.com",
        "Accept": "application/json, text/event-stream",
    }
    response = client.post("/mcp", json=body, headers=headers, follow_redirects=False)
    assert response.status_code == 200, response.text
    assert "result" in response.json()

    # localhost Host works too.
    local = client.post(
        "/mcp", json=body, headers={**headers, "Host": "localhost:8013"}, follow_redirects=False
    )
    assert local.status_code == 200

    # Protection stays on: an unrelated Host header is rejected.
    evil = client.post(
        "/mcp", json=body, headers={**headers, "Host": "evil.example.com"}, follow_redirects=False
    )
    assert evil.status_code == 421
