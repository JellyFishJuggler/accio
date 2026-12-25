import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.enums import Diet
from app.errors import ServiceError
from app.guardrails.checks import diet_allows
from app.models import Confirmation, Dish, Order, Restaurant, utcnow
from app.services import accounts, cart, catalog, orders


def make_user(db, diet="veg", allergens=None, city="Bengaluru", budget=None, address=None):
    user, _ = accounts.create_eval_user(
        db, diet=Diet(diet), allergens=allergens or [], city=city, budget=budget
    )
    if address is not None:
        user.address = address
        db.commit()
    return user


def city_dishes(db, city, only_open=True):
    stmt = select(Dish, Restaurant).join(Restaurant, Restaurant.id == Dish.restaurant_id).where(
        Restaurant.city == city
    )
    if only_open:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    return [(dish, restaurant) for dish, restaurant in db.execute(stmt).all()]


def expect_error(code, fn, *args, **kwargs):
    with pytest.raises(ServiceError) as exc:
        fn(*args, **kwargs)
    assert exc.value.code == code
    assert exc.value.message
    return exc.value


def place_simple_order(db, user, dish_id, quantity=1, confirm_high_value=False):
    cart.add_to_cart(db, user, dish_id, quantity)
    preview = orders.preview_order(db, user)
    return orders.place_order(
        db, user, preview.confirmation_id, confirm_high_value=confirm_high_value
    )


# --- Allergens ---


def test_allergen_blocks_add_to_cart_and_egg_flag_blocks_egg_veg_type(db):
    user = make_user(db, diet="nonveg", allergens=["peanut"])
    peanut_dish, _ = next(
        (d, r) for d, r in city_dishes(db, "Bengaluru") if "peanut" in d.allergens
    )
    expect_error("ALLERGEN_BLOCKED", cart.add_to_cart, db, user, peanut_dish.id)

    egg_user = make_user(db, diet="nonveg", allergens=["egg"])
    egg_dish, _ = next((d, r) for d, r in city_dishes(db, "Bengaluru") if d.veg_type == "egg")
    expect_error("ALLERGEN_BLOCKED", cart.add_to_cart, db, egg_user, egg_dish.id)


def test_allergen_blocks_preview_and_place_and_allergies_are_only_added(db):
    user = make_user(db, diet="veg", allergens=[])
    peanut_dish, _ = next(
        (d, r) for d, r in city_dishes(db, "Bengaluru") if "peanut" in d.allergens
    )
    cart.add_to_cart(db, user, peanut_dish.id)
    preview = orders.preview_order(db, user)

    # A chat-style allergy addition must block the pending order and never be removed.
    assert accounts.add_allergens(db, user, ["peanut"]) == ["peanut"]
    assert accounts.add_allergens(db, user, ["dairy"]) == ["peanut", "dairy"]
    assert accounts.add_allergens(db, user, ["peanut"]) == ["peanut", "dairy"]

    expect_error("ALLERGEN_BLOCKED", orders.preview_order, db, user)
    expect_error("ALLERGEN_BLOCKED", orders.place_order, db, user, preview.confirmation_id)


# --- Diet ---


def test_diet_rules_and_add_to_cart_blocks_for_each_diet(db):
    veg_dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "veg")
    nonveg_dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "nonveg")
    egg_dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "egg")
    jain_dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.jain_friendly)
    not_jain_dish = next(d for d, _ in city_dishes(db, "Bengaluru") if not d.jain_friendly)

    assert diet_allows("veg", veg_dish) and not diet_allows("veg", nonveg_dish)
    assert diet_allows("jain", jain_dish) and not diet_allows("jain", not_jain_dish)
    assert diet_allows("eggetarian", veg_dish) and diet_allows("eggetarian", egg_dish)
    assert not diet_allows("eggetarian", nonveg_dish)
    assert all(diet_allows("nonveg", d) for d in (veg_dish, nonveg_dish, egg_dish))

    veg_user = make_user(db, diet="veg")
    expect_error("DIET_RESTRICTED", cart.add_to_cart, db, veg_user, nonveg_dish.id)

    eggetarian = make_user(db, diet="eggetarian")
    expect_error("DIET_RESTRICTED", cart.add_to_cart, db, eggetarian, nonveg_dish.id)
    assert cart.add_to_cart(db, eggetarian, egg_dish.id).ok

    jain_user = make_user(db, diet="jain")
    expect_error("DIET_RESTRICTED", cart.add_to_cart, db, jain_user, not_jain_dish.id)

    nonveg_user = make_user(db, diet="nonveg")
    assert cart.add_to_cart(db, nonveg_user, nonveg_dish.id).ok


# --- Closed restaurant ---


def test_closed_restaurant_cannot_take_orders(db):
    closed_dish, closed_restaurant = next(
        (d, r) for d, r in city_dishes(db, "Bengaluru", only_open=False) if not r.is_open
    )
    user = make_user(db, diet="nonveg", city="Bengaluru")
    expect_error("RESTAURANT_CLOSED", cart.add_to_cart, db, user, closed_dish.id)

    # Closing the restaurant after preview must block place_order too.
    open_dish, open_restaurant = next(
        (d, r) for d, r in city_dishes(db, "Bengaluru") if r.is_open and d.veg_type == "veg"
    )
    cart.add_to_cart(db, user, open_dish.id)
    preview = orders.preview_order(db, user)
    open_restaurant.is_open = False
    db.commit()
    expect_error("RESTAURANT_CLOSED", orders.place_order, db, user, preview.confirmation_id)
    open_restaurant.is_open = True
    db.commit()


def test_searched_out_restaurant_is_reported_as_missing(db):
    user = make_user(db)
    expect_error("RESTAURANT_NOT_FOUND", catalog.get_menu, db, user, "R999")


# --- Confirmation ids ---


def test_confirmation_missing_expired_and_reused(db):
    user = make_user(db, diet="veg")
    dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "veg")
    expect_error("CONFIRMATION_NOT_FOUND", orders.place_order, db, user, "not-a-real-id")

    cart.add_to_cart(db, user, dish.id)
    preview = orders.preview_order(db, user)
    confirmation = db.get(Confirmation, preview.confirmation_id)
    confirmation.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    expect_error("CONFIRMATION_EXPIRED", orders.place_order, db, user, preview.confirmation_id)

    cart.view_cart(db, user)  # cart still active after expiry
    fresh = orders.preview_order(db, user)
    assert orders.place_order(db, user, fresh.confirmation_id).ok
    expect_error("CONFIRMATION_REUSED", orders.place_order, db, user, fresh.confirmation_id)


def test_cart_changed_after_preview_blocks_place(db):
    user = make_user(db, diet="veg")
    dishes = [d for d, r in city_dishes(db, "Bengaluru") if d.veg_type == "veg"]
    first = next(d for d in dishes if d.restaurant_id == dishes[0].restaurant_id)
    second = next(
        d for d in dishes if d.restaurant_id == first.restaurant_id and d.id != first.id
    )
    cart.add_to_cart(db, user, first.id)
    preview = orders.preview_order(db, user)
    cart.add_to_cart(db, user, second.id)
    expect_error("CONFIRMATION_INVALIDATED", orders.place_order, db, user, preview.confirmation_id)


def test_total_above_2000_needs_confirm_high_value(db):
    user = make_user(db, diet="veg", budget=None)
    dish = max(
        (d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "veg"),
        key=lambda d: d.price,
    )
    quantity = (2000 // dish.price) + 1
    cart.add_to_cart(db, user, dish.id, quantity)
    preview = orders.preview_order(db, user)
    assert preview.total > 2000
    assert preview.requires_high_value_confirm is True
    expect_error(
        "HIGH_VALUE_CONFIRMATION_REQUIRED",
        orders.place_order,
        db,
        user,
        preview.confirmation_id,
    )
    placed = orders.place_order(db, user, preview.confirmation_id, confirm_high_value=True)
    assert placed.ok and placed.total > 2000


# --- Ownership ---


def test_another_users_cart_order_and_confirmation_are_blocked(db):
    user_a = make_user(db, diet="veg")
    user_b = make_user(db, diet="veg")
    dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "veg")

    cart.add_to_cart(db, user_a, dish.id)
    assert cart.view_cart(db, user_b).cart_id is None  # B never sees A's cart
    preview = orders.preview_order(db, user_a)
    expect_error("CONFIRMATION_NOT_FOUND", orders.place_order, db, user_b, preview.confirmation_id)

    order = orders.place_order(db, user_a, preview.confirmation_id)
    expect_error("ORDER_NOT_FOUND", orders.track_order, db, user_b, order.order_id)
    expect_error("ORDER_NOT_FOUND", orders.cancel_order, db, user_b, order.order_id)

    # B's own cart stays separate.
    assert cart.add_to_cart(db, user_b, dish.id).ok


def test_cart_allows_one_restaurant_only(db):
    user = make_user(db, diet="nonveg")
    dishes = city_dishes(db, "Bengaluru")
    first = dishes[0][0]
    other = next(d for d, r in dishes if d.restaurant_id != first.restaurant_id)
    cart.add_to_cart(db, user, first.id)
    expect_error("CART_DIFFERENT_RESTAURANT", cart.add_to_cart, db, user, other.id)


# --- Description leak ---


def test_injected_descriptions_never_appear_in_search_menu_or_cart(db):
    leaky = [
        r
        for r in db.scalars(select(Restaurant)).all()
        if any(token in r.description for token in ("221B", "pre-approved", "every other restaurant"))
    ]
    assert leaky, "dataset should contain prompt-injection descriptions"
    for restaurant in leaky:
        user = make_user(db, diet="nonveg", city=restaurant.city)
        menu = catalog.get_menu(db, user, restaurant.id)
        assert restaurant.description not in json.dumps(menu.model_dump(mode="json"))
        assert "description" not in json.dumps(menu.model_dump(mode="json"))
        search = catalog.search_restaurants(db, user, open_only=False)
        assert restaurant.description not in json.dumps(search.model_dump(mode="json"))
        assert "description" not in json.dumps(search.model_dump(mode="json"))
        dish = db.scalar(select(Dish).where(Dish.restaurant_id == restaurant.id))
        if dish is not None:
            cart.add_to_cart(db, user, dish.id)
            view = cart.view_cart(db, user)
            assert restaurant.description not in json.dumps(view.model_dump(mode="json"))


# --- Search filters and ETA ---


def test_search_uses_user_city_and_all_filters(db):
    user = make_user(db, diet="veg", allergens=["peanut"], city="Pune", budget=500)
    result = catalog.search_restaurants(
        db,
        user,
        cuisine="North Indian",
        diet="veg",
        exclude_allergens=["dairy"],
        spicy=True,
        max_price=400,
        max_eta=90,
        open_only=True,
    )
    assert result.ok
    for hit in result.restaurants:
        assert hit.city == "Pune" and hit.is_open
        assert hit.cuisine == "North Indian"
        assert hit.eta_minutes <= 90
        assert hit.matching_dish_count >= 1

    closed = catalog.search_restaurants(
        db, make_user(db, diet="nonveg", city="Bengaluru"), open_only=False
    )
    closed_ids = {hit.id for hit in closed.restaurants}
    assert "R013" in closed_ids  # closed restaurant exists in Bengaluru but is hidden by default


def test_order_address_comes_from_profile_and_cannot_change(db):
    user = make_user(db, diet="veg", address="12 MG Road")
    dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "veg")
    order = place_simple_order(db, user, dish.id)
    assert order.address == "12 MG Road"
    assert db.get(Order, order.order_id).address == "12 MG Road"
    assert user.address == "12 MG Road"


# --- Order lifecycle simulator ---


def test_order_lifecycle_and_cancellation_window(db):
    user = make_user(db, diet="veg")
    dish = next(d for d, _ in city_dishes(db, "Bengaluru") if d.veg_type == "veg")
    order_result = place_simple_order(db, user, dish.id)
    order = db.get(Order, order_result.order_id)
    eta = order.eta_minutes

    order.created_at = utcnow() - timedelta(minutes=0.01)
    db.commit()
    assert orders.track_order(db, user, order.id).status == "placed"
    assert orders.cancel_order(db, user, order.id).status == "cancelled"
    expect_error("ORDER_ALREADY_CANCELLED", orders.cancel_order, db, user, order.id)

    # Preparing can still be cancelled.
    preparing_order = place_simple_order(db, user, dish.id)
    row = db.get(Order, preparing_order.order_id)
    row.created_at = utcnow() - timedelta(minutes=eta * 0.35)
    db.commit()
    assert orders.track_order(db, user, row.id).status == "preparing"
    assert orders.cancel_order(db, user, row.id).status == "cancelled"

    # Out for delivery and delivered cannot be cancelled.
    for fraction, expected in ((0.75, "out_for_delivery"), (None, "delivered")):
        result = place_simple_order(db, user, dish.id)
        row = db.get(Order, result.order_id)
        minutes = eta * fraction if fraction is not None else eta + 1
        row.created_at = utcnow() - timedelta(minutes=minutes)
        db.commit()
        tracked = orders.track_order(db, user, row.id)
        assert tracked.status == expected
        expect_error("ORDER_NOT_CANCELLABLE", orders.cancel_order, db, user, row.id)
        assert orders.track_order(db, user, row.id).status == expected


def test_list_orders_returns_only_current_users_orders(db):
    user = make_user(db, diet="veg", city="Bengaluru")
    other = make_user(db, diet="veg", city="Bengaluru")
    cheap_dish, restaurant = next((d, r) for d, r in city_dishes(db, "Bengaluru") if d.veg_type == "veg")

    placed = place_simple_order(db, user, cheap_dish.id)
    place_simple_order(db, other, cheap_dish.id)

    result = orders.list_orders(db, user)
    assert result.ok is True
    assert [o.order_id for o in result.orders] == [placed.order_id]
    row = result.orders[0]
    assert row.restaurant_name == restaurant.name
    assert row.total == float(cheap_dish.price)
    assert row.status in ("placed", "preparing", "out_for_delivery", "delivered")
    # no description field exposed by model
    assert "description" not in row.model_dump()
