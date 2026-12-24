from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Defaults to local SQLite; Neon URLs come from .env or the deployment environment.
    database_url: str = "sqlite:///./twiggy.db"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
