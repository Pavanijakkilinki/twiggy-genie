"""Authentication and evaluation token schemas."""

from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.user import UserResponse
from app.utils.sanitization import normalize_allergens, normalize_diet


class RegisterRequest(BaseModel):
    """Payload to register a new user account."""

    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    city: str = Field(default="", max_length=100)
    delivery_address: str = Field(default="", max_length=500)
    delivery_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    diet: str = Field(default="nonveg")
    allergens: List[str] = Field(default_factory=list)
    default_budget: Optional[float] = Field(default=None, gt=0)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str) -> str:
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: List[str]) -> List[str]:
        return normalize_allergens(value)


class LoginRequest(BaseModel):
    """Payload to sign in with email and password."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthResponse(BaseModel):
    """Returned after successful registration or login."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class EvalTokenRequest(BaseModel):
    """Payload for POST /api/eval/token to create a fresh evaluation user."""

    diet: str = Field(default="nonveg")
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(min_length=1, max_length=100)
    budget: float = Field(gt=0)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str) -> str:
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: List[str]) -> List[str]:
        return normalize_allergens(value)


class EvalTokenResponse(BaseModel):
    """Exact response shape required for POST /api/eval/token."""

    token: str
