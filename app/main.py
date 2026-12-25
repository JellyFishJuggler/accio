import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import schemas
from app.agent import service as agent_service
from app.auth import get_current_user
from app.commerce_models import CartResult
from app.db import Base, engine, get_db
from app.errors import ServiceError
from app.mcp_server.server import mcp, mcp_asgi
from app.models import Restaurant, User
from app.services import accounts, cart, orders
from app.tool_layer import call_tool

WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Safe to repeat: adds new tables (for example agent_sessions) on an existing database.
    Base.metadata.create_all(bind=engine)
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


@app.get("/api/cart", response_model=CartResult)
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> CartResult:
    return cart.view_cart(db, user)

@app.get("/api/orders")
def get_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return orders.list_orders(db, user)


@app.post("/api/orders/{order_id}/cancel")
def cancel_order_endpoint(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return orders.cancel_order(db, user, order_id)
    except ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": exc.message},
        ) from exc



@app.delete("/api/cart/items/{dish_id}", response_model=CartResult)
def delete_cart_item(
    dish_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> CartResult:
    try:
        return cart.remove_from_cart(db, user, dish_id)
    except ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@app.post("/api/agent/chat")
def agent_chat(body: schemas.ChatRequest, user: User = Depends(get_current_user)):
    def event_stream():
        for event, data in agent_service.stream_chat(user.id, body.message):
            yield f"event: {event}\ndata: {json.dumps(data)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/agent/confirm")
def agent_confirm(body: schemas.ConfirmRequest, user: User = Depends(get_current_user)) -> dict:
    try:
        return agent_service.confirm_preview(
            user.id, body.confirmation_id, confirm_high_value=body.confirm_high_value
        )
    except ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@app.post("/api/agent/reset")
def agent_reset(user: User = Depends(get_current_user)) -> dict:
    try:
        return agent_service.reset_chat(user.id)
    except ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


# Serve the built React UI. API routes and /mcp keep priority over static assets.
if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def ui_index():
    index = WEB_DIST / "index.html"
    if not index.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="UI is not built. Run npm run build in web/.")
    return FileResponse(index)


# Mounted last so REST routes above keep priority; the MCP app serves its own /mcp path.
app.mount("/", mcp_asgi)
