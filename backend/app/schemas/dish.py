"""Dish catalog schemas."""

from typing import List, Optional

from pydantic import BaseModel


class DishResponse(BaseModel):
    """Dish response with optional safety metadata."""

    id: str
    restaurant_id: str
    restaurant_name: Optional[str] = None
    restaurant_city: Optional[str] = None
    restaurant_is_open: Optional[bool] = None
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: Optional[str] = None
    allergens: List[str]
    price: float
    prep_minutes: int
    rating: Optional[float] = None
    is_available: bool
    is_safe_for_user: bool = True
    safety_violations: List[str] = []
