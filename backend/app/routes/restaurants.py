"""Restaurant search, detail, menu, and ETA endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.routes.deps import get_optional_user
from app.schemas.common import PaginatedResponse
from app.schemas.dish import DishResponse
from app.schemas.restaurant import ETAResponse, RestaurantResponse
from app.services.catalog_service import (
    get_dish_or_404,
    get_restaurant_menu,
    get_restaurant_or_404,
    search_restaurants,
    serialize_restaurant,
)
from app.services.eta_service import calculate_eta

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


@router.get("", response_model=PaginatedResponse[RestaurantResponse])
def list_restaurants(
    city: Optional[str] = Query(default=None),
    cuisine: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=5.0),
    price_band: Optional[str] = Query(default=None),
    is_open: Optional[bool] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> PaginatedResponse[RestaurantResponse]:
    """Search restaurants by city, cuisine, name, minimum rating, price band, and open status."""
    items, total = search_restaurants(
        db,
        city=city,
        cuisine=cuisine,
        name=name,
        min_rating=min_rating,
        price_band=price_band,
        is_open=is_open,
        limit=limit,
        offset=offset,
        user=current_user,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/{restaurant_id}", response_model=RestaurantResponse)
def get_restaurant(
    restaurant_id: str,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> RestaurantResponse:
    """Retrieve a single restaurant by its exact ID (e.g., R001)."""
    restaurant = get_restaurant_or_404(db, restaurant_id)
    return serialize_restaurant(restaurant, user=current_user)


@router.get("/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    veg_type: Optional[str] = Query(default=None),
    jain_friendly: Optional[bool] = Query(default=None),
    exclude_allergens: Optional[List[str]] = Query(default=None),
    max_price: Optional[float] = Query(default=None, gt=0),
    spice_level: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> dict:
    """Retrieve a restaurant's menu filtered through authenticated user safety rules."""
    restaurant, dishes = get_restaurant_menu(
        db,
        restaurant_id=restaurant_id,
        user=current_user,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        spice_level=spice_level,
    )
    return {
        "restaurant": restaurant.model_dump(),
        "dishes": [d.model_dump() for d in dishes],
        "total_dishes": len(dishes),
        "safety_filtered_for_user": current_user is not None,
    }


@router.get("/{restaurant_id}/eta", response_model=ETAResponse)
def get_restaurant_eta(
    restaurant_id: str,
    dish_id: Optional[str] = Query(default=None),
    prep_minutes: int = Query(default=20, ge=0),
    delivery_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    delivery_lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    delivery_city: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> ETAResponse:
    """Calculate estimated delivery time using Haversine distance + prep time."""
    restaurant = get_restaurant_or_404(db, restaurant_id)
    effective_prep = prep_minutes
    if dish_id:
        dish = get_dish_or_404(db, dish_id)
        if dish.restaurant_id == restaurant.id:
            effective_prep = dish.prep_minutes

    lat = delivery_lat if delivery_lat is not None else (current_user.delivery_lat if current_user else None)
    lng = delivery_lng if delivery_lng is not None else (current_user.delivery_lng if current_user else None)
    city = delivery_city or (current_user.city if current_user else restaurant.city)

    return calculate_eta(
        restaurant=restaurant,
        prep_minutes=effective_prep,
        delivery_lat=lat,
        delivery_lng=lng,
        delivery_city=city,
    )
