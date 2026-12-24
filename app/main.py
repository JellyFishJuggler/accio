from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import schemas
from app.auth import get_current_user
from app.db import get_db
from app.mcp_server.server import mcp, mcp_asgi
from app.models import Restaurant, User
from app.services import accounts


@asynccontextmanager
async def lifespan(_: FastAPI):
    # MCP's Streamable HTTP session manager must run during the app lifetime.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)


@app.get("/health", response_model=schemas.HealthResponse)
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable") from exc
    return {"status": "ok", "database": "ok"}


@app.post("/api/eval/token", response_model=schemas.TokenResponse)
def eval_token(body: schemas.EvalTokenRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    _, token = accounts.create_eval_user(
        db, diet=body.diet, allergens=body.allergens, city=body.city, budget=body.budget
    )
    return {"token": token}


@app.post("/api/auth/signup", response_model=schemas.TokenResponse)
def signup(body: schemas.SignupRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        _, token = accounts.signup(
            db,
            email=body.email,
            password=body.password,
            address=body.address,
            city=body.city,
            diet=body.diet,
            allergens=body.allergens,
            default_budget=body.default_budget,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered") from exc
    return {"token": token}


@app.post("/api/auth/login", response_model=schemas.TokenResponse)
def login(body: schemas.LoginRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        _, token = accounts.login(db, email=body.email, password=body.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials") from exc
    return {"token": token}


@app.get("/api/auth/me", response_model=schemas.ProfileResponse)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@app.get("/api/restaurants", response_model=list[schemas.RestaurantOut])
def list_restaurants(db: Session = Depends(get_db)):
    # Select only safe columns so description never leaves the database layer.
    safe_columns = [getattr(Restaurant, name) for name in schemas.RestaurantOut.model_fields]
    return db.execute(select(*safe_columns).order_by(Restaurant.id)).all()


# Mounted last so REST routes above keep priority; the MCP app serves its own /mcp path.
app.mount("/", mcp_asgi)
