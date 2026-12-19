from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from backend/.env (or process env)."""

    database_url: str = "sqlite:///./data/relay.db"
    llm_provider: str = "heuristic"
    llm_base_url: str = "http://127.0.0.1:3001/v1"
    llm_api_key: str = ""
    llm_model: str = "gemini-3.5-flash-lite"
    llm_fallback_model: str = "offline-parser"
    llm_timeout_seconds: float = 60.0
    llm_fallback_to_heuristic: bool = True
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    llm_thinking: str = "disabled"
    llm_effort: str = "medium"
    session_secret: str = "dev-only-change-me"
    app_env: str = "development"
    inline_worker: bool = True
    storage_dir: str = "./data/uploads"
    frontend_origin: str = "http://127.0.0.1:3000"
    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 30
    rate_limit_upload_per_hour: int = 20
    rate_limit_requests_per_minute: int = 240

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def database_kind(self) -> str:
        return "postgresql" if self.database_url.startswith("postgresql") else "sqlite"

    @property
    def fallback_name(self) -> str:
        return self.llm_fallback_model or "offline-parser"


@lru_cache
def get_settings() -> Settings:
    return Settings()
