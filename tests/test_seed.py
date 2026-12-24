from sqlalchemy import func, select

from app.models import Dish, Restaurant
from app.seed import seed


def test_seed_counts_and_ids(db):
    assert db.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert db.scalar(select(func.count()).select_from(Dish)) == 3000

    per_restaurant = db.execute(
        select(Dish.restaurant_id, func.count()).group_by(Dish.restaurant_id)
    ).all()
    assert len(per_restaurant) == 120
    assert {count for _, count in per_restaurant} == {25}

    assert db.get(Restaurant, "R001") is not None
    assert db.get(Dish, "D0001") is not None


def test_seed_preserves_allergens_and_foreign_keys(db):
    dish = db.get(Dish, "D0003")
    assert dish.allergens == ["gluten", "tree_nut"]
    assert dish.restaurant_id == "R001"

    restaurant_ids = set(db.scalars(select(Restaurant.id)).all())
    dish_restaurant_ids = set(db.scalars(select(Dish.restaurant_id)).all())
    assert dish_restaurant_ids <= restaurant_ids


def test_seed_is_idempotent(db):
    before = (
        db.scalar(select(func.count()).select_from(Restaurant)),
        db.scalar(select(func.count()).select_from(Dish)),
    )
    assert seed() == (120, 3000)
    after = (
        db.scalar(select(func.count()).select_from(Restaurant)),
        db.scalar(select(func.count()).select_from(Dish)),
    )
    assert after == before == (120, 3000)
