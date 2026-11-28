"""Current time in Finland. The server may run in UTC, the cleaners do not."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.config import DEMO_TIME, TIMEZONE


def local_now() -> datetime:
    """Finnish wall-clock time without tzinfo, matching how shifts are stored."""
    return datetime.now(ZoneInfo(TIMEZONE)).replace(tzinfo=None)


def local_today() -> date:
    return local_now().date()


def planning_now() -> datetime:
    """"Now" for planning decisions (which times are still possible). Fixed in the demo,
    see config.DEMO_TIME. Log entries still use the real time."""
    if DEMO_TIME is None:
        return local_now()
    return datetime.combine(local_today(), DEMO_TIME)
