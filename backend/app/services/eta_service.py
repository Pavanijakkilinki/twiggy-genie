"""ETA estimation service using the Haversine distance formula.

NOTE: This does NOT integrate any live traffic API. Travel time is computed
transparently using straight-line Haversine distance multiplied by a road
factor and divided by an assumed average urban speed, plus a handover buffer.
"""

from typing import Optional

from app.config import get_settings
from app.models.restaurant import Restaurant
from app.schemas.restaurant import ETAResponse
from app.utils.geo import get_city_reference_coords, haversine_km


def calculate_eta(
    restaurant: Restaurant,
    prep_minutes: int,
    delivery_lat: Optional[float] = None,
    delivery_lng: Optional[float] = None,
    delivery_city: Optional[str] = None,
) -> ETAResponse:
    """Estimate total delivery ETA = prep_minutes + estimated travel_minutes."""
    settings = get_settings()
    safe_prep = max(0, int(prep_minutes))

    dest_lat = delivery_lat
    dest_lng = delivery_lng
    estimation_method = "haversine_user_coords"

    # If user coordinates aren't provided, fall back to a documented city center
    # (or a flat default travel estimate if city is unknown).
    if dest_lat is None or dest_lng is None:
        city_coords = get_city_reference_coords(delivery_city or restaurant.city)
        if city_coords is not None:
            dest_lat, dest_lng = city_coords
            estimation_method = "haversine_city_center_fallback"
        else:
            travel_minutes = settings.ETA_DEFAULT_TRAVEL_MINUTES
            return ETAResponse(
                restaurant_id=restaurant.id,
                distance_km=None,
                prep_minutes=safe_prep,
                travel_minutes=travel_minutes,
                eta_minutes=safe_prep + travel_minutes,
                estimation_method="default_travel_fallback",
                note=(
                    "No coordinates or recognized city available; used default travel estimate "
                    f"of {travel_minutes} minutes. No live traffic API is integrated."
                ),
            )

    distance_km = haversine_km(restaurant.lat, restaurant.lng, dest_lat, dest_lng)
    effective_road_km = distance_km * settings.ETA_ROAD_FACTOR
    raw_travel_minutes = (effective_road_km / settings.ETA_AVG_SPEED_KMH) * 60.0
    travel_minutes = max(
        settings.ETA_MIN_TRAVEL_MINUTES,
        int(round(raw_travel_minutes + settings.ETA_HANDOVER_BUFFER_MINUTES)),
    )

    return ETAResponse(
        restaurant_id=restaurant.id,
        distance_km=distance_km,
        prep_minutes=safe_prep,
        travel_minutes=travel_minutes,
        eta_minutes=safe_prep + travel_minutes,
        estimation_method=estimation_method,
    )
