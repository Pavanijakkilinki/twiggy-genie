"""Health check and database status endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.dish import Dish
from app.models.restaurant import Restaurant

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    """Verify API server and SQLite database connectivity plus catalog counts."""
    settings = get_settings()
    db.execute(text("SELECT 1"))
    restaurant_count = db.scalar(select(func.count(Restaurant.id))) or 0
    dish_count = db.scalar(select(func.count(Dish.id))) or 0
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "database": "connected",
        "catalog": {
            "restaurants": restaurant_count,
            "dishes": dish_count,
        },
    }
