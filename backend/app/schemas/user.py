"""User profile and address schemas."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.utils.sanitization import normalize_allergens, normalize_diet

DietType = Literal["veg", "nonveg", "jain", "eggetarian"]


class UserResponse(BaseModel):
    """Public user profile returned by API (never includes hashed_password)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    city: str
    delivery_address: str
    delivery_lat: Optional[float] = None
    delivery_lng: Optional[float] = None
    diet: str
    allergens: List[str]
    default_budget: Optional[float] = None
    is_eval_user: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UserUpdateRequest(BaseModel):
    """Update authenticated user profile fields."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    city: Optional[str] = Field(default=None, max_length=100)
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    delivery_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    diet: Optional[str] = None
    allergens: Optional[List[str]] = None
    default_budget: Optional[float] = Field(default=None, gt=0)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        return normalize_allergens(value)


class AddressUpdateRequest(BaseModel):
    """Update user delivery address and optional coordinates."""

    delivery_address: str = Field(min_length=3, max_length=500)
    city: Optional[str] = Field(default=None, min_length=1, max_length=100)
    delivery_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
