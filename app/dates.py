"""Calendar helpers and Finnish date texts. Pure functions, no DB or HTTP."""

from datetime import date, datetime, time, timedelta

FINNISH_WEEKDAYS = ["maanantai", "tiistai", "keskiviikko", "torstai", "perjantai", "lauantai", "sunnuntai"]
SHORT_WEEKDAYS = ["ma", "ti", "ke", "to", "pe", "la", "su"]


def week_start(day: date) -> date:
    """Monday of the day's week. Weekly hour limits count Monday to Sunday."""
    return day - timedelta(days=day.weekday())


def day_bounds(first_day: date, days: int) -> tuple[datetime, datetime]:
    """From the start of `first_day` to the start of the day `days` later."""
    start = datetime.combine(first_day, time.min)
    return start, start + timedelta(days=days)


def finnish_date(day: date) -> str:
    """E.g. 'maanantai 30.11.2026'."""
    return f"{FINNISH_WEEKDAYS[day.weekday()]} {day.day}.{day.month}.{day.year}"


def short_date(day: date) -> str:
    """E.g. 'ma 30.11.'"""
    return f"{SHORT_WEEKDAYS[day.weekday()]} {day.day}.{day.month}."


def log_time(moment: datetime, today: date) -> str:
    """'16:48' today, 'su 29.11. 16:48' on other days (the log spans the whole demo period)."""
    if moment.date() == today:
        return f"{moment:%H:%M}"
    return f"{short_date(moment.date())} {moment:%H:%M}"


def relative_day(day: date, today: date) -> str:
    """'tänään', 'huomenna', or the short date."""
    if day == today:
        return "tänään"
    if day == today + timedelta(days=1):
        return "huomenna"
    return short_date(day)
