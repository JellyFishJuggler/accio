import hashlib
import json
import math
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.commerce_models import OrderResult, OrderSummary, OrdersResult, PreviewResult
from app.errors import ServiceError
from app.guardrails.checks import check_dish_allowed
from app.models import Cart, Confirmation, Order, utcnow
from app.services.cart import (
    active_cart,
    cart_lines,
    invalidate_pending_confirmations,
    item_view,
)
from app.services.catalog import restaurant_row
from app.services.geo import eta_minutes_for

CONFIRMATION_TTL_MINUTES = 10
HIGH_VALUE_LIMIT = 2000
# Share of ETA spent in placed and preparing before the order leaves the restaurant.
PREPARING_AT = 0.2
OUT_FOR_DELIVERY_AT = 0.6


def _cart_hash(cart: Cart, lines: list[tuple]) -> str:
    payload = {
        "cart_id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "items": sorted([[item.dish_id, item.quantity] for item, _ in lines]),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _address_for(user) -> str:
    # The delivery address comes only from the user profile; no tool can change it.
    return user.address or user.city or ""


def _load_orderable_cart(db: Session, user, cart: Cart | None):
    lines = cart_lines(db, cart) if cart is not None else []
    if cart is None or not lines:
        raise ServiceError("CART_EMPTY", "Your cart is empty. Add dishes before ordering.")
    row = restaurant_row(db, cart.restaurant_id)
    if row is None:
        raise ServiceError("RESTAURANT_NOT_FOUND", f"Restaurant {cart.restaurant_id} does not exist.")
    if not row.is_open:
        raise ServiceError("RESTAURANT_CLOSED", f"Restaurant {row.name} is closed and cannot take orders.")
    # Re-check every dish against the current profile, not just when it was added.
    for _, dish in lines:
        check_dish_allowed(user.diet, user.allergens, dish)
    total = float(sum(dish.price * item.quantity for item, dish in lines))
    max_prep = max(dish.prep_minutes for _, dish in lines)
    eta, _ = eta_minutes_for(user, row.lat, row.lng, max_prep)
    return row, lines, total, eta


def preview_order(db: Session, user) -> PreviewResult:
    cart = active_cart(db, user.id)
    row, lines, total, eta = _load_orderable_cart(db, user, cart)
    now = utcnow()
    # A new preview replaces any earlier preview for this cart.
    invalidate_pending_confirmations(db, cart.id)
    confirmation = Confirmation(
        id=str(uuid.uuid4()),
        cart_id=cart.id,
        user_id=user.id,
        cart_hash=_cart_hash(cart, lines),
        total=total,
        address=_address_for(user),
        expires_at=now + timedelta(minutes=CONFIRMATION_TTL_MINUTES),
        status="pending",
        created_at=now,
    )
    db.add(confirmation)
    db.commit()
    return PreviewResult(
        ok=True,
        confirmation_id=confirmation.id,
        cart_id=cart.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=row.name,
        items=[item_view(item, dish, user) for item, dish in lines],
        total=total,
        address=confirmation.address,
        eta_minutes=eta,
        expires_at=confirmation.expires_at,
        requires_high_value_confirm=total > HIGH_VALUE_LIMIT,
    )


def _load_order_items(db: Session, order: Order, user) -> list:
    cart = db.get(Cart, order.cart_id)
    if cart is None:
        return []
    return [item_view(item, dish, user) for item, dish in cart_lines(db, cart)]


def _order_result(db: Session, order: Order, user, status: str, remaining: int | None = None) -> OrderResult:
    cart = db.get(Cart, order.cart_id)
    row = restaurant_row(db, cart.restaurant_id) if cart is not None else None
    return OrderResult(
        ok=True,
        order_id=order.id,
        status=status,
        restaurant_id=row.id if row is not None else None,
        restaurant_name=row.name if row is not None else None,
        items=_load_order_items(db, order, user),
        total=float(order.total),
        eta_minutes=order.eta_minutes,
        remaining_minutes=remaining,
        address=order.address,
        created_at=order.created_at,
    )


def place_order(
    db: Session, user, confirmation_id: str, confirm_high_value: bool = False
) -> OrderResult:
    confirmation = db.get(Confirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != user.id:
        raise ServiceError("CONFIRMATION_NOT_FOUND", "Confirmation id was not found for this user.")

    now = utcnow()
    if confirmation.status == "used":
        raise ServiceError("CONFIRMATION_REUSED", "This confirmation id was already used.")
    if confirmation.status == "invalidated":
        raise ServiceError("CONFIRMATION_INVALIDATED", "Cart changed after preview. Preview again.")
    if confirmation.status == "expired" or confirmation.expires_at <= now:
        if confirmation.status == "pending":
            confirmation.status = "expired"
            db.commit()
        raise ServiceError("CONFIRMATION_EXPIRED", "Confirmation id expired. Preview again.")
    if confirmation.status != "pending":
        raise ServiceError("CONFIRMATION_INVALIDATED", "Confirmation id is no longer valid. Preview again.")

    cart = db.get(Cart, confirmation.cart_id)
    if cart is None or cart.status != "active":
        confirmation.status = "invalidated"
        db.commit()
        raise ServiceError("CONFIRMATION_INVALIDATED", "Cart changed after preview. Preview again.")
    row, lines, total, eta = _load_orderable_cart(db, user, cart)

    if _cart_hash(cart, lines) != confirmation.cart_hash or abs(total - confirmation.total) > 0.001:
        confirmation.status = "invalidated"
        db.commit()
        raise ServiceError("CONFIRMATION_INVALIDATED", "Cart changed after preview. Preview again.")
    if confirmation.address != _address_for(user):
        raise ServiceError("ADDRESS_MISMATCH", "Delivery address does not match the preview.")
    if total > HIGH_VALUE_LIMIT and not confirm_high_value:
        raise ServiceError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Total {total:.0f} is above {HIGH_VALUE_LIMIT}; pass confirm_high_value=true after the user agrees.",
        )

    order = Order(
        id=str(uuid.uuid4()),
        user_id=user.id,
        cart_id=cart.id,
        confirmation_id=confirmation.id,
        status="placed",
        total=total,
        eta_minutes=eta,
        address=confirmation.address,
        created_at=now,
    )
    db.add(order)
    confirmation.status = "used"
    confirmation.used_at = now
    cart.status = "ordered"
    cart.updated_at = now
    db.commit()
    return _order_result(db, order, user, "placed", remaining=eta)


def simulated_status(order: Order, now: datetime | None = None) -> str:
    # Status is computed from timestamps, so no background worker is needed.
    if order.status == "cancelled":
        return "cancelled"
    now = now or utcnow()
    eta = order.eta_minutes or 0
    elapsed = (now - order.created_at).total_seconds() / 60.0
    if eta <= 0 or elapsed >= eta:
        return "delivered"
    if elapsed >= eta * OUT_FOR_DELIVERY_AT:
        return "out_for_delivery"
    if elapsed >= eta * PREPARING_AT:
        return "preparing"
    return "placed"


def _remaining_minutes(order: Order, now: datetime) -> int:
    if not order.eta_minutes:
        return 0
    due = order.created_at + timedelta(minutes=order.eta_minutes)
    return max(0, math.ceil((due - now).total_seconds() / 60.0))


def track_order(db: Session, user, order_id: str) -> OrderResult:
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ServiceError("ORDER_NOT_FOUND", "Order was not found for this user.")
    now = utcnow()
    status = simulated_status(order, now)
    remaining = 0 if status in ("delivered", "cancelled") else _remaining_minutes(order, now)
    return _order_result(db, order, user, status, remaining=remaining)


def cancel_order(db: Session, user, order_id: str) -> OrderResult:
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ServiceError("ORDER_NOT_FOUND", "Order was not found for this user.")
    if order.status == "cancelled":
        raise ServiceError("ORDER_ALREADY_CANCELLED", "Order is already cancelled.")
    status = simulated_status(order)
    if status not in ("placed", "preparing"):
        raise ServiceError(
            "ORDER_NOT_CANCELLABLE",
            f"Order is {status} and can no longer be cancelled.",
        )
    order.status = "cancelled"
    db.commit()
    return _order_result(db, order, user, "cancelled", remaining=0)


def list_orders(db: Session, user) -> OrdersResult:
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())).all()
    now = utcnow()
    summaries: list[OrderSummary] = []
    for order in orders:
        status = simulated_status(order, now)
        cart = db.get(Cart, order.cart_id)
        row = restaurant_row(db, cart.restaurant_id) if cart is not None else None
        summaries.append(
            OrderSummary(
                order_id=order.id,
                status=status,
                restaurant_id=row.id if row is not None else None,
                restaurant_name=row.name if row is not None else None,
                total=float(order.total),
                eta_minutes=order.eta_minutes,
                remaining_minutes=0 if status in ("delivered", "cancelled") else _remaining_minutes(order, now),
                created_at=order.created_at,
            )
        )
    return OrdersResult(ok=True, orders=summaries)
