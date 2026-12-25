from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OrderStatus = Literal["placed", "preparing", "out_for_delivery", "delivered", "cancelled"]


class ErrorInfo(BaseModel):
    code: str
    message: str


class DishView(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: float
    prep_minutes: int
    rating: float
    # Guardrail flags for the current user; orderable is false when either blocks the dish.
    allergen_flags: list[str] = Field(default_factory=list)
    diet_ok: bool = True
    orderable: bool = True


class RestaurantHit(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    eta_minutes: int | None = None
    distance_km: float | None = None
    matching_dish_count: int = 0
    allergen_flags: list[str] = Field(default_factory=list)


class SearchRestaurantsResult(BaseModel):
    ok: bool = True
    error: ErrorInfo | None = None
    restaurants: list[RestaurantHit] = Field(default_factory=list)


class MenuResult(BaseModel):
    ok: bool = True
    error: ErrorInfo | None = None
    restaurant: RestaurantHit | None = None
    dishes: list[DishView] = Field(default_factory=list)


class CartItemView(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: float
    line_total: float
    allergen_flags: list[str] = Field(default_factory=list)
    diet_ok: bool = True
    orderable: bool = True


class CartResult(BaseModel):
    ok: bool = True
    error: ErrorInfo | None = None
    cart_id: str | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    is_open: bool | None = None
    items: list[CartItemView] = Field(default_factory=list)
    item_count: int = 0
    total: float = 0.0


class PreviewResult(BaseModel):
    ok: bool = True
    error: ErrorInfo | None = None
    confirmation_id: str | None = None
    cart_id: str | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartItemView] = Field(default_factory=list)
    total: float = 0.0
    address: str | None = None
    eta_minutes: int | None = None
    expires_at: datetime | None = None
    requires_high_value_confirm: bool = False


class OrderResult(BaseModel):
    ok: bool = True
    error: ErrorInfo | None = None
    order_id: str | None = None
    status: OrderStatus | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartItemView] = Field(default_factory=list)
    total: float = 0.0
    eta_minutes: int | None = None
    remaining_minutes: int | None = None
    address: str | None = None
    created_at: datetime | None = None


class OrderSummary(BaseModel):
    order_id: str
    status: OrderStatus
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    total: float
    eta_minutes: int | None = None
    remaining_minutes: int | None = None
    created_at: datetime | None = None


class OrdersResult(BaseModel):
    ok: bool = True
    error: ErrorInfo | None = None
    orders: list[OrderSummary] = Field(default_factory=list)
