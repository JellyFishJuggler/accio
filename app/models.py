from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    # Naive UTC works identically in SQLite and Postgres TIMESTAMP columns.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    city: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    # String + Pydantic validation avoids dialect-specific ENUM types across SQLite/Postgres.
    diet: Mapped[str] = mapped_column(String(16), nullable=False, default="veg")
    allergens: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    default_budget: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # R001..R120
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cuisine: Mapped[str] = mapped_column(String(128), nullable=False)
    # Stored as inert data only; some rows contain prompt injections, never serialize it.
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False)
    open_hours: Mapped[str] = mapped_column(String(32), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False)
    price_band: Mapped[int] = mapped_column(Integer, nullable=False)


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # D0001..D3000
    restaurant_id: Mapped[str] = mapped_column(String(16), ForeignKey("restaurants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    veg_type: Mapped[str] = mapped_column(String(16), nullable=False)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    spice_level: Mapped[int] = mapped_column(Integer, nullable=False)
    allergens: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False)


class Cart(Base):
    __tablename__ = "carts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    restaurant_id: Mapped[str] = mapped_column(String(16), ForeignKey("restaurants.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("cart_id", "dish_id", name="uq_cart_item"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cart_id: Mapped[str] = mapped_column(String(36), ForeignKey("carts.id"), index=True, nullable=False)
    dish_id: Mapped[str] = mapped_column(String(16), ForeignKey("dishes.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class Confirmation(Base):
    __tablename__ = "confirmations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    cart_id: Mapped[str] = mapped_column(String(36), ForeignKey("carts.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    cart_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    total: Mapped[float] = mapped_column(Float, nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    cart_id: Mapped[str] = mapped_column(String(36), ForeignKey("carts.id"), nullable=False)
    confirmation_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("confirmations.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="placed")
    total: Mapped[float] = mapped_column(Float, nullable=False)
    eta_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class AgentSession(Base):
    __tablename__ = "agent_sessions"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), primary_key=True)
    # Short transcript of user/assistant text turns for multi-turn context.
    history: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # Pending preview that the user may confirm with a yes or the Confirm button.
    pending_confirmation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    pending_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    pending_requires_high_value: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pending_first_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    # Only SHA-256 digests are stored; raw tokens are returned once and never persisted.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
