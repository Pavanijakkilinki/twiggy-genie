"""Order preview, placement, tracking, cancellation, and status simulation schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.cart import PricingBreakdown


class PreviewOrderRequest(BaseModel):
    """Optional delivery overrides when previewing an order."""

    delivery_address: Optional[str] = Field(default=None, min_length=3, max_length=500)
    delivery_city: Optional[str] = Field(default=None, min_length=1, max_length=100)
    delivery_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class OrderPreviewItem(BaseModel):
    """Line item shown in an order preview."""

    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float
    prep_minutes: int
    veg_type: str
    jain_friendly: bool
    allergens: List[str]


class OrderPreviewResponse(BaseModel):
    """Detailed preview generated before placing an order."""

    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    items: List[OrderPreviewItem]
    pricing: PricingBreakdown
    delivery_address: str
    delivery_city: str
    distance_km: Optional[float] = None
    estimated_prep_minutes: int
    estimated_travel_minutes: int
    estimated_eta_minutes: int
    eta_method: str
    high_value_warning: Optional[str] = None
    message: str


class PlaceOrderRequest(BaseModel):
    """Confirm and place an order using a confirmation ID from preview_order."""

    confirmation_id: str = Field(min_length=1, max_length=64)
    confirm_high_value: bool = False


class CancelOrderRequest(BaseModel):
    """Optional cancellation reason."""

    reason: Optional[str] = Field(default="Cancelled by user", max_length=300)


class AdvanceStatusRequest(BaseModel):
    """Optionally specify the next target status for the order simulator."""

    next_status: Optional[str] = Field(default=None, max_length=30)


class OrderItemResponse(BaseModel):
    """Item snapshot inside a placed order."""

    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: List[str]
    unit_price: float
    quantity: int
    line_total: float
    prep_minutes: int


class OrderResponse(BaseModel):
    """Full order details returned for placement, tracking, and history."""

    id: str
    user_id: int
    restaurant_id: str
    restaurant_name: str
    status: str
    confirmation_status: str = "PENDING_RESTAURANT_CONFIRMATION"
    status_message: str = "Your order has been sent to the restaurant. Waiting for confirmation."
    items: List[OrderItemResponse]
    pricing: PricingBreakdown
    delivery_address: str
    delivery_city: str
    distance_km: Optional[float] = None
    estimated_prep_minutes: int
    estimated_travel_minutes: int
    estimated_eta_minutes: int
    eta_method: str
    high_value_confirmed: bool
    cancellation_reason: Optional[str] = None
    rejection_reason: Optional[str] = None
    owner_decision_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
