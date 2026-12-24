import hashlib

from sqlalchemy import func, select

from app.models import ApiToken, User
from app.security import hash_token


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
