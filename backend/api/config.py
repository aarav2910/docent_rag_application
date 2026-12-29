"""Settings, read from the environment and api/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).parent / ".env", extra="ignore", hide_input_in_errors=True
    )

    supabase_url: str
    supabase_publishable_key: str
    allowed_origin: str = "http://localhost:5173"
    worker_url: str = ""  # where to wake the worker; empty if it runs by itself

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-20b"
    llm_api_key: SecretStr
    openai_api_key: SecretStr  # for embeddings only

    max_documents: int = 30
    max_file_mb: int = 20
    questions_per_minute: int = 5
    questions_per_day: int = 30
    uploads_per_minute: int = 20

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024

    @field_validator("supabase_publishable_key")
    @classmethod
    def only_the_publishable_key(cls, key: str) -> str:
        # A secret key would skip the database rules that keep users apart.
        # The message must not repeat the key.
        if not key.startswith("sb_publishable_"):
            raise ValueError("must be the publishable key (sb_publishable_...)")
        return key


@lru_cache
def get_settings() -> Settings:
    return Settings()
