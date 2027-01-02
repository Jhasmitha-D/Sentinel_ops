"""Settings from the environment. In Azure, Key Vault secrets arrive as environment variables.

The process stops at start if a required value is missing or unsafe for the environment.
"""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    # Required everywhere
    app_env: Literal["development", "test", "production"]
    database_url: str
    jwt_secret: str = Field(min_length=32)
    audit_hmac_key: str = Field(min_length=32)
    encryption_key: str
    allowed_origins: str
    platform_admin_email: str

    # The account that owns the tables and runs migrations. Never used by the running application.
    migration_database_url: str = ""

    # AI providers
    openai_api_key: str = ""
    gemini_api_key: str = ""
    lm_studio_base_url: str = ""
    openai_chat_model_low: str = "gpt-6-luna"
    openai_chat_model_strong: str = "gpt-6.2-sol"
    openai_embedding_model: str = "text-embedding-3-small"
    gemini_chat_model_low: str = "gemini-3.5-flash-lite"
    gemini_chat_model_strong: str = "gemini-3.8-flash"
    gemini_embedding_model: str = "gemini-embedding-2"
    lm_studio_chat_model_low: str = ""
    lm_studio_chat_model_strong: str = ""
    lm_studio_embedding_model: str = ""
    # JSON: {"model name": {"input": USD per 1M tokens, "output": USD per 1M tokens}}. Every OpenAI model
    # in use needs a price. Names and prices: official documentation, 1 January 2027.
    model_prices: dict[str, dict[str, Decimal]] = Field(
        default_factory=lambda: {
            "gpt-6-luna": {"input": Decimal("0.10"), "output": Decimal("0.50")},
            "gpt-6.2-sol": {"input": Decimal("2"), "output": Decimal("10")},
            "text-embedding-3-small": {"input": Decimal("0.02"), "output": Decimal("0")},
        }
    )
    azure_ocr_page_price: Decimal = Decimal("0.0015")
    chat_max_output_tokens: int = Field(4000, ge=256, le=32000)
    reasoning_effort: str = "low"
    provider_timeout_seconds: float = 60
    # After this the stronger model is given up and the lighter one answers.
    strong_model_timeout_seconds: float = 25
    # Cosine similarity below these values counts as not relevant. Each model has its own scale.
    similarity_openai: float = 0.25
    similarity_gemini: float = 0.50
    similarity_lm_studio: float = 0.35
    # Fixed offline answers for automated tests. Refused in production.
    ai_provider_fake: bool = False

    # OCR, scanning and files
    azure_ocr_endpoint: str = ""
    azure_ocr_key: str = ""
    clamav_host: str = ""
    file_storage: Literal["blob", "local", "both"] = "local"
    local_storage_path: str = ".local_storage"
    blob_account_url: str = ""
    blob_container: str = "documents"
    # Only for the local Blob Storage emulator. Hosted environments use managed identity.
    blob_connection_string: str = ""

    # Email
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    # Google sign-in
    google_client_id: str = ""
    google_client_secret: str = ""

    # Domain. APP_DOMAIN is the host of the web app, for example app.example.com
    app_domain: str = ""
    # Parent domain shared by the web app and the API, for example example.com
    cookie_domain: str = ""
    next_public_api_url: str = ""

    @field_validator("encryption_key")
    @classmethod
    def _valid_fernet_key(cls, value: str) -> str:
        try:
            Fernet(value.encode())
        except ValueError:
            raise ValueError("must be a Fernet key: 32 bytes, URL-safe Base64") from None
        return value

    @field_validator("database_url", "migration_database_url")
    @classmethod
    def _async_driver(cls, value: str) -> str:
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    @model_validator(mode="after")
    def _environment_rules(self) -> "Settings":
        if not self.origins or "*" in self.origins:
            raise ValueError("ALLOWED_ORIGINS must list exact origins")
        if self.lm_studio_base_url and self.app_env != "development":
            raise ValueError("LM Studio is for local development only; remove LM_STUDIO_BASE_URL")
        if self.file_storage != "local" and not (self.blob_account_url or self.blob_connection_string):
            raise ValueError(
                "Blob Storage needs BLOB_ACCOUNT_URL, or BLOB_CONNECTION_STRING for the emulator"
            )
        unpriced = [
            name
            for name in (
                self.openai_chat_model_low,
                self.openai_chat_model_strong,
                self.openai_embedding_model,
            )
            if not {"input", "output"} <= set(self.model_prices.get(name, {}))
        ]
        if unpriced:
            raise ValueError(f"MODEL_PRICES has no input and output price for: {', '.join(unpriced)}")
        if self.app_env == "production":
            if self.ai_provider_fake:
                raise ValueError("AI_PROVIDER_FAKE is for development and tests only")
            if self.blob_connection_string:
                raise ValueError("BLOB_CONNECTION_STRING is for the local emulator only")
            if self.file_storage != "blob":
                raise ValueError("FILE_STORAGE must be blob in production")
            required = (
                "blob_account_url",
                "openai_api_key",
                "smtp_host",
                "smtp_from",
                "app_domain",
                "cookie_domain",
            )
            missing = [name.upper() for name in required if not getattr(self, name)]
            if missing:
                raise ValueError(f"Missing in production: {', '.join(missing)}")
            if any(not origin.startswith("https://") for origin in self.origins):
                raise ValueError("ALLOWED_ORIGINS must use https in production")
        return self

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def lm_studio_available(self) -> bool:
        return self.app_env == "development"

    @property
    def secure_cookies(self) -> bool:
        return self.app_env != "development"

    @property
    def frontend_url(self) -> str:
        return f"https://{self.app_domain}" if self.app_domain else self.origins[0]


@lru_cache
def get_settings() -> Settings:
    return Settings()
