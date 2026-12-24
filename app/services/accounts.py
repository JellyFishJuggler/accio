import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import security
from app.enums import Diet
from app.models import ApiToken, User
from app.services.geo import city_centre


def _commit(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def _create_user(
    db: Session,
    *,
    email: str | None,
    password_hash: str | None,
    address: str,
    city: str,
    diet: Diet,
    allergens: list[str],
    default_budget: float | None,
) -> User:
    lat, lng = city_centre(city)
    user = User(
        id=str(uuid.uuid4()),
        email=email,
        password_hash=password_hash,
        address=address,
        city=city,
        lat=lat,
        lng=lng,
        diet=diet.value,
        allergens=list(allergens),
        default_budget=default_budget,
    )
    db.add(user)
    db.flush()
    return user


def issue_token(db: Session, user: User) -> str:
    raw_token, token_hash = security.new_token()
    db.add(ApiToken(user_id=user.id, token_hash=token_hash))
    _commit(db)
    return raw_token


def create_eval_user(
    db: Session, *, diet: Diet, allergens: list[str], city: str, budget: float | None
) -> tuple[User, str]:
    # Always a fresh user: no profile lookup means no token can be issued for another user.
    user = _create_user(
        db,
        email=None,
        password_hash=None,
        address=city,
        city=city,
        diet=diet,
        allergens=allergens,
        default_budget=budget,
    )
    return user, issue_token(db, user)


def signup(
    db: Session,
    *,
    email: str,
    password: str,
    address: str,
    city: str,
    diet: Diet,
    allergens: list[str],
    default_budget: float | None,
) -> tuple[User, str]:
    email = email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise ValueError("EMAIL_EXISTS")
    user = _create_user(
        db,
        email=email,
        password_hash=security.hash_password(password),
        address=address,
        city=city,
        diet=diet,
        allergens=allergens,
        default_budget=default_budget,
    )
    return user, issue_token(db, user)


def login(db: Session, *, email: str, password: str) -> tuple[User, str]:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or user.password_hash is None or not security.verify_password(password, user.password_hash):
        raise ValueError("BAD_CREDENTIALS")
    return user, issue_token(db, user)


def add_allergens(db: Session, user: User, allergens: list[str]) -> list[str]:
    # Allergies said in chat are added, never removed.
    current = list(user.allergens or [])
    seen = {str(a).strip().lower() for a in current}
    for allergen in allergens:
        value = str(allergen).strip().lower()
        if value and value not in seen:
            current.append(value)
            seen.add(value)
    user.allergens = current
    db.commit()
    return current


def resolve_token(db: Session, raw_token: str) -> User | None:
    token_hash = security.hash_token(raw_token)
    stmt = (
        select(User)
        .join(ApiToken, ApiToken.user_id == User.id)
        .where(ApiToken.token_hash == token_hash, ApiToken.revoked_at.is_(None))
    )
    return db.scalar(stmt)
