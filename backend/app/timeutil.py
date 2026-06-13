"""Vietnam timezone (+7) helpers for job timestamps."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_vn_iso(dt: datetime | None) -> str | None:
    """Format a datetime for API/UI in Vietnam time (UTC+7)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(VN_TZ).strftime("%Y-%m-%dT%H:%M:%S+07:00")