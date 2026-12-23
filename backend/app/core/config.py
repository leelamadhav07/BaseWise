import os
import re
from dotenv import load_dotenv

load_dotenv()

# Automatically load backend/.env if present
current_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.abspath(os.path.join(current_dir, "..", ".."))
backend_env = os.path.join(backend_dir, ".env")
if os.path.exists(backend_env):
    load_dotenv(backend_env)

_KNOWN_PLACEHOLDER_SECRETS = {
    "replace_with_at_least_32_character_random_secret_key",
    "changeme",
    "secret",
    "your-secret-key",
}

_URI_PASSWORD_RE = re.compile(r"(postgres(?:ql)?://[^:\s/]+:)([^@\s]+)(@)", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)


def get_environment() -> str:
    """Return normalized runtime environment ('development' or 'production')."""
    env = (os.getenv("ENVIRONMENT") or "").strip().lower()
    app_env = (os.getenv("APP_ENV") or "").strip().lower()
    if env == "production" or app_env == "production":
        return "production"
    return env or app_env or "development"


def is_production() -> bool:
    return get_environment() == "production"


def get_frontend_url() -> str:
    """Return the configured frontend base URL without a trailing slash."""
    return (os.getenv("FRONTEND_URL") or "http://localhost:5173").strip().rstrip("/")


def get_cors_origins() -> list[str]:
    """Parse explicit CORS origins from CORS_ORIGINS, rejecting wildcards."""
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    ]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


def get_rate_limit_per_minute() -> int:
    try:
        return max(1, int(os.getenv("RATE_LIMIT_PER_MINUTE", "30")))
    except ValueError:
        return 30


def get_daily_query_limit_per_user() -> int:
    try:
        return max(1, int(os.getenv("DAILY_QUERY_LIMIT_PER_USER", "100")))
    except ValueError:
        return 100


def validate_startup_security() -> None:
    """Fail fast in production if JWT_SECRET_KEY is missing, default, or too short."""
    if not is_production():
        return
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not secret or len(secret) < 32 or secret.lower() in _KNOWN_PLACEHOLDER_SECRETS:
        raise RuntimeError(
            "JWT_SECRET_KEY must be set to a strong >= 32 character secret when ENVIRONMENT=production."
        )


def sanitize_log_message(message: str) -> str:
    """Scrub embedded database passwords and bearer tokens from log strings."""
    cleaned = _URI_PASSWORD_RE.sub(r"\1***\3", str(message))
    cleaned = _BEARER_RE.sub(r"\1***", cleaned)
    return cleaned


class Settings:
    APP_NAME = os.getenv("APP_NAME", "Basewise API")
    APP_VERSION = os.getenv("APP_VERSION", "0.1.0")
    DEBUG = os.getenv("DEBUG", "False").lower() == "true"
    DATABASE_URL = os.getenv("DATABASE_URL")
    ENVIRONMENT = get_environment()
    FRONTEND_URL = get_frontend_url()
    CORS_ORIGINS = get_cors_origins()


settings = Settings()
