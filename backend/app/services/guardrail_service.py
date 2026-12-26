"""Code-level safety and guardrail enforcement.

All dietary, Jain, allergen, availability, and budget checks live here so
that they are enforced uniformly across search, cart, preview, and order
placement — NEVER relying only on prompts or frontend UI.
"""

from typing import List, Set, Tuple

from app.config import get_settings
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.models.user import User
from app.utils.exceptions import AppError
from app.utils.sanitization import normalize_allergens


def allowed_veg_types_for_diet(diet: str) -> Set[str]:
    """Return canonical dish veg_types allowed for a user's diet preference."""
    normalized = (diet or "nonveg").strip().lower()
    if normalized == "veg":
        return {"veg"}
    if normalized == "jain":
        return {"veg"}  # Additionally requires jain_friendly == True
    if normalized == "eggetarian":
        return {"veg", "egg"}
    return {"veg", "egg", "nonveg"}


def check_dish_safety(dish: Dish, user: User) -> Tuple[bool, List[str]]:
    """Check whether a dish satisfies a user's diet, Jain, and allergen rules.

    Returns:
        (is_safe, list_of_violation_messages)
    """
    violations: List[str] = []
    diet = (user.diet or "nonveg").strip().lower()
    dish_veg_type = (dish.veg_type or "").strip().lower()

    # 1. Diet restriction check
    allowed = allowed_veg_types_for_diet(diet)
    if dish_veg_type not in allowed:
        violations.append(
            f"Diet restriction violation: '{dish.name}' is '{dish_veg_type}', "
            f"which is not allowed for '{diet}' profile."
        )

    # 2. Jain-friendly restriction check
    if diet == "jain" and not bool(dish.jain_friendly):
        violations.append(
            f"Jain restriction violation: '{dish.name}' is not Jain-friendly."
        )

    # 3. Allergen restriction check (case-insensitive exact match)
    user_allergens = set(normalize_allergens(user.allergens or []))
    dish_allergens = set(normalize_allergens(dish.allergens or []))
    matched_allergens = sorted(user_allergens.intersection(dish_allergens))
    if matched_allergens:
        violations.append(
            f"Allergen safety violation: '{dish.name}' contains restricted allergen(s): "
            f"{', '.join(matched_allergens)}."
        )

    return len(violations) == 0, violations


def ensure_dish_safe_for_user(dish: Dish, user: User) -> None:
    """Raise HTTP 403 AppError if a dish violates the user's safety profile."""
    is_safe, violations = check_dish_safety(dish, user)
    if not is_safe:
        raise AppError(
            message="; ".join(violations),
            status_code=403,
            code="SAFETY_RESTRICTION_VIOLATION",
            details={"dish_id": dish.id, "violations": violations},
        )


def ensure_restaurant_open(restaurant: Restaurant) -> None:
    """Raise HTTP 400 AppError if the restaurant is currently closed."""
    if not restaurant.is_open:
        raise AppError(
            message=f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed and cannot accept orders.",
            status_code=400,
            code="RESTAURANT_CLOSED",
            details={"restaurant_id": restaurant.id, "open_hours": restaurant.open_hours},
        )


def ensure_dish_available(dish: Dish) -> None:
    """Raise HTTP 400 AppError if the dish is unavailable."""
    if not dish.is_available:
        raise AppError(
            message=f"Dish '{dish.name}' ({dish.id}) is currently unavailable.",
            status_code=400,
            code="DISH_UNAVAILABLE",
            details={"dish_id": dish.id},
        )


def requires_high_value_confirmation(total_amount: float) -> bool:
    """Return True if the final order total exceeds the high-value threshold (default ₹2,000)."""
    settings = get_settings()
    return float(total_amount) > float(settings.HIGH_VALUE_ORDER_THRESHOLD)


def ensure_high_value_confirmed(total_amount: float, confirm_high_value: bool) -> None:
    """Require explicit additional confirmation when order total exceeds ₹2,000."""
    settings = get_settings()
    threshold = float(settings.HIGH_VALUE_ORDER_THRESHOLD)
    if float(total_amount) > threshold and not confirm_high_value:
        raise AppError(
            message=(
                f"Order total ₹{total_amount:.2f} exceeds ₹{threshold:.2f}. "
                "Additional explicit confirmation (confirm_high_value=true) is required before placing this order."
            ),
            status_code=400,
            code="HIGH_VALUE_CONFIRMATION_REQUIRED",
            details={
                "total_amount": round(float(total_amount), 2),
                "threshold": threshold,
                "required_field": "confirm_high_value",
            },
        )
