"""Dish database model."""

from datetime import datetime
from typing import List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.security import utc_now


class Dish(Base):
    """Dish catalog record preserving original dataset IDs (e.g., D0001–D3000)."""

    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("restaurants.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    # Canonical values: veg | nonveg | egg
    veg_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    spice_level: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    allergens: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)

    price: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[Optional[float]] = mapped_column(Float, nullable=True, index=True)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    # Relationships
    restaurant: Mapped["Restaurant"] = relationship("Restaurant", back_populates="dishes")
