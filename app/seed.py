"""Idempotent bulk seed from data/*.json.

Run once against Neon from your machine with DATABASE_URL_UNPOOLED set:
    python -m app.seed
"""

import json
from pathlib import Path

from sqlalchemy import Table
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection

from app.config import settings
from app.db import Base, make_engine
from app.models import Dish, Restaurant, User

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
BATCH_SIZE = 500


def _bulk_upsert(conn: Connection, table: Table, rows: list[dict], key_columns: list[str]) -> None:
    # executemany in batches: a few statements for 3,000 rows instead of 3,000 round trips.
    dialect_insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    excluded = dialect_insert(table).excluded
    updates = {col.name: getattr(excluded, col.name) for col in table.columns if col.name not in key_columns}

    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        stmt = dialect_insert(table).values(batch).on_conflict_do_update(
            index_elements=key_columns, set_=updates
        )
        conn.execute(stmt)


def _seed_demo_user(conn: Connection) -> None:
    # Fixed demo login for judges; idempotent. Password is documented in README.
    from app.security import hash_password
    from app.services.geo import city_centre

    lat, lng = city_centre("Bengaluru")
    row = {
        "id": "demo-user-001",
        "email": "demo@twiggy.local",
        "password_hash": hash_password("demo1234"),
        "address": "12 MG Road, Bengaluru",
        "city": "Bengaluru",
        "lat": lat,
        "lng": lng,
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": 500.0,
    }
    _bulk_upsert(conn, User.__table__, [row], ["id"])


def seed() -> tuple[int, int]:
    restaurants = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))

    # Check FKs before writing so a bad dataset cannot create orphan dishes.
    restaurant_ids = {r["id"] for r in restaurants}
    orphan_ids = [d["id"] for d in dishes if d["restaurant_id"] not in restaurant_ids]
    if orphan_ids:
        raise ValueError(f"Dishes with unknown restaurant_id: {orphan_ids[:5]}")

    # Schema creation is safe to repeat; use the direct Neon URL for this admin work.
    seed_url = (settings.database_url_unpooled or "").strip() or settings.database_url
    engine = make_engine(seed_url)
    try:
        Base.metadata.create_all(bind=engine)
        with engine.begin() as conn:
            _bulk_upsert(conn, Restaurant.__table__, restaurants, ["id"])
            _bulk_upsert(conn, Dish.__table__, dishes, ["id"])
            _seed_demo_user(conn)
    finally:
        engine.dispose()
    return len(restaurants), len(dishes)


if __name__ == "__main__":
    restaurant_count, dish_count = seed()
    print(f"Seeded {restaurant_count} restaurants and {dish_count} dishes")
