from sqlalchemy import func, select

from app.models import Dish, Restaurant, User
from app.security import verify_password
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


def test_seed_creates_demo_user_for_judges(db):
    # Demo user is created by seed so judges can log in without signup.
    demo = db.query(User).filter(User.email == "demo@twiggy.local").one()
    assert demo.id == "demo-user-001"
    assert demo.city == "Bengaluru"
    assert demo.diet == "veg"
    assert demo.allergens == ["peanut"]
    assert demo.default_budget == 500.0
    assert demo.address == "12 MG Road, Bengaluru"
    assert verify_password("demo1234", demo.password_hash)
