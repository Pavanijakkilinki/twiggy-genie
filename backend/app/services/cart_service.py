"""User-isolated cart service with pricing calculation and confirmation invalidation."""

from typing import List

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models.cart import Cart, CartItem
from app.models.dish import Dish
from app.models.order import OrderConfirmation
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.cart import CartItemResponse, CartResponse, PricingBreakdown
from app.services.guardrail_service import (
    ensure_dish_available,
    ensure_dish_safe_for_user,
    ensure_restaurant_open,
    requires_high_value_confirmation,
)
from app.utils.exceptions import AppError
from app.utils.sanitization import normalize_allergens


def calculate_pricing(subtotal: float) -> PricingBreakdown:
    """Calculate transparent subtotal, charges, taxes, and final order total."""
    settings = get_settings()
    clean_subtotal = round(max(0.0, float(subtotal)), 2)

    if clean_subtotal == 0.0:
        return PricingBreakdown(
            subtotal=0.0,
            delivery_fee=0.0,
            platform_fee=0.0,
            taxes=0.0,
            total_amount=0.0,
            requires_high_value_confirmation=False,
            high_value_threshold=settings.HIGH_VALUE_ORDER_THRESHOLD,
        )

    delivery_fee = (
        settings.DELIVERY_FEE_DISCOUNTED
        if clean_subtotal >= settings.FREE_BASE_FEE_THRESHOLD
        else settings.DELIVERY_FEE_STANDARD
    )
    platform_fee = settings.PLATFORM_FEE
    taxes = round(clean_subtotal * settings.TAX_RATE, 2)
    total_amount = round(clean_subtotal + delivery_fee + platform_fee + taxes, 2)

    return PricingBreakdown(
        subtotal=clean_subtotal,
        delivery_fee=round(delivery_fee, 2),
        platform_fee=round(platform_fee, 2),
        taxes=taxes,
        total_amount=total_amount,
        requires_high_value_confirmation=requires_high_value_confirmation(total_amount),
        high_value_threshold=settings.HIGH_VALUE_ORDER_THRESHOLD,
    )


def get_or_create_cart(db: Session, user_id: int) -> Cart:
    """Fetch the user's cart with eagerly loaded items, dishes, and restaurant.

    Uses populate_existing=True so relationships stay fresh even when the same
    SQLAlchemy Session performs multiple mutations (e.g., tests or MCP flows).
    """
    cart = db.scalar(
        select(Cart)
        .options(
            joinedload(Cart.restaurant),
            joinedload(Cart.items).joinedload(CartItem.dish),
        )
        .where(Cart.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    if not cart:
        cart = Cart(user_id=user_id)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def invalidate_cart_confirmations(db: Session, user_id: int, cart_id: int) -> None:
    """Invalidate all unused order confirmations whenever the cart changes."""
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == user_id,
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.is_used.is_(False),
            OrderConfirmation.is_invalidated.is_(False),
        )
        .values(is_invalidated=True)
    )


def build_cart_response(cart: Cart) -> CartResponse:
    """Serialize a Cart ORM object into a CartResponse."""
    item_responses: List[CartItemResponse] = []
    subtotal = 0.0
    total_qty = 0

    for item in sorted(cart.items, key=lambda i: i.id):
        unit_price = round(float(item.dish.price), 2)
        line_total = round(unit_price * item.quantity, 2)
        subtotal += line_total
        total_qty += item.quantity
        item_responses.append(
            CartItemResponse(
                id=item.id,
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                veg_type=item.dish.veg_type,
                jain_friendly=item.dish.jain_friendly,
                allergens=normalize_allergens(item.dish.allergens),
                unit_price=unit_price,
                quantity=item.quantity,
                line_total=line_total,
                prep_minutes=item.dish.prep_minutes,
            )
        )

    pricing = calculate_pricing(subtotal)
    return CartResponse(
        cart_id=cart.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant.name if cart.restaurant else None,
        restaurant_is_open=cart.restaurant.is_open if cart.restaurant else None,
        items=item_responses,
        item_count=total_qty,
        pricing=pricing,
    )


def get_cart_view(db: Session, user: User) -> CartResponse:
    """Return the authenticated user's cart view."""
    cart = get_or_create_cart(db, user.id)
    return build_cart_response(cart)


def add_item_to_cart(db: Session, user: User, dish_id: str, quantity: int) -> CartResponse:
    """Validate and add a dish to the user's cart, invalidating prior confirmations."""
    settings = get_settings()
    if quantity < 1 or quantity > settings.MAX_ITEM_QUANTITY:
        raise AppError(
            message=f"Quantity must be between 1 and {settings.MAX_ITEM_QUANTITY}.",
            status_code=400,
            code="INVALID_QUANTITY",
        )

    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id.strip())
    )
    if not dish:
        raise AppError(
            message=f"Dish '{dish_id}' not found.",
            status_code=404,
            code="DISH_NOT_FOUND",
        )

    restaurant: Restaurant = dish.restaurant
    # Guardrails enforced in backend code
    ensure_restaurant_open(restaurant)
    ensure_dish_available(dish)
    ensure_dish_safe_for_user(dish, user)

    cart = get_or_create_cart(db, user.id)

    # Single-restaurant cart enforcement
    if cart.items and cart.restaurant_id and cart.restaurant_id != restaurant.id:
        raise AppError(
            message=(
                f"Your cart currently has items from '{cart.restaurant.name}' ({cart.restaurant_id}). "
                "Please clear your cart before adding dishes from another restaurant."
            ),
            status_code=409,
            code="DIFFERENT_RESTAURANT_CONFLICT",
            details={
                "cart_restaurant_id": cart.restaurant_id,
                "requested_restaurant_id": restaurant.id,
            },
        )

    cart.restaurant_id = restaurant.id

    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing_item:
        new_qty = existing_item.quantity + quantity
        if new_qty > settings.MAX_ITEM_QUANTITY:
            raise AppError(
                message=f"Total quantity for '{dish.name}' cannot exceed {settings.MAX_ITEM_QUANTITY}.",
                status_code=400,
                code="INVALID_QUANTITY",
            )
        existing_item.quantity = new_qty
        existing_item.unit_price = dish.price
    else:
        new_item = CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=quantity,
            unit_price=dish.price,
        )
        db.add(new_item)

    invalidate_cart_confirmations(db, user.id, cart.id)
    db.commit()
    return get_cart_view(db, user)


def update_cart_item(db: Session, user: User, item_id: int, quantity: int) -> CartResponse:
    """Update item quantity inside the user's cart after re-validating safety & open status."""
    settings = get_settings()
    if quantity < 1 or quantity > settings.MAX_ITEM_QUANTITY:
        raise AppError(
            message=f"Quantity must be between 1 and {settings.MAX_ITEM_QUANTITY}.",
            status_code=400,
            code="INVALID_QUANTITY",
        )

    cart = get_or_create_cart(db, user.id)
    item = next((i for i in cart.items if i.id == item_id), None)
    if not item:
        raise AppError(
            message=f"Cart item {item_id} not found.",
            status_code=404,
            code="CART_ITEM_NOT_FOUND",
        )

    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == item.dish_id)
    )
    ensure_restaurant_open(dish.restaurant)
    ensure_dish_available(dish)
    ensure_dish_safe_for_user(dish, user)

    item.quantity = quantity
    item.unit_price = dish.price

    invalidate_cart_confirmations(db, user.id, cart.id)
    db.commit()
    return get_cart_view(db, user)


def remove_cart_item(db: Session, user: User, item_id: int) -> CartResponse:
    """Remove an item from the user's cart and invalidate prior confirmations."""
    cart = get_or_create_cart(db, user.id)
    item = next((i for i in cart.items if i.id == item_id), None)
    if not item:
        raise AppError(
            message=f"Cart item {item_id} not found.",
            status_code=404,
            code="CART_ITEM_NOT_FOUND",
        )

    db.delete(item)
    db.flush()

    remaining = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()
    if not remaining:
        cart.restaurant_id = None

    invalidate_cart_confirmations(db, user.id, cart.id)
    db.commit()
    return get_cart_view(db, user)


def clear_cart(db: Session, user: User) -> CartResponse:
    """Remove all items from the user's cart and invalidate prior confirmations."""
    cart = get_or_create_cart(db, user.id)
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None

    invalidate_cart_confirmations(db, user.id, cart.id)
    db.commit()
    return get_cart_view(db, user)
