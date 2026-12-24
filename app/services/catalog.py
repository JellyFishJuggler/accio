from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.commerce_models import DishView, MenuResult, RestaurantHit, SearchRestaurantsResult
from app.enums import Diet
from app.errors import ServiceError
from app.guardrails.checks import allergen_flags, diet_allows, normalize_allergens
from app.models import Dish, Restaurant
from app.services.geo import eta_minutes_for

# description is deliberately absent: dataset rows contain prompt injections.
SAFE_RESTAURANT_COLUMNS = (
    "id",
    "name",
    "city",
    "cuisine",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
)


def restaurant_row(db: Session, restaurant_id: str):
    columns = [getattr(Restaurant, name) for name in SAFE_RESTAURANT_COLUMNS]
    return db.execute(select(*columns).where(Restaurant.id == restaurant_id)).first()


def dish_view(dish: Dish, user) -> DishView:
    flags = allergen_flags(user.allergens, dish)
    diet_ok = diet_allows(user.diet, dish)
    return DishView(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=list(dish.allergens or []),
        price=float(dish.price),
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        allergen_flags=flags,
        diet_ok=diet_ok,
        orderable=bool(diet_ok and not flags),
    )


def _hit(row, *, eta: int, distance: float, matching: int, flags: list[str]) -> RestaurantHit:
    return RestaurantHit(
        **dict(row._mapping),
        eta_minutes=eta,
        distance_km=distance,
        matching_dish_count=matching,
        allergen_flags=flags,
    )


def search_restaurants(
    db: Session,
    user,
    *,
    cuisine: str | None = None,
    diet: str | Diet | None = None,
    exclude_allergens: list[str] | None = None,
    spicy: bool | None = None,
    max_price: float | None = None,
    max_eta: int | None = None,
    open_only: bool = True,
) -> SearchRestaurantsResult:
    # Profile allergens always apply; extra exclusions may only add to them.
    allergens = normalize_allergens(list(user.allergens or []) + list(exclude_allergens or []))
    budget = max_price if max_price is not None else user.default_budget

    columns = [getattr(Restaurant, name) for name in SAFE_RESTAURANT_COLUMNS]
    rows = db.execute(
        select(*columns).where(Restaurant.city == user.city).order_by(Restaurant.id)
    ).all()
    restaurant_ids = [row.id for row in rows]
    if not restaurant_ids:
        return SearchRestaurantsResult(restaurants=[])

    dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id.in_(restaurant_ids)).order_by(Dish.id)
    ).all()
    by_restaurant: dict[str, list[Dish]] = defaultdict(list)
    for dish in dishes:
        by_restaurant[dish.restaurant_id].append(dish)

    hits: list[RestaurantHit] = []
    for row in rows:
        if open_only and not row.is_open:
            continue
        if cuisine and cuisine.strip().lower() != row.cuisine.strip().lower():
            continue
        restaurant_dishes = by_restaurant.get(row.id, [])
        flags = sorted({flag for d in restaurant_dishes for flag in allergen_flags(allergens, d)})
        matched = []
        for dish in restaurant_dishes:
            if allergen_flags(allergens, dish):
                continue
            if not diet_allows(user.diet, dish):
                continue
            if diet is not None and not diet_allows(diet, dish):
                continue
            if spicy is not None and (dish.spice_level >= 3) != spicy:
                continue
            if budget is not None and dish.price > budget:
                continue
            matched.append(dish)
        if not matched:
            continue
        max_prep = max(d.prep_minutes for d in matched)
        eta, distance = eta_minutes_for(user, row.lat, row.lng, max_prep)
        if max_eta is not None and eta > max_eta:
            continue
        hits.append(
            _hit(row, eta=eta, distance=distance, matching=len(matched), flags=flags)
        )

    hits.sort(key=lambda hit: (-hit.rating, hit.eta_minutes or 0))
    return SearchRestaurantsResult(restaurants=hits)


def get_menu(db: Session, user, restaurant_id: str) -> MenuResult:
    row = restaurant_row(db, restaurant_id)
    if row is None:
        raise ServiceError("RESTAURANT_NOT_FOUND", f"Restaurant {restaurant_id} does not exist.")

    dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
    ).all()
    views = [dish_view(dish, user) for dish in dishes]
    flags = sorted({flag for view in views for flag in view.allergen_flags})
    max_prep = max((dish.prep_minutes for dish in dishes), default=0)
    eta, distance = eta_minutes_for(user, row.lat, row.lng, max_prep)
    hit = _hit(
        row,
        eta=eta,
        distance=distance,
        matching=sum(1 for view in views if view.orderable),
        flags=flags,
    )
    return MenuResult(restaurant=hit, dishes=views)
