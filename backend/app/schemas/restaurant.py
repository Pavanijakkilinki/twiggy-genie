"""Restaurant and ETA schemas."""

from typing import Optional

from pydantic import BaseModel


class ETAResponse(BaseModel):
    """Transparent ETA estimate (never claims live traffic data)."""

    restaurant_id: str
    distance_km: Optional[float] = None
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    estimation_method: str
    note: str = (
        "Calculated using Haversine straight-line distance with a road factor "
        "and average urban speed. No live traffic API is integrated."
    )


class RestaurantResponse(BaseModel):
    """Restaurant catalog response with untrusted-text safety metadata."""

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: Optional[float] = None
    open_hours: Optional[str] = None
    is_open: bool
    price_band: Optional[str] = None
    data_trust_level: str = "untrusted_catalog_text"
    potential_injection_detected: bool = False
    estimated_eta_minutes: Optional[int] = None
    distance_km: Optional[float] = None
