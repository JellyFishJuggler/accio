from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _sqlalchemy_url(url: str) -> str:
    # psycopg3 is the installed Postgres driver; SQLAlchemy defaults plain postgresql:// to psycopg2.
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


class Settings(BaseSettings):
    # Defaults to local SQLite; Neon URLs come from .env.local (pulled by neon deploy) or .env.
    database_url: str = "sqlite:///./twiggy.db"
    database_url_unpooled: str | None = None
    # Gemini Flash for the chat agent; read from the environment or .env files.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # Later files override earlier ones; real environment variables override all files.
    model_config = SettingsConfigDict(env_file=(".env", ".env.local"), extra="ignore")

    @field_validator("database_url", "database_url_unpooled", mode="before")
    @classmethod
    def _use_psycopg(cls, value):
        return _sqlalchemy_url(value) if isinstance(value, str) else value


settings = Settings()
