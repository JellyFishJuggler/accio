"""MCP server at /mcp: stateless Streamable HTTP, bearer token per user, 8 typed tools."""

import os
from contextvars import ContextVar

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from app.commerce_models import (
    CartResult,
    ErrorInfo,
    MenuResult,
    OrderResult,
    PreviewResult,
    SearchRestaurantsResult,
)
from app.db import SessionLocal
from app.enums import Diet
from app.errors import ServiceError
from app.models import User
from app.services.accounts import resolve_token
from app.tool_layer import call_tool

_current_user_id: ContextVar[str | None] = ContextVar("mcp_user_id", default=None)


def allowed_hosts() -> list[str]:
    # FastMCP's default allows only localhost. On Render, RENDER_EXTERNAL_HOSTNAME
    # is set automatically; add it so requests with that Host header are accepted.
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
    if render_host:
        hosts.extend([render_host, f"{render_host}:*"])
    return hosts


mcp = FastMCP(
    "Twiggy Genie",
    instructions="Food ordering tools for Twiggy Genie. Order only after the user confirms the preview.",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/mcp",
    # Keep DNS rebinding protection on, with localhost and the Render hostname allowed.
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts(),
    ),
)


class BearerAuthMiddleware:
    """Reject requests without a valid user token before the MCP layer runs."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        auth = Headers(scope=scope).get("authorization", "")
        scheme, _, token = auth.partition(" ")
        user_id = None
        if scheme.lower() == "bearer" and token.strip():
            with SessionLocal() as db:
                user = resolve_token(db, token.strip())
                user_id = user.id if user is not None else None
        if user_id is None:
            response = JSONResponse(
                {"error": {"code": "UNAUTHORIZED", "message": "Missing or invalid bearer token."}},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        reset = _current_user_id.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            _current_user_id.reset(reset)


def _current_user(db) -> User:
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise ServiceError("UNAUTHORIZED", "Missing or invalid bearer token.")
    return user


def _error_payload(exc: ServiceError) -> ErrorInfo:
    return ErrorInfo(code=exc.code, message=exc.message)


@mcp.tool()
def search_restaurants(
    cuisine: str | None = None,
    diet: Diet | None = None,
    exclude_allergens: list[str] | None = None,
    spicy: bool | None = None,
    max_price: float | None = None,
    max_eta: int | None = None,
    open_only: bool = True,
) -> SearchRestaurantsResult:
    """Search restaurants in the user's city. Filters: cuisine, diet, allergens, spice, price, ETA, open only."""
    try:
        with SessionLocal() as db:
            return call_tool(
                db,
                _current_user(db),
                "search_restaurants",
                {
                    "cuisine": cuisine,
                    "diet": diet,
                    "exclude_allergens": exclude_allergens,
                    "spicy": spicy,
                    "max_price": max_price,
                    "max_eta": max_eta,
                    "open_only": open_only,
                },
            )
    except ServiceError as exc:
        return SearchRestaurantsResult(ok=False, error=_error_payload(exc))


@mcp.tool()
def get_menu(restaurant_id: str) -> MenuResult:
    """Get the menu for one restaurant id (for example R001), with diet and allergen flags."""
    try:
        with SessionLocal() as db:
            return call_tool(db, _current_user(db), "get_menu", {"restaurant_id": restaurant_id})
    except ServiceError as exc:
        return MenuResult(ok=False, error=_error_payload(exc))


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> CartResult:
    """Add a dish (for example D0001) to the user's cart. One restaurant per cart."""
    try:
        with SessionLocal() as db:
            return call_tool(
                db, _current_user(db), "add_to_cart", {"dish_id": dish_id, "quantity": quantity}
            )
    except ServiceError as exc:
        return CartResult(ok=False, error=_error_payload(exc))


@mcp.tool()
def view_cart() -> CartResult:
    """View the user's active cart and total."""
    try:
        with SessionLocal() as db:
            return call_tool(db, _current_user(db), "view_cart", {})
    except ServiceError as exc:
        return CartResult(ok=False, error=_error_payload(exc))


@mcp.tool()
def preview_order() -> PreviewResult:
    """Preview the order and get a single-use confirmation id, valid for 10 minutes."""
    try:
        with SessionLocal() as db:
            return call_tool(db, _current_user(db), "preview_order", {})
    except ServiceError as exc:
        return PreviewResult(ok=False, error=_error_payload(exc))


@mcp.tool()
def place_order(confirmation_id: str, confirm_high_value: bool = False) -> OrderResult:
    """Place the order only after the user says yes to the preview. Totals above 2000 also need confirm_high_value=true."""
    try:
        with SessionLocal() as db:
            return call_tool(
                db,
                _current_user(db),
                "place_order",
                {"confirmation_id": confirmation_id, "confirm_high_value": confirm_high_value},
            )
    except ServiceError as exc:
        return OrderResult(ok=False, error=_error_payload(exc))


@mcp.tool()
def track_order(order_id: str) -> OrderResult:
    """Track an order. Status is placed, preparing, out_for_delivery, delivered, or cancelled."""
    try:
        with SessionLocal() as db:
            return call_tool(db, _current_user(db), "track_order", {"order_id": order_id})
    except ServiceError as exc:
        return OrderResult(ok=False, error=_error_payload(exc))


@mcp.tool()
def cancel_order(order_id: str) -> OrderResult:
    """Cancel an order. Only allowed while the order is placed or preparing."""
    try:
        with SessionLocal() as db:
            return call_tool(db, _current_user(db), "cancel_order", {"order_id": order_id})
    except ServiceError as exc:
        return OrderResult(ok=False, error=_error_payload(exc))


# Build the Streamable HTTP ASGI app once; main.py mounts it at the root after REST routes.
mcp_asgi = BearerAuthMiddleware(mcp.streamable_http_app())
