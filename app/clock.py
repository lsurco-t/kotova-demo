"""Current time in Finland. The server may run in UTC, the cleaners do not."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.config import TIMEZONE


def local_now() -> datetime:
    """Finnish wall-clock time without tzinfo, matching how shifts are stored."""
    return datetime.now(ZoneInfo(TIMEZONE)).replace(tzinfo=None)


def local_today() -> date:
    return local_now().date()
