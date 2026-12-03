"""Audio file storage abstraction (local disk by default, S3-ready)."""

from pathlib import Path
from typing import Protocol
from app.config import get_settings


class StorageBackend(Protocol):
    """Interface for storing uploaded audio objects."""

    def save(self, object_key: str, data: bytes) -> str:
        """Persist raw audio bytes and return the stored path or URI."""


class LocalStorage:
    """Stores uploaded audio files on the local filesystem."""

    def __init__(self, base_dir: str) -> None:
        self.base_path = Path(base_dir)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def save(self, object_key: str, data: bytes) -> str:
        target = self.base_path / object_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)


def get_storage() -> StorageBackend:
    """Return the configured storage backend."""
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalStorage(settings.upload_dir)
    raise ValueError(
        f"Unsupported storage backend '{settings.storage_backend}'. "
        "Add an S3Storage adapter using boto3 for object storage in production."
    )
