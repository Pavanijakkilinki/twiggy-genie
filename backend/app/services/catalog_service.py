"""Restaurant and dish catalog search service with code-level safety filtering."""

from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.dish import DishResponse
from app.schemas.restaurant import RestaurantResponse
from app.services.eta_service import calculate_eta
from app.services.guardrail_service import allowed_veg_types_for_diet, check_dish_safety
from app.utils.exceptions import AppError
from app.utils.sanitization import normalize_allergens, sanitize_untrusted_text


def serialize_restaurant(
    restaurant: Restaurant, user: Optional[User] = None, default_prep_minutes: int = 20
) -> RestaurantResponse:
    """Serialize a restaurant while sanitizing/flagging untrusted description text."""
    sanitized_desc, injection_flag = sanitize_untrusted_text(restaurant.description)
    eta_minutes = None
    distance_km = None

    if user is not None:
        eta = calculate_eta(
            restaurant=restaurant,
            prep_minutes=default_prep_minutes,
            delivery_lat=user.delivery_lat,
            delivery_lng=user.delivery_lng,
            delivery_city=user.city or restaurant.city,
        )
        eta_minutes = eta.eta_minutes
        distance_km = eta.distance_km

    return RestaurantResponse(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=sanitized_desc,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        data_trust_level="untrusted_catalog_text",
        potential_injection_detected=injection_flag,
        estimated_eta_minutes=eta_minutes,
        distance_km=distance_km,
    )


def serialize_dish(dish: Dish, user: Optional[User] = None) -> DishResponse:
    """Serialize a dish with optional per-user safety status."""
    is_safe = True
    violations: List[str] = []
    if user is not None:
        is_safe, violations = check_dish_safety(dish, user)

    return DishResponse(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        restaurant_name=dish.restaurant.name if dish.restaurant else None,
        restaurant_city=dish.restaurant.city if dish.restaurant else None,
        restaurant_is_open=dish.restaurant.is_open if dish.restaurant else None,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=normalize_allergens(dish.allergens),
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        is_available=dish.is_available,
        is_safe_for_user=is_safe,
        safety_violations=violations,
    )


def search_restaurants(
    db: Session,
    *,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    name: Optional[str] = None,
    min_rating: Optional[float] = None,
    price_band: Optional[str] = None,
    is_open: Optional[bool] = None,
    limit: int = 20,
    offset: int = 0,
    user: Optional[User] = None,
) -> Tuple[List[RestaurantResponse], int]:
    """Search restaurants with optional filters and pagination."""
    stmt = select(Restaurant)
    count_stmt = select(func.count(Restaurant.id))

    if city:
        city_filter = func.lower(Restaurant.city) == city.strip().lower()
        stmt = stmt.where(city_filter)
        count_stmt = count_stmt.where(city_filter)
    if cuisine:
        cuisine_filter = Restaurant.cuisine.ilike(f"%{cuisine.strip()}%")
        stmt = stmt.where(cuisine_filter)
        count_stmt = count_stmt.where(cuisine_filter)
    if name:
        name_filter = Restaurant.name.ilike(f"%{name.strip()}%")
        stmt = stmt.where(name_filter)
        count_stmt = count_stmt.where(name_filter)
    if min_rating is not None:
        rating_filter = Restaurant.rating >= min_rating
        stmt = stmt.where(rating_filter)
        count_stmt = count_stmt.where(rating_filter)
    if price_band:
        pb_filter = func.lower(Restaurant.price_band) == price_band.strip().lower()
        stmt = stmt.where(pb_filter)
        count_stmt = count_stmt.where(pb_filter)
    if is_open is not None:
        open_filter = Restaurant.is_open == is_open
        stmt = stmt.where(open_filter)
        count_stmt = count_stmt.where(open_filter)

    total = db.scalar(count_stmt) or 0
    rows = db.scalars(
        stmt.order_by(Restaurant.rating.desc().nullslast(), Restaurant.id.asc())
        .offset(offset)
        .limit(limit)
    ).all()

    return [serialize_restaurant(r, user=user) for r in rows], total


def get_restaurant_or_404(db: Session, restaurant_id: str) -> Restaurant:
    """Fetch a restaurant by exact ID or raise 404."""
    restaurant = db.scalar(select(Restaurant).where(Restaurant.id == restaurant_id.strip()))
    if not restaurant:
        raise AppError(
            message=f"Restaurant '{restaurant_id}' not found.",
            status_code=404,
            code="RESTAURANT_NOT_FOUND",
        )
    return restaurant


def search_dishes(
    db: Session,
    *,
    restaurant_id: Optional[str] = None,
    name: Optional[str] = None,
    veg_type: Optional[str] = None,
    jain_friendly: Optional[bool] = None,
    exclude_allergens: Optional[List[str]] = None,
    max_price: Optional[float] = None,
    spice_level: Optional[str] = None,
    min_rating: Optional[float] = None,
    city: Optional[str] = None,
    is_open: Optional[bool] = None,
    respect_budget: bool = False,
    limit: int = 50,
    offset: int = 0,
    user: Optional[User] = None,
) -> Tuple[List[DishResponse], int]:
    """Search dishes with strict code-level enforcement of user safety guardrails.

    When authenticated, the user's profile diet, Jain flag, and allergens are
    ALWAYS enforced. Query parameters may narrow results further, but can never
    loosen or override the user's safety profile.
    """
    stmt = (
        select(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .options(joinedload(Dish.restaurant))
        .where(Dish.is_available.is_(True))
    )

    if restaurant_id:
        stmt = stmt.where(Dish.restaurant_id == restaurant_id.strip())
    if name:
        stmt = stmt.where(Dish.name.ilike(f"%{name.strip()}%"))
    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open == is_open)
    if spice_level:
        stmt = stmt.where(func.lower(Dish.spice_level) == spice_level.strip().lower())
    if min_rating is not None:
        stmt = stmt.where(Dish.rating >= min_rating)

    # Effective price cap respects both explicit max_price and (optionally) user budget
    effective_max_price = max_price
    if respect_budget and user and user.default_budget is not None:
        if effective_max_price is None:
            effective_max_price = user.default_budget
        else:
            effective_max_price = min(effective_max_price, user.default_budget)
    if effective_max_price is not None:
        stmt = stmt.where(Dish.price <= effective_max_price)

    # Query-level veg_type & Jain narrowing
    if veg_type:
        stmt = stmt.where(func.lower(Dish.veg_type) == veg_type.strip().lower())
    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))

    # Mandatory profile-level diet/Jain filtering (cannot be overridden by query params)
    if user is not None:
        allowed_types = allowed_veg_types_for_diet(user.diet)
        stmt = stmt.where(func.lower(Dish.veg_type).in_(allowed_types))
        if (user.diet or "").strip().lower() == "jain":
            stmt = stmt.where(Dish.jain_friendly.is_(True))

    stmt = stmt.order_by(Dish.rating.desc().nullslast(), Dish.price.asc(), Dish.id.asc())
    candidates = db.scalars(stmt).all()

    # Exact allergen filtering in Python for portable JSON-list matching across SQLite
    blocked_allergens = set(normalize_allergens(exclude_allergens))
    if user is not None:
        blocked_allergens.update(normalize_allergens(user.allergens))

    safe_dishes: List[Dish] = []
    for dish in candidates:
        dish_allergens = set(normalize_allergens(dish.allergens))
        if blocked_allergens and blocked_allergens.intersection(dish_allergens):
            continue
        if user is not None:
            is_safe, _ = check_dish_safety(dish, user)
            if not is_safe:
                continue
        safe_dishes.append(dish)

    total = len(safe_dishes)
    page = safe_dishes[offset : offset + limit]
    return [serialize_dish(d, user=user) for d in page], total


def get_dish_or_404(db: Session, dish_id: str) -> Dish:
    """Fetch a dish with its parent restaurant or raise 404."""
    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id.strip())
    )
    if not dish:
        raise AppError(
            message=f"Dish '{dish_id}' not found.",
            status_code=404,
            code="DISH_NOT_FOUND",
        )
    return dish


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    user: Optional[User] = None,
    veg_type: Optional[str] = None,
    jain_friendly: Optional[bool] = None,
    exclude_allergens: Optional[List[str]] = None,
    max_price: Optional[float] = None,
    spice_level: Optional[str] = None,
) -> Tuple[RestaurantResponse, List[DishResponse]]:
    """Retrieve a restaurant's menu filtered through user safety guardrails."""
    restaurant = get_restaurant_or_404(db, restaurant_id)
    dishes, _ = search_dishes(
        db,
        restaurant_id=restaurant.id,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        exclude_allergens=exclude_allergens,
        max_price=max_price,
        spice_level=spice_level,
        limit=500,
        offset=0,
        user=user,
    )
    return serialize_restaurant(restaurant, user=user), dishes
