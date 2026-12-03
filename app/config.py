"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the transcription API and worker."""

    api_key: str = "dev-secret-key"
    max_file_size_mb: int = 100
    allowed_extensions: tuple[str, ...] = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm")

    database_url: str = "sqlite:///./transcriptions.db"
    storage_backend: str = "local"
    upload_dir: str = "uploads"

    use_celery: bool = False
    redis_url: str = "redis://localhost:6379/0"
    max_retries: int = 3

    transcriber_backend: str = "mock"
    whisper_model: str = "base"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def max_file_size_bytes(self) -> int:
        """Maximum allowed upload size in bytes."""
        return self.max_file_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
