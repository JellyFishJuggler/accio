import hashlib

from sqlalchemy import func, select

from app.enums import Diet
from app.models import ApiToken, Dish, User
from app.security import hash_token
from app.services import accounts
from tests.test_commerce import place_simple_order


def test_eval_token_contract(client, db):
    users_before = db.scalar(select(func.count()).select_from(User))
    response = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 300},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"token"}
    token = body["token"]
    assert isinstance(token, str) and len(token) > 20

    assert db.scalar(select(func.count()).select_from(User)) == users_before + 1
    assert hash_token(token) in set(db.scalars(select(ApiToken.token_hash)).all())
    assert hashlib.sha256(token.encode()).hexdigest() == hash_token(token)


def test_eval_token_ignores_unknown_fields_and_uses_defaults(client, db):
    users_before = db.scalar(select(func.count()).select_from(User))
    response = client.post(
        "/api/eval/token",
        json={"diet": "jain", "city": "Mumbai", "user_id": "someone-else", "extra": "ignored"},
    )
    assert response.status_code == 200
    token = response.json()["token"]
    assert db.scalar(select(func.count()).select_from(User)) == users_before + 1

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    profile = me.json()
    assert profile["diet"] == "jain"
    assert profile["allergens"] == []
    assert profile["default_budget"] is None
    assert profile["city"] == "Mumbai"

    user = db.get(User, profile["id"])
    assert user.lat == 19.0760 and user.lng == 72.8777


def test_eval_token_always_creates_fresh_user(client, db):
    payload = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 400}
    first = client.post("/api/eval/token", json=payload).json()["token"]
    second = client.post("/api/eval/token", json=payload).json()["token"]
    assert first != second

    hashes = set(db.scalars(select(ApiToken.token_hash)).all())
    assert {hash_token(first), hash_token(second)} <= hashes

    ids = {
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).json()["id"]
        for t in (first, second)
    }
    assert len(ids) == 2


def test_eval_token_validates_diet_and_city(client):
    assert client.post("/api/eval/token", json={"diet": "halal", "city": "Delhi"}).status_code == 422
    assert client.post("/api/eval/token", json={"diet": "veg", "city": "Jaipur"}).status_code == 422


def test_bearer_auth_rejects_missing_and_invalid_tokens(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401


def test_get_orders_requires_auth_and_is_scoped_per_user(client, db):
    # Create two independent users with one placed order each.
    user1, token1 = accounts.create_eval_user(db, diet=Diet.VEG, allergens=[], city="Bengaluru", budget=None)
    user2, token2 = accounts.create_eval_user(db, diet=Diet.VEG, allergens=[], city="Bengaluru", budget=None)
    dish = db.scalar(select(Dish).where(Dish.veg_type == "veg").limit(1))
    o1 = place_simple_order(db, user1, dish.id)
    place_simple_order(db, user2, dish.id)
    db.expire_all()

    anon = client.get("/api/orders")
    assert anon.status_code == 401

    r1 = client.get("/api/orders", headers={"Authorization": f"Bearer {token1}"})
    assert r1.status_code == 200
    body = r1.json()
    assert body["ok"] is True
    assert [o["order_id"] for o in body["orders"]] == [o1.order_id]
    row = body["orders"][0]
    assert row["restaurant_name"]
    assert "description" not in row
    assert "eta_minutes" in row and "status" in row and "total" in row
