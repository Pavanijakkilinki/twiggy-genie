"""Dish search and detail endpoints with code-level safety filtering."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.routes.deps import get_optional_user
from app.schemas.common import PaginatedResponse
from app.schemas.dish import DishResponse
from app.services.catalog_service import get_dish_or_404, search_dishes, serialize_dish

router = APIRouter(prefix="/api/dishes", tags=["Dishes"])


@router.get("", response_model=PaginatedResponse[DishResponse])
def list_dishes(
    restaurant_id: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    veg_type: Optional[str] = Query(default=None),
    jain_friendly: Optional[bool] = Query(default=None),
    exclude_allergens: Optional[List[str]] = Query(default=None),
    max_price: Optional[float] = Query(default=None, gt=0),
    spice_level: Optional[str] = Query(default=None),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=5.0),
    city: Optional[str] = Query(default=None),
    is_open: Optional[bool] = Query(default=None),
    respect_budget: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> PaginatedResponse[DishResponse]:
    """Search dishes enforcing authenticated user's diet, Jain, and allergen guardrails."""
    items, total = search_dishes(
        db,
        restaurant_id=restaurant_id,
        name=name,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        spice_level=spice_level,
        min_rating=min_rating,
        city=city,
        is_open=is_open,
        respect_budget=respect_budget,
        limit=limit,
        offset=offset,
        user=current_user,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/{dish_id}", response_model=DishResponse)
def get_dish(
    dish_id: str,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> DishResponse:
    """Retrieve a single dish by exact ID (includes safety status if authenticated)."""
    dish = get_dish_or_404(db, dish_id)
    return serialize_dish(dish, user=current_user)
