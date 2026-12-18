"""
Application configuration, loaded from environment variables / .env file.
"""
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKERS = ("insecure", "change-this", "change_this", "changeme", "change-me", "your_", "your-")


def looks_like_placeholder(value: str) -> bool:
    """True for values copied from .env.example or the old built-in defaults."""
    lowered = value.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "TimeGen AI"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"

    # Security
    # No default on purpose: the app must refuse to start without a real secret.
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    # Database
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "timegen"
    POSTGRES_PASSWORD: str = "timegen"
    POSTGRES_DB: str = "timegen_ai"

    # Bootstrap admin
    FIRST_ADMIN_NAME: str = "Admin"
    FIRST_ADMIN_EMAIL: str = "admin@timegen.ai"
    FIRST_ADMIN_PASSWORD: str = "change-this-password"

    # --- AI assistant ---
    # Any OpenAI-compatible server works (Ollama, vLLM, llama.cpp...). Keep it on infrastructure you control.
    LLM_BASE_URL: str = "http://localhost:11434/v1"
    LLM_MODEL: str = "qwen2.5:7b"  # a starting point: confirm with `python -m scripts.check_llm`
    LLM_API_KEY: str = ""
    LLM_TIMEOUT_SECONDS: float = 60.0  # the first request after idle must load the model into memory
    SCHOOL_TIMEZONE: str = "Asia/Kolkata"
    ASSISTANT_RATE_PER_MINUTE: int = 20
    ASSISTANT_RATE_PER_DAY: int = 200
    ASSISTANT_ACTION_TTL_MINUTES: int = 10

    @field_validator("SECRET_KEY")
    @classmethod
    def _secret_must_be_strong(cls, value: str) -> str:
        if len(value) < 32 or looks_like_placeholder(value):
            raise ValueError(
                "SECRET_KEY must be at least 32 characters and not a placeholder. Generate one with: "
                "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
            )
        return value

    @property
    def ASYNC_DATABASE_URL(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def SYNC_DATABASE_URL(self) -> str:
        """Used by Alembic, which drives migrations synchronously."""
        return (
            f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
