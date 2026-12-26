"""Application configuration loaded from environment variables and .env file."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ directory path
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed application settings with safe development defaults."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App metadata
    APP_NAME: str = "Twiggy Genie API"
    APP_ENV: str = "development"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'twiggy_genie.db').as_posix()}"

    # JWT Security
    JWT_SECRET_KEY: str = "dev-only-secret-change-in-production-twiggy-genie-2026"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440  # 24 hours

    # CORS
    CORS_ORIGINS: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173"
    )

    # Order confirmation & guardrails
    CONFIRMATION_TTL_MINUTES: int = 10
    HIGH_VALUE_ORDER_THRESHOLD: float = 2000.0
    MAX_ITEM_QUANTITY: int = 50

    # Pricing rules (INR)
    TAX_RATE: float = 0.05
    PLATFORM_FEE: float = 5.0
    DELIVERY_FEE_STANDARD: float = 49.0
    DELIVERY_FEE_DISCOUNTED: float = 29.0
    FREE_BASE_FEE_THRESHOLD: float = 499.0

    # ETA Estimation parameters (transparent Haversine model; NOT live traffic)
    ETA_ROAD_FACTOR: float = 1.3
    ETA_AVG_SPEED_KMH: float = 22.0
    ETA_HANDOVER_BUFFER_MINUTES: int = 5
    ETA_MIN_TRAVEL_MINUTES: int = 8
    ETA_DEFAULT_TRAVEL_MINUTES: int = 20

    # Dataset location
    DATA_DIR: Path = BASE_DIR / "data"

    # AI Genie — Primary Provider (Groq API + MCP Client)
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    # Optional secondary Groq model (separate per-model rate limit bucket)
    GROQ_FALLBACK_MODEL: str = "openai/gpt-oss-20b"
    GROQ_MAX_TOOL_ITERATIONS: int = 8
    GROQ_TEMPERATURE: float = 0.2
    LLM_REQUEST_TIMEOUT_SECONDS: float = 25.0

    # AI Genie — Secondary External Fallback Provider (OpenAI-compatible API)
    # Recommended options:
    #   Google Gemini: FALLBACK_PROVIDER=gemini, FALLBACK_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/, FALLBACK_MODEL=gemini-3.5-flash-lite
    #   OpenAI:        FALLBACK_PROVIDER=openai, FALLBACK_BASE_URL=https://api.openai.com/v1, FALLBACK_MODEL=gpt-4o-mini
    #   OpenRouter:    FALLBACK_PROVIDER=openrouter, FALLBACK_BASE_URL=https://openrouter.ai/api/v1, FALLBACK_MODEL=google/gemini-2.5-flash
    FALLBACK_PROVIDER: str = ""
    FALLBACK_API_KEY: str = ""
    FALLBACK_BASE_URL: str = ""
    FALLBACK_MODEL: str = ""

    MCP_SERVER_URL: str = "http://127.0.0.1:8000/mcp"

    # AI Genie — Accurate Speech-to-Text (Groq Whisper)
    GROQ_WHISPER_MODEL: str = "whisper-large-v3"
    GROQ_WHISPER_TIMEOUT_SECONDS: float = 35.0
    VOICE_MAX_UPLOAD_MB: int = 10
    VOICE_MAX_DURATION_SECONDS: int = 120

    # Restaurant Owner Password Reset, Verification & Gmail SMTP Email Delivery
    FRONTEND_BASE_URL: str = "http://localhost:5173"
    OWNER_RESET_TOKEN_TTL_MINUTES: int = 15
    OWNER_OTP_TTL_MINUTES: int = 15
    ALLOW_DEMO_OWNER_LOGIN: bool = True
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_USE_TLS: bool = True

    # Admin Portal (Owner Registration Approval)
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

    @property
    def is_admin_configured(self) -> bool:
        """Return True if Admin credentials are configured in environment."""
        return bool(self.ADMIN_EMAIL.strip() and self.ADMIN_PASSWORD)

    @property
    def effective_smtp_from_email(self) -> str:
        """Return SMTP_FROM_EMAIL, falling back to SMTP_USERNAME for Gmail convenience."""
        return (self.SMTP_FROM_EMAIL or self.SMTP_USERNAME or "").strip()

    @property
    def is_smtp_configured(self) -> bool:
        """Return True only when real SMTP host, sender, and credentials are configured."""
        host = (self.SMTP_HOST or "").strip()
        user = (self.SMTP_USERNAME or "").strip()
        pw = (self.SMTP_PASSWORD or "").replace(" ", "").strip()
        sender = self.effective_smtp_from_email
        if not host or not sender:
            return False
        if "gmail.com" in host.lower():
            return bool(user and pw)
        return True

    @field_validator("DATABASE_URL", mode="after")
    @classmethod
    def _anchor_relative_sqlite_url(cls, value: str) -> str:
        """Anchor relative SQLite URLs (e.g., sqlite:///./twiggy_genie.db) to backend/.

        Prevents creating/opening an empty stray DB file at the repo root when uvicorn
        or maintenance scripts are launched outside backend/. Leaves absolute paths and
        in-memory SQLite URLs untouched.
        """
        prefix = "sqlite:///"
        if not value.startswith(prefix):
            return value
        raw_path = value[len(prefix) :]
        if raw_path in {":memory:", ""}:
            return value
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            return f"{prefix}{(BASE_DIR / candidate).resolve().as_posix()}"
        return value

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache()
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
