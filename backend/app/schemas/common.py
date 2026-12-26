"""Shared response schemas."""

from typing import Any, Dict, Generic, List, Optional, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class MessageResponse(BaseModel):
    """Simple confirmation message response."""

    message: str


class ErrorResponse(BaseModel):
    """Consistent error payload returned on handled errors."""

    error: str
    code: str
    details: Optional[Dict[str, Any]] = None


class PaginatedResponse(BaseModel, Generic[T]):
    """Consistent paginated list response."""

    items: List[T]
    total: int
    limit: int
    offset: int
