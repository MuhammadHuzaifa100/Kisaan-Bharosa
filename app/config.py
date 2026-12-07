"""Runtime configuration.

Everything tunable lives here and is read once at import, because the database engine
and the static mount are both built from these values before the first request.
"""

from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

DEVELOPMENT_SECRET = "kisaan-bharosa-dev-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Kisaan Bharosa"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    SECRET_KEY: str = DEVELOPMENT_SECRET
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720

    # Comma separated. Kept as a string because pydantic-settings would try to read a
    # list field as JSON, and a plain comma list is what people actually write in .env.
    CORS_ORIGINS: str = "http://localhost:8000,http://127.0.0.1:8000"

    # Staff accounts cannot be created through the public sign-up form, so an operator
    # provisions the first inspector here.
    BOOTSTRAP_INSPECTOR_EMAIL: str = ""
    BOOTSTRAP_INSPECTOR_PASSWORD: str = ""
    BOOTSTRAP_INSPECTOR_NAME: str = "Quality Assurance Inspector"

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'kisaan_bharosa.db').as_posix()}"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GEMINI_MODEL_FALLBACKS: str = "gemini-2.0-flash"
    ANALYSIS_TIMEOUT_SECONDS: int = 60
    ANALYSIS_MAX_RETRIES: int = 2

    ANALYSIS_RATE_LIMIT_REQUESTS: int = 12
    ANALYSIS_RATE_LIMIT_WINDOW_SECONDS: int = 60
    COMPLAINT_RATE_LIMIT_REQUESTS: int = 5
    COMPLAINT_RATE_LIMIT_WINDOW_SECONDS: int = 600

    MAX_UPLOAD_BYTES: int = 15 * 1024 * 1024
    UPLOAD_DIR: Path = BASE_DIR / "static" / "uploads"

    # The browser path needs no key: the visitor signs into Puter and the model runs on
    # their session. Disable it on a deployment that only trusts the server engine.
    PUTER_AI_ENABLED: bool = True
    PUTER_AI_MODEL: str = "gpt-5.6-luna"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def gemini_models(self) -> list[str]:
        """Primary model first, then the fallbacks in the order they were configured."""
        candidates = [self.GEMINI_MODEL, *self.GEMINI_MODEL_FALLBACKS.split(",")]
        return [name.strip() for name in candidates if name.strip()]

    @property
    def ai_configured(self) -> bool:
        return bool(self.GEMINI_API_KEY.strip())

    @model_validator(mode="after")
    def _secret_key_must_be_real(self) -> "Settings":
        """Refuse to start on a key that anyone reading this file already knows.

        This was only checked in production, which left a development instance signing
        tokens with a published constant: an HS256 key that can be copied out of the
        source forges a session for any account, including an inspector. The same key is
        also what a developer copies to a deployment, so the placeholder is refused
        everywhere and an empty one is refused with it.
        """
        key = self.SECRET_KEY.strip()
        if not key or key == DEVELOPMENT_SECRET:
            raise ValueError(
                "SECRET_KEY is empty or still the development placeholder. Generate one "
                'with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and set '
                "it in .env (or the host's environment) before starting the app."
            )
        return self


settings = Settings()
