"""Centralized environment-driven configuration for The Aurelia Grand backend."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent

PUBLIC_COLLECTIONS: tuple[str, ...] = (
    "rooms",
    "services",
    "hotel_info",
    "menu_items",
)


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env files."""

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(REPO_ROOT / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    app_env: str = Field(default="development")
    hotel_name: str = Field(default="The Aurelia Grand, Bengaluru")
    hotel_timezone: str = Field(default="Asia/Kolkata")
    hotel_currency: str = Field(default="INR")
    hotel_currency_symbol: str = Field(default="₹")
    serve_frontend: bool = Field(default=False)

    # --- CORS (comma-separated string to avoid JSON-parsing issues in PaaS env vars) ---
    allowed_origins: str = Field(
        default="http://localhost:8080,http://127.0.0.1:8080,http://localhost:5500,http://127.0.0.1:5500"
    )

    # --- MongoDB ---
    mongodb_uri: str = Field(default="")
    mongodb_readonly_uri: str = Field(default="")
    mongodb_db_name: str = Field(default="hotel_receptionist")

    # --- External AI Providers ---
    groq_api_key: str = Field(default="")
    groq_model: str = Field(default="openai/gpt-oss-20b")

    deepgram_api_key: str = Field(default="")
    deepgram_model: str = Field(default="nova-2")

    elevenlabs_api_key: str = Field(default="")
    elevenlabs_voice_id: str = Field(default="ulTHPKT60YxEfyrVgZFh")
    elevenlabs_model: str = Field(default="eleven_multilingual_v2")

    # --- Checkpointer ---
    checkpointer_backend: str = Field(default="memory")  # "memory" | "mongodb"

    # --- Audio Constraints ---
    max_audio_upload_mb: int = Field(default=10, ge=1, le=50)

    # --- Staff Admin Auth (Phase 3) ---
    admin_passcode: str = Field(default="")
    admin_token_secret: str = Field(default="")
    admin_token_ttl_minutes: int = Field(default=240, ge=5, le=1440)

    # --- Hard PII boundary for free-form LLM queries ---
    public_collections: tuple[str, ...] = PUBLIC_COLLECTIONS

    @property
    def cors_origins(self) -> list[str]:
        """Parse ALLOWED_ORIGINS into a clean list of non-empty origin strings."""
        origins = [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]
        return [o for o in origins if o != "*"]

    @property
    def max_audio_upload_bytes(self) -> int:
        return self.max_audio_upload_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def is_test(self) -> bool:
        return self.app_env.lower() == "test"

    def missing_core_secrets(self) -> list[str]:
        """Return names of required core environment variables that are unset."""
        required = {
            "MONGODB_URI": self.mongodb_uri,
            "GROQ_API_KEY": self.groq_api_key,
            "DEEPGRAM_API_KEY": self.deepgram_api_key,
        }
        return [name for name, val in required.items() if not val or not val.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
