from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INGESTION_")

    service_secret: SecretStr | None = None
    database_url: str | None = None
    store_backend: Literal["memory", "postgres"] = "memory"
    model_base_url: str | None = None
    model_name: str = "fake"
    model_api_key: SecretStr | None = None
    model_version: str = "unspecified"
    model_timeout_seconds: float = 120.0
    embedding_dimensions: int = 1024
    max_file_bytes: int = 20_000_000
    max_pages: int = 200
    max_passages: int = 2000
    max_passage_words: int = 600


@lru_cache
def get_settings() -> Settings:
    return Settings()
