from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INGESTION_")

    service_secret: SecretStr | None = None
    database_url: str | None = None
    store_backend: Literal["memory", "postgres"] = "memory"
    operation_stale_seconds: int = 900
    operation_max_attempts: int = 3
    worker_recovery_interval_seconds: float = 30.0
    max_request_bytes: int = 5_000_000
    log_level: str = "INFO"
    model_base_url: str | None = None
    model_name: str = "fake"
    model_api_key: SecretStr | None = None
    model_version: str = "unspecified"
    model_timeout_seconds: float = 120.0
    model_json_mode: Literal["json_schema", "json_object"] = "json_schema"
    embedding_base_url: str | None = None
    embedding_model: str = "bge-m3"
    embedding_model_version: str = "unspecified"
    embedding_api_key: SecretStr | None = None
    embedding_dimensions: int = 1024
    file_allowed_hosts: list[str] = []
    file_allow_http: bool = False
    file_timeout_seconds: float = 60.0
    max_file_bytes: int = 20_000_000
    max_pages: int = 200
    max_passages: int = 2000
    max_passage_words: int = 600


@lru_cache
def get_settings() -> Settings:
    return Settings()
