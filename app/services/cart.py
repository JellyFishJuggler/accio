import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.commerce_models import CartItemView, CartResult
from app.errors import ServiceError
from app.guardrails.checks import allergen_flags, check_dish_allowed, diet_allows
from app.models import Cart, CartItem, Confirmation, Dish, utcnow
from app.services.catalog import restaurant_row


def active_cart(db: Session, user_id: str) -> Cart | None:
    return db.scalar(
        select(Cart)
        .where(Cart.user_id == user_id, Cart.status == "active")
        .order_by(Cart.created_at.desc())
    )


def cart_lines(db: Session, cart: Cart) -> list[tuple[CartItem, Dish]]:
    rows = db.execute(
        select(CartItem, Dish)
        .join(Dish, Dish.id == CartItem.dish_id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.id)
    ).all()
    return [(item, dish) for item, dish in rows]


def invalidate_pending_confirmations(db: Session, cart_id: str) -> None:
    pending = db.scalars(
        select(Confirmation).where(
            Confirmation.cart_id == cart_id, Confirmation.status == "pending"
        )
    ).all()
    for confirmation in pending:
        confirmation.status = "invalidated"


def item_view(item: CartItem, dish: Dish, user) -> CartItemView:
    flags = allergen_flags(user.allergens, dish)
    diet_ok = diet_allows(user.diet, dish)
    return CartItemView(
        dish_id=dish.id,
        name=dish.name,
        quantity=item.quantity,
        unit_price=float(dish.price),
        line_total=float(dish.price * item.quantity),
        allergen_flags=flags,
        diet_ok=diet_ok,
        orderable=bool(diet_ok and not flags),
    )


def cart_view(db: Session, user, cart: Cart | None) -> CartResult:
    if cart is None:
        return CartResult(ok=True)
    row = restaurant_row(db, cart.restaurant_id)
    lines = cart_lines(db, cart)
    views = [item_view(item, dish, user) for item, dish in lines]
    return CartResult(
        ok=True,
        cart_id=cart.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=row.name if row is not None else None,
        is_open=bool(row.is_open) if row is not None else None,
        items=views,
        item_count=sum(view.quantity for view in views),
        total=float(sum(view.line_total for view in views)),
    )


def view_cart(db: Session, user) -> CartResult:
    return cart_view(db, user, active_cart(db, user.id))


def add_to_cart(db: Session, user, dish_id: str, quantity: int = 1) -> CartResult:
    if quantity < 1:
        raise ServiceError("INVALID_QUANTITY", "Quantity must be at least 1.")
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise ServiceError("DISH_NOT_FOUND", f"Dish {dish_id} does not exist.")
    row = restaurant_row(db, dish.restaurant_id)
    if row is None:
        raise ServiceError("RESTAURANT_NOT_FOUND", f"Restaurant {dish.restaurant_id} does not exist.")
    if not row.is_open:
        raise ServiceError("RESTAURANT_CLOSED", f"Restaurant {row.name} is closed and cannot take orders.")
    check_dish_allowed(user.diet, user.allergens, dish)

    cart = active_cart(db, user.id)
    if cart is not None and cart.restaurant_id != dish.restaurant_id:
        raise ServiceError(
            "CART_DIFFERENT_RESTAURANT",
            "Your cart has items from another restaurant. One restaurant per cart.",
        )
    now = utcnow()
    if cart is None:
        cart = Cart(
            id=str(uuid.uuid4()),
            user_id=user.id,
            restaurant_id=dish.restaurant_id,
            status="active",
            created_at=now,
            updated_at=now,
        )
        db.add(cart)
        db.flush()

    item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
    )
    if item is None:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))
    else:
        item.quantity += quantity
    cart.updated_at = now
    # Any cart change invalidates an earlier preview.
    invalidate_pending_confirmations(db, cart.id)
    db.commit()
    return cart_view(db, user, cart)


def remove_from_cart(db: Session, user, dish_id: str) -> CartResult:
    # Not an MCP tool: used by the agent to swap items and by the web cart panel.
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise ServiceError("DISH_NOT_FOUND", f"Dish {dish_id} does not exist.")
    cart = active_cart(db, user.id)
    item = None
    if cart is not None:
        item = db.scalar(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
        )
    if cart is None or item is None:
        raise ServiceError("ITEM_NOT_IN_CART", f"Dish {dish.id} is not in your cart.")
    db.delete(item)
    cart.updated_at = utcnow()
    invalidate_pending_confirmations(db, cart.id)
    db.commit()
    return cart_view(db, user, cart)
