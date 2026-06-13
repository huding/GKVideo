"""API-key authentication for the public (third-party) API."""
from __future__ import annotations

from fastapi import Header, HTTPException

from .config import settings


def require_api_key(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> None:
    """Accept either `Authorization: Bearer <key>` or `X-API-Key: <key>`."""
    key = None
    if authorization and authorization.lower().startswith("bearer "):
        key = authorization[7:].strip()
    elif x_api_key:
        key = x_api_key.strip()
    if not key:
        raise HTTPException(status_code=401, detail="Missing API key")
    if key != settings.API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")