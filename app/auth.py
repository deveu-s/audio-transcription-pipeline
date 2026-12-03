"""Simple API key authentication dependency."""

import secrets
from fastapi import Header, HTTPException, status
from app.config import get_settings


def verify_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    """Validate the X-API-Key header against the configured API key."""
    settings = get_settings()
    if not x_api_key or not secrets.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )
    return x_api_key
