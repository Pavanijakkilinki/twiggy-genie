"""Order preview, secure confirmation, placement, tracking, cancellation, and simulator."""

import hashlib
import json
import secrets
from datetime import timedelta
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models.cart import Cart, CartItem
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.user import User
from app.schemas.cart import PricingBreakdown
from app.schemas.order import (
    OrderItemResponse,
    OrderPreviewItem,
    OrderPreviewResponse,
    OrderResponse,
    PreviewOrderRequest,
)
from app.services.cart_service import (
    calculate_pricing,
    get_or_create_cart,
    invalidate_cart_confirmations,
)
from app.services.eta_service import calculate_eta
from app.services.guardrail_service import (
    ensure_dish_available,
    ensure_dish_safe_for_user,
    ensure_high_value_confirmed,
    ensure_restaurant_open,
)
from app.utils.exceptions import AppError
from app.utils.sanitization import normalize_allergens
from app.utils.security import ensure_utc, utc_now

# Controlled order lifecycle transitions
ORDER_STATUS_FLOW = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]

NEXT_STATUS_MAP = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}

CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}
TERMINAL_STATUSES = {"DELIVERED", "CANCELLED", "REJECTED"}


def derive_confirmation_status(status: str) -> str:
    """Return explicit restaurant confirmation state derived from order status."""
    s = (status or "").upper()
    if s == "PLACED":
        return "PENDING_RESTAURANT_CONFIRMATION"
    if s in {"ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"}:
        return "ACCEPTED"
    if s == "REJECTED":
        return "REJECTED"
    if s == "CANCELLED":
        return "CANCELLED"
    return "PENDING_RESTAURANT_CONFIRMATION"


def derive_status_message(status: str, rejection_reason: Optional[str] = None) -> str:
    """Return clear customer-facing status text for the current order lifecycle step."""
    s = (status or "").upper()
    if s == "PLACED":
        return "Your order has been sent to the restaurant. Waiting for confirmation."
    if s == "ACCEPTED":
        return "The restaurant accepted your order and will start preparing it shortly."
    if s == "PREPARING":
        return "The restaurant kitchen is preparing your food."
    if s == "OUT_FOR_DELIVERY":
        return "Your order has been picked up and is out for delivery."
    if s == "DELIVERED":
        return "Your order has been delivered."
    if s == "REJECTED":
        reason = (rejection_reason or "").strip()
        return (
            f"Your order was rejected by the restaurant: {reason}"
            if reason
            else "Your order was rejected by the restaurant."
        )
    if s == "CANCELLED":
        return "Your order was cancelled."
    return "Order status updated."


def _compute_cart_hash(cart: Cart) -> str:
    """Compute a deterministic SHA-256 fingerprint of the current cart contents."""
    canonical_items = [
        {
            "dish_id": item.dish_id,
            "quantity": item.quantity,
            "unit_price": round(float(item.dish.price), 2),
        }
        for item in sorted(cart.items, key=lambda i: i.dish_id)
    ]
    payload = {
        "restaurant_id": cart.restaurant_id,
        "items": canonical_items,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _serialize_order(order: Order) -> OrderResponse:
    """Convert an Order ORM instance into an OrderResponse schema."""
    settings = get_settings()
    item_responses = [
        OrderItemResponse(
            dish_id=item.dish_id,
            dish_name=item.dish_name,
            veg_type=item.veg_type,
            jain_friendly=item.jain_friendly,
            allergens=normalize_allergens(item.allergens),
            unit_price=round(float(item.unit_price), 2),
            quantity=item.quantity,
            line_total=round(float(item.line_total), 2),
            prep_minutes=item.prep_minutes,
        )
        for item in order.items
    ]
    pricing = PricingBreakdown(
        subtotal=round(float(order.subtotal), 2),
        delivery_fee=round(float(order.delivery_fee), 2),
        platform_fee=round(float(order.platform_fee), 2),
        taxes=round(float(order.taxes), 2),
        total_amount=round(float(order.total_amount), 2),
        requires_high_value_confirmation=float(order.total_amount)
        > settings.HIGH_VALUE_ORDER_THRESHOLD,
        high_value_threshold=settings.HIGH_VALUE_ORDER_THRESHOLD,
    )
    return OrderResponse(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        status=order.status,
        confirmation_status=derive_confirmation_status(order.status),
        status_message=derive_status_message(order.status, order.rejection_reason),
        items=item_responses,
        pricing=pricing,
        delivery_address=order.delivery_address,
        delivery_city=order.delivery_city,
        distance_km=order.distance_km,
        estimated_prep_minutes=order.estimated_prep_minutes,
        estimated_travel_minutes=order.estimated_travel_minutes,
        estimated_eta_minutes=order.estimated_eta_minutes,
        eta_method=order.eta_method,
        high_value_confirmed=order.high_value_confirmed,
        cancellation_reason=order.cancellation_reason,
        rejection_reason=order.rejection_reason,
        owner_decision_at=ensure_utc(order.owner_decision_at)
        if order.owner_decision_at
        else None,
        created_at=ensure_utc(order.created_at),
        updated_at=ensure_utc(order.updated_at),
    )


def _validate_cart_for_checkout(cart: Cart, user: User) -> None:
    """Re-verify cart non-emptiness, restaurant open status, dish availability, and safety."""
    if not cart.items or not cart.restaurant_id or not cart.restaurant:
        raise AppError(
            message="Your cart is empty. Add items before previewing or placing an order.",
            status_code=400,
            code="EMPTY_CART",
        )

    ensure_restaurant_open(cart.restaurant)

    for item in cart.items:
        ensure_dish_available(item.dish)
        ensure_dish_safe_for_user(item.dish, user)


def preview_order(
    db: Session,
    user: User,
    payload: Optional[PreviewOrderRequest] = None,
) -> OrderPreviewResponse:
    """Generate an order preview and persist a unique, expiring confirmation ID."""
    settings = get_settings()
    cart = get_or_create_cart(db, user.id)
    _validate_cart_for_checkout(cart, user)

    req = payload or PreviewOrderRequest()
    delivery_city = (req.delivery_city or user.city or cart.restaurant.city).strip()
    delivery_address = (
        req.delivery_address
        or user.delivery_address
        or f"{delivery_city} (Default Delivery Address)"
    ).strip()
    delivery_lat = req.delivery_lat if req.delivery_lat is not None else user.delivery_lat
    delivery_lng = req.delivery_lng if req.delivery_lng is not None else user.delivery_lng

    preview_items: List[OrderPreviewItem] = []
    subtotal = 0.0
    max_prep = 0
    for item in sorted(cart.items, key=lambda i: i.id):
        unit_price = round(float(item.dish.price), 2)
        line_total = round(unit_price * item.quantity, 2)
        subtotal += line_total
        max_prep = max(max_prep, int(item.dish.prep_minutes))
        preview_items.append(
            OrderPreviewItem(
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                quantity=item.quantity,
                unit_price=unit_price,
                line_total=line_total,
                prep_minutes=item.dish.prep_minutes,
                veg_type=item.dish.veg_type,
                jain_friendly=item.dish.jain_friendly,
                allergens=normalize_allergens(item.dish.allergens),
            )
        )

    pricing = calculate_pricing(subtotal)
    eta = calculate_eta(
        restaurant=cart.restaurant,
        prep_minutes=max_prep,
        delivery_lat=delivery_lat,
        delivery_lng=delivery_lng,
        delivery_city=delivery_city,
    )

    # Invalidate any earlier unused confirmations for this cart
    invalidate_cart_confirmations(db, user.id, cart.id)

    now = utc_now()
    expires_at = now + timedelta(minutes=settings.CONFIRMATION_TTL_MINUTES)
    confirmation_id = f"CFM-{secrets.token_hex(12).upper()}"

    confirmation = OrderConfirmation(
        id=confirmation_id,
        user_id=user.id,
        cart_id=cart.id,
        restaurant_id=cart.restaurant_id,
        cart_hash=_compute_cart_hash(cart),
        subtotal=pricing.subtotal,
        delivery_fee=pricing.delivery_fee,
        platform_fee=pricing.platform_fee,
        taxes=pricing.taxes,
        total_amount=pricing.total_amount,
        requires_high_value_confirmation=pricing.requires_high_value_confirmation,
        delivery_address=delivery_address,
        delivery_city=delivery_city,
        delivery_lat=delivery_lat,
        delivery_lng=delivery_lng,
        distance_km=eta.distance_km,
        estimated_prep_minutes=eta.prep_minutes,
        estimated_travel_minutes=eta.travel_minutes,
        estimated_eta_minutes=eta.eta_minutes,
        eta_method=eta.estimation_method,
        is_used=False,
        is_invalidated=False,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(confirmation)
    db.commit()

    high_value_warning = None
    if pricing.requires_high_value_confirmation:
        high_value_warning = (
            f"Total ₹{pricing.total_amount:.2f} exceeds ₹{settings.HIGH_VALUE_ORDER_THRESHOLD:.2f}. "
            "Set confirm_high_value=true when placing this order."
        )

    return OrderPreviewResponse(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        restaurant_id=cart.restaurant.id,
        restaurant_name=cart.restaurant.name,
        items=preview_items,
        pricing=pricing,
        delivery_address=delivery_address,
        delivery_city=delivery_city,
        distance_km=eta.distance_km,
        estimated_prep_minutes=eta.prep_minutes,
        estimated_travel_minutes=eta.travel_minutes,
        estimated_eta_minutes=eta.eta_minutes,
        eta_method=eta.estimation_method,
        high_value_warning=high_value_warning,
        message=(
            f"Order preview ready. Use confirmation_id '{confirmation_id}' within "
            f"{settings.CONFIRMATION_TTL_MINUTES} minutes to place this order."
        ),
    )


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> OrderResponse:
    """Validate confirmation ID and guardrails, then atomically create the order."""
    if not confirmation_id or not confirmation_id.strip():
        raise AppError(
            message="A valid confirmation_id generated by preview_order is required.",
            status_code=400,
            code="CONFIRMATION_REQUIRED",
        )

    confirmation = db.scalar(
        select(OrderConfirmation).where(OrderConfirmation.id == confirmation_id.strip())
    )
    if not confirmation:
        raise AppError(
            message="Invalid confirmation_id. Call preview_order first.",
            status_code=400,
            code="INVALID_CONFIRMATION",
        )

    # Strict user isolation check
    if confirmation.user_id != user.id:
        raise AppError(
            message="This confirmation_id does not belong to the authenticated user.",
            status_code=403,
            code="CONFIRMATION_USER_MISMATCH",
        )

    if confirmation.is_used:
        raise AppError(
            message="This confirmation_id has already been used and cannot be reused.",
            status_code=400,
            code="CONFIRMATION_ALREADY_USED",
        )

    if confirmation.is_invalidated:
        raise AppError(
            message="This confirmation_id is no longer valid because the cart changed or a newer preview was created.",
            status_code=400,
            code="CONFIRMATION_INVALIDATED",
        )

    now = utc_now()
    if ensure_utc(confirmation.expires_at) <= now:
        confirmation.is_invalidated = True
        db.commit()
        raise AppError(
            message="This confirmation_id has expired. Please call preview_order again.",
            status_code=400,
            code="CONFIRMATION_EXPIRED",
        )

    cart = get_or_create_cart(db, user.id)
    if cart.id != confirmation.cart_id:
        raise AppError(
            message="Confirmation does not match the active cart.",
            status_code=400,
            code="CONFIRMATION_CART_MISMATCH",
        )

    # Re-run all backend safety checks at placement time
    _validate_cart_for_checkout(cart, user)

    # Ensure cart contents have not drifted since preview_order
    current_hash = _compute_cart_hash(cart)
    if current_hash != confirmation.cart_hash:
        confirmation.is_invalidated = True
        db.commit()
        raise AppError(
            message="Your cart or dish prices changed after preview_order. Please preview your order again.",
            status_code=400,
            code="CART_CHANGED_AFTER_PREVIEW",
        )

    # High-value (> ₹2,000) additional confirmation guardrail
    ensure_high_value_confirmed(confirmation.total_amount, confirm_high_value)

    order_id = f"ORD-{secrets.token_hex(6).upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=cart.restaurant.id,
        restaurant_name=cart.restaurant.name,
        status="PLACED",
        subtotal=confirmation.subtotal,
        delivery_fee=confirmation.delivery_fee,
        platform_fee=confirmation.platform_fee,
        taxes=confirmation.taxes,
        total_amount=confirmation.total_amount,
        delivery_address=confirmation.delivery_address,
        delivery_city=confirmation.delivery_city,
        delivery_lat=confirmation.delivery_lat,
        delivery_lng=confirmation.delivery_lng,
        distance_km=confirmation.distance_km,
        estimated_prep_minutes=confirmation.estimated_prep_minutes,
        estimated_travel_minutes=confirmation.estimated_travel_minutes,
        estimated_eta_minutes=confirmation.estimated_eta_minutes,
        eta_method=confirmation.eta_method,
        confirmation_id=confirmation.id,
        high_value_confirmed=bool(
            confirmation.requires_high_value_confirmation and confirm_high_value
        ),
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    for item in cart.items:
        unit_price = round(float(item.dish.price), 2)
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                veg_type=item.dish.veg_type,
                jain_friendly=item.dish.jain_friendly,
                allergens=normalize_allergens(item.dish.allergens),
                unit_price=unit_price,
                quantity=item.quantity,
                line_total=round(unit_price * item.quantity, 2),
                prep_minutes=item.dish.prep_minutes,
            )
        )

    # Mark confirmation consumed (single-use)
    confirmation.is_used = True
    confirmation.used_at = now

    # Clear user's cart
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None

    db.commit()
    return get_order_for_user(db, user, order.id)


def list_user_orders(db: Session, user: User) -> List[OrderResponse]:
    """Return all orders placed by the authenticated user (newest first)."""
    orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .execution_options(populate_existing=True)
    ).unique().all()
    return [_serialize_order(o) for o in orders]


def _get_user_order_entity(db: Session, user: User, order_id: str) -> Order:
    """Fetch an order strictly scoped to the authenticated user."""
    order = db.scalar(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.id == order_id.strip(), Order.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    if not order:
        raise AppError(
            message=f"Order '{order_id}' not found.",
            status_code=404,
            code="ORDER_NOT_FOUND",
        )
    return order


def get_order_for_user(db: Session, user: User, order_id: str) -> OrderResponse:
    """Track a single order owned by the authenticated user."""
    order = _get_user_order_entity(db, user, order_id)
    return _serialize_order(order)


def cancel_order(
    db: Session, user: User, order_id: str, reason: Optional[str] = None
) -> OrderResponse:
    """Cancel an order if it has not yet entered kitchen preparation."""
    order = _get_user_order_entity(db, user, order_id)
    if order.status == "CANCELLED":
        raise AppError(
            message="Order is already cancelled.",
            status_code=400,
            code="ALREADY_CANCELLED",
        )
    if order.status == "REJECTED":
        raise AppError(
            message="Order was already rejected by the restaurant and cannot be cancelled.",
            status_code=400,
            code="ORDER_ALREADY_REJECTED",
        )
    if order.status not in CANCELLABLE_STATUSES:
        raise AppError(
            message=(
                f"Cannot cancel order in '{order.status}' status. "
                f"Cancellation is only allowed in: {', '.join(sorted(CANCELLABLE_STATUSES))}."
            ),
            status_code=400,
            code="CANCELLATION_NOT_ALLOWED",
        )

    order.status = "CANCELLED"
    order.cancellation_reason = (reason or "Cancelled by user").strip()
    order.updated_at = utc_now()
    db.commit()
    return get_order_for_user(db, user, order.id)


def advance_order_status(
    db: Session,
    user: User,
    order_id: str,
    target_status: Optional[str] = None,
) -> OrderResponse:
    """Customer-side status-advance guard: only the restaurant owner can accept or update statuses.

    Customers must NEVER be able to accept their own orders or advance restaurant fulfillment.
    """
    order = _get_user_order_entity(db, user, order_id)
    if order.status in TERMINAL_STATUSES:
        raise AppError(
            message=f"Order in terminal status '{order.status}' cannot transition further.",
            status_code=400,
            code="INVALID_STATUS_TRANSITION",
        )
    raise AppError(
        message=(
            "Only the authenticated restaurant owner can accept, reject, or update "
            "this order's status. Please sign in to the Restaurant Owner Dashboard."
        ),
        status_code=403,
        code="OWNER_AUTHORIZATION_REQUIRED",
        details={"order_id": order.id, "current_status": order.status},
    )
