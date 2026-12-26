"""Mandatory evaluation token endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse
from app.services.auth_service import create_eval_user_and_token

router = APIRouter(prefix="/api/eval", tags=["Evaluation"])


@router.post("/token", response_model=EvalTokenResponse)
def generate_eval_token(
    payload: EvalTokenRequest, db: Session = Depends(get_db)
) -> EvalTokenResponse:
    """Create a fresh isolated evaluation user and return a Bearer JWT token.

    Accepts diet, allergens, city, and budget. Every call generates a brand-new
    user so carts and orders remain isolated across evaluation runs.
    """
    _, token = create_eval_user_and_token(db, payload)
    return EvalTokenResponse(token=token)
