from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.enums import Diet

City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


class EvalTokenRequest(BaseModel):
    # Unknown fields (including user_id) are ignored by Pydantic's default extra="ignore".
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: City
    budget: float | None = None


class TokenResponse(BaseModel):
    token: str


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    address: str = Field(min_length=1)
    city: City
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    default_budget: float | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str | None = None
    address: str | None = None
    city: str | None = None
    lat: float | None = None
    lng: float | None = None
    diet: Diet
    allergens: list[str]
    default_budget: float | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class ConfirmRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class HealthResponse(BaseModel):
    status: str
    database: str


class RestaurantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # description is never exposed: dataset rows may contain prompt injections.
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
