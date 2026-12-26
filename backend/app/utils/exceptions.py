"""Consistent application exceptions mapped to structured JSON responses."""

from typing import Any, Dict, Optional


class AppError(Exception):
    """Base application exception with HTTP status code and machine-readable code."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "BAD_REQUEST",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details or {}
