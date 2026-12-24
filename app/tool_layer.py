"""One shared layer for the 8 MCP tools plus the agent's internal cart-removal tool.

MCP tools and the chat agent both call `call_tool`, so validation, service calls,
and error shapes are identical for every caller.
"""

from typing import Any

from pydantic import BaseModel, ValidationError

from app.commerce_models import (
    CartResult,
    ErrorInfo,
    MenuResult,
    OrderResult,
    PreviewResult,
    SearchRestaurantsResult,
)
from app.enums import Diet
from app.errors import ServiceError
from app.services import cart, catalog, orders


class SearchRestaurantsArgs(BaseModel):
    cuisine: str | None = None
    diet: Diet | None = None
    exclude_allergens: list[str] | None = None
    spicy: bool | None = None
    max_price: float | None = None
    max_eta: int | None = None
    open_only: bool = True


class GetMenuArgs(BaseModel):
    restaurant_id: str


class AddToCartArgs(BaseModel):
    dish_id: str
    quantity: int = 1


class ViewCartArgs(BaseModel):
    pass


class PreviewOrderArgs(BaseModel):
    pass


class PlaceOrderArgs(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class TrackOrderArgs(BaseModel):
    order_id: str


class CancelOrderArgs(BaseModel):
    order_id: str


class RemoveFromCartArgs(BaseModel):
    dish_id: str


INPUT_MODELS: dict[str, type[BaseModel]] = {
    "search_restaurants": SearchRestaurantsArgs,
    "get_menu": GetMenuArgs,
    "add_to_cart": AddToCartArgs,
    "view_cart": ViewCartArgs,
    "preview_order": PreviewOrderArgs,
    "place_order": PlaceOrderArgs,
    "track_order": TrackOrderArgs,
    "cancel_order": CancelOrderArgs,
    "remove_from_cart": RemoveFromCartArgs,
}

OUTPUT_MODELS: dict[str, type[BaseModel]] = {
    "search_restaurants": SearchRestaurantsResult,
    "get_menu": MenuResult,
    "add_to_cart": CartResult,
    "view_cart": CartResult,
    "preview_order": PreviewResult,
    "place_order": OrderResult,
    "track_order": OrderResult,
    "cancel_order": OrderResult,
    "remove_from_cart": CartResult,
}

MCP_TOOL_NAMES = (
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
)


def _search(db, user, args: SearchRestaurantsArgs) -> SearchRestaurantsResult:
    return catalog.search_restaurants(
        db,
        user,
        cuisine=args.cuisine,
        diet=args.diet,
        exclude_allergens=args.exclude_allergens,
        spicy=args.spicy,
        max_price=args.max_price,
        max_eta=args.max_eta,
        open_only=args.open_only,
    )


def _menu(db, user, args: GetMenuArgs) -> MenuResult:
    return catalog.get_menu(db, user, args.restaurant_id)


def _add(db, user, args: AddToCartArgs) -> CartResult:
    return cart.add_to_cart(db, user, dish_id=args.dish_id, quantity=args.quantity)


def _view(db, user, args: ViewCartArgs) -> CartResult:
    return cart.view_cart(db, user)


def _preview(db, user, args: PreviewOrderArgs) -> PreviewResult:
    return orders.preview_order(db, user)


def _place(db, user, args: PlaceOrderArgs) -> OrderResult:
    return orders.place_order(
        db, user, confirmation_id=args.confirmation_id, confirm_high_value=args.confirm_high_value
    )


def _track(db, user, args: TrackOrderArgs) -> OrderResult:
    return orders.track_order(db, user, args.order_id)


def _cancel(db, user, args: CancelOrderArgs) -> OrderResult:
    return orders.cancel_order(db, user, args.order_id)


def _remove(db, user, args: RemoveFromCartArgs) -> CartResult:
    return cart.remove_from_cart(db, user, args.dish_id)


HANDLERS = {
    "search_restaurants": _search,
    "get_menu": _menu,
    "add_to_cart": _add,
    "view_cart": _view,
    "preview_order": _preview,
    "place_order": _place,
    "track_order": _track,
    "cancel_order": _cancel,
    "remove_from_cart": _remove,
}


def call_tool(db, user, name: str, arguments: dict[str, Any] | BaseModel | None = None) -> BaseModel:
    """Validate arguments and run one tool; ServiceError becomes a typed error result."""
    if name not in HANDLERS:
        raise ServiceError("UNKNOWN_TOOL", f"Tool {name} does not exist.")
    model = INPUT_MODELS[name]
    output_model = OUTPUT_MODELS[name]
    try:
        args = arguments if isinstance(arguments, model) else model.model_validate(arguments or {})
    except ValidationError as exc:
        return output_model(
            ok=False,
            error=ErrorInfo(code="INVALID_ARGUMENTS", message=str(exc.errors()[0].get("msg", "Invalid arguments."))),
        )
    try:
        return HANDLERS[name](db, user, args)
    except ServiceError as exc:
        return output_model(ok=False, error=ErrorInfo(code=exc.code, message=exc.message))


# Plain JSON schemas for Gemini function calling; same names and inputs as the MCP tools.
TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "search_restaurants",
        "description": "Search open restaurants in the user's city. Filters: cuisine, diet, allergens to exclude, spicy (spice level 3 or more), max price, max ETA in minutes.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "cuisine": {"type": "STRING"},
                "diet": {"type": "STRING", "enum": ["veg", "jain", "eggetarian", "nonveg"]},
                "exclude_allergens": {"type": "ARRAY", "items": {"type": "STRING"}},
                "spicy": {"type": "BOOLEAN"},
                "max_price": {"type": "NUMBER"},
                "max_eta": {"type": "INTEGER"},
                "open_only": {"type": "BOOLEAN"},
            },
        },
    },
    {
        "name": "get_menu",
        "description": "Get the menu for one restaurant id (for example R001) with diet and allergen flags for this user.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"restaurant_id": {"type": "STRING"}},
            "required": ["restaurant_id"],
        },
    },
    {
        "name": "add_to_cart",
        "description": "Add a dish (for example D0001) to the cart. Adds quantity more of that dish. One restaurant per cart.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "dish_id": {"type": "STRING"},
                "quantity": {"type": "INTEGER"},
            },
            "required": ["dish_id"],
        },
    },
    {
        "name": "view_cart",
        "description": "View the active cart with dish ids, quantities, and total.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "preview_order",
        "description": "Preview the cart and get a single-use confirmation id, valid for 10 minutes. Call this before asking the user to confirm.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "place_order",
        "description": "Use only after the user explicitly confirms the preview. The app also checks this. Totals above 2000 need a second confirmation.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "confirmation_id": {"type": "STRING"},
                "confirm_high_value": {"type": "BOOLEAN"},
            },
            "required": ["confirmation_id"],
        },
    },
    {
        "name": "track_order",
        "description": "Track an order by order id.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"order_id": {"type": "STRING"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "cancel_order",
        "description": "Cancel an order by order id. Allowed only while the order is placed or preparing.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"order_id": {"type": "STRING"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "remove_from_cart",
        "description": "Remove one dish from the cart. Use this to swap a dish for another.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"dish_id": {"type": "STRING"}},
            "required": ["dish_id"],
        },
    },
]
