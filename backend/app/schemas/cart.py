"""Cart schemas."""

from typing import List, Optional

from pydantic import BaseModel, Field


class AddCartItemRequest(BaseModel):
    """Add a dish to the authenticated user's cart."""

    dish_id: str = Field(min_length=1, max_length=20)
    quantity: int = Field(default=1, ge=1, le=50)


class UpdateCartItemRequest(BaseModel):
    """Update quantity of an existing item in the user's cart."""

    quantity: int = Field(ge=1, le=50)


class CartItemResponse(BaseModel):
    """Single item in a cart response."""

    id: int
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: List[str]
    unit_price: float
    quantity: int
    line_total: float
    prep_minutes: int


class PricingBreakdown(BaseModel):
    """Shared pricing breakdown for cart, preview, and orders."""

    subtotal: float
    delivery_fee: float
    platform_fee: float
    taxes: float
    total_amount: float
    currency: str = "INR"
    requires_high_value_confirmation: bool = False
    high_value_threshold: float = 2000.0


class CartResponse(BaseModel):
    """Complete cart view for the authenticated user."""

    cart_id: int
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    restaurant_is_open: Optional[bool] = None
    items: List[CartItemResponse]
    item_count: int
    pricing: PricingBreakdown
