from sqlalchemy import select

from app.models import User
from app.services.geo import CITY_CENTRES


def test_signup_login_and_profile(client, db):
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "Ada@Example.com",
            "password": "a-strong-password",
            "address": "12 MG Road",
            "city": "Bengaluru",
            "diet": "eggetarian",
            "allergens": ["shellfish"],
            "default_budget": 500,
        },
    )
    assert signup.status_code == 200
    assert set(signup.json()) == {"token"}
    token = signup.json()["token"]

    user = db.scalar(select(User).where(User.email == "ada@example.com"))
    assert user is not None
    assert user.password_hash.startswith("pbkdf2_sha256$")
    assert "a-strong-password" not in user.password_hash
    assert (user.lat, user.lng) == CITY_CENTRES["Bengaluru"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    profile = me.json()
    assert profile["email"] == "ada@example.com"
    assert profile["address"] == "12 MG Road"
    assert profile["city"] == "Bengaluru"
    assert profile["diet"] == "eggetarian"
    assert profile["allergens"] == ["shellfish"]
    assert profile["default_budget"] == 500
    assert "password_hash" not in profile

    login = client.post(
        "/api/auth/login",
        json={"email": "Ada@Example.com", "password": "a-strong-password"},
    )
    assert login.status_code == 200
    assert set(login.json()) == {"token"}
    assert client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {login.json()['token']}"}
    ).status_code == 200


def test_signup_rejects_duplicate_email_and_invalid_city(client):
    body = {
        "email": "repeat@example.com",
        "password": "a-strong-password",
        "address": "1 Main St",
        "city": "Delhi",
        "diet": "nonveg",
        "allergens": [],
        "default_budget": 600,
    }
    assert client.post("/api/auth/signup", json=body).status_code == 200
    assert client.post("/api/auth/signup", json={**body, "email": "REPEAT@example.com"}).status_code == 409
    assert client.post("/api/auth/signup", json={**body, "city": "Jaipur"}).status_code == 422
    assert client.post("/api/auth/signup", json={**body, "password": "short"}).status_code == 422


def test_login_rejects_bad_credentials(client):
    client.post(
        "/api/auth/signup",
        json={
            "email": "login-check@example.com",
            "password": "a-strong-password",
            "address": "1 Main St",
            "city": "Pune",
            "diet": "veg",
        },
    )
    assert client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "a-strong-password"}
    ).status_code == 401
    assert client.post(
        "/api/auth/login", json={"email": "login-check@example.com", "password": "wrong-password"}
    ).status_code == 401
