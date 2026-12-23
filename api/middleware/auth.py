from __future__ import annotations

from secrets import compare_digest

from fastapi import Header, HTTPException, status

from core.config import settings


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if not x_api_key or not x_api_key.strip() or not compare_digest(
        x_api_key.encode(), settings.arda_api_key.encode()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="unauthorized",
        )
