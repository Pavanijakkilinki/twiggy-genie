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
    # Comma-separated hostnames allowed to hit /mcp (DNS rebinding protection stays ON).
    MCP_ALLOWED_HOSTS: str = ""
    # Automatically injected by Railway for the service's public HTTPS domain.
    RAILWAY_PUBLIC_DOMAIN: str = ""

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

    # Brevo HTTPS Transactional Email API (recommended for Railway / cloud hosts blocking SMTP)
    BREVO_API_KEY: str = ""
    BREVO_SENDER_EMAIL: str = ""
    BREVO_SENDER_NAME: str = "Twiggy Genie"

    # Admin Portal (Owner Registration Approval)
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

    @property
    def is_admin_configured(self) -> bool:
        """Return True if Admin credentials are configured in environment."""
        return bool(self.ADMIN_EMAIL.strip() and self.ADMIN_PASSWORD)

    @property
    def is_brevo_configured(self) -> bool:
        """Return True when Brevo HTTPS API key and verified sender email are configured."""
        return bool((self.BREVO_API_KEY or "").strip() and (self.BREVO_SENDER_EMAIL or "").strip())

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

    @property
    def is_email_configured(self) -> bool:
        """Return True when either Brevo HTTPS API or SMTP delivery is configured."""
        return self.is_brevo_configured or self.is_smtp_configured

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
        origins = [origin.strip().rstrip("/") for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        railway_domain = self._normalize_host(self.RAILWAY_PUBLIC_DOMAIN)
        if railway_domain:
            railway_origin = f"https://{railway_domain}"
            if railway_origin not in origins:
                origins.append(railway_origin)
        return origins

    @staticmethod
    def _normalize_host(value: str) -> str:
        """Strip scheme, path, and trailing slashes from a host or URL string."""
        raw = (value or "").strip()
        if not raw:
            return ""
        if "://" in raw:
            raw = raw.split("://", 1)[1]
        return raw.split("/", 1)[0].strip().lower()

    @property
    def mcp_allowed_hosts_list(self) -> List[str]:
        """Build allowed Host headers for MCP DNS rebinding protection."""
        hosts: List[str] = [
            "127.0.0.1",
            "127.0.0.1:*",
            "localhost",
            "localhost:*",
            "testserver",
            "testserver:*",
            "test",
            "test:*",
        ]
        extras = [
            *(h.strip() for h in self.MCP_ALLOWED_HOSTS.split(",") if h.strip()),
            self.RAILWAY_PUBLIC_DOMAIN,
            self.FRONTEND_BASE_URL,
            *self.CORS_ORIGINS.split(","),
        ]
        for candidate in extras:
            normalized = self._normalize_host(candidate)
            if normalized and normalized not in hosts:
                hosts.append(normalized)
        return hosts

    @property
    def mcp_allowed_origins_list(self) -> List[str]:
        """Build allowed Origin headers for MCP Streamable HTTP requests."""
        origins: List[str] = list(self.cors_origins_list)
        for extra in (
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            self.FRONTEND_BASE_URL.strip().rstrip("/"),
        ):
            if extra and extra not in origins:
                origins.append(extra)
        return origins


@lru_cache()
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
