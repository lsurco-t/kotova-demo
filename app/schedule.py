"""Builds the 'today' view from plain data. Pure functions, no DB or HTTP."""

from dataclasses import dataclass
from datetime import date

from app.models import NEEDS_REPLACEMENT, NO_CANDIDATES, STATUS_LABELS, Cleaner, Shift, Site

ATTENTION_STATUSES = {NEEDS_REPLACEMENT, NO_CANDIDATES}


@dataclass
class ShiftRow:
    shift: Shift
    site: Site
    cleaner: Cleaner | None

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.shift.status, self.shift.status)

    @property
    def needs_attention(self) -> bool:
        return self.shift.status in ATTENTION_STATUSES


@dataclass
class DaySummary:
    shift_count: int
    site_count: int
    attention_count: int


def build_day_rows(shifts: list[Shift], sites: list[Site], cleaners: list[Cleaner]) -> list[ShiftRow]:
    """Join each shift with its site and cleaner, ordered by start time."""
    sites_by_id = {s.id: s for s in sites}
    cleaners_by_id = {c.id: c for c in cleaners}
    rows = [
        ShiftRow(shift=s, site=sites_by_id[s.site_id], cleaner=cleaners_by_id.get(s.cleaner_id))
        for s in shifts
    ]
    return sorted(rows, key=lambda r: (r.shift.start, r.site.name))


def summarize_day(rows: list[ShiftRow]) -> DaySummary:
    return DaySummary(
        shift_count=len(rows),
        site_count=len({r.site.id for r in rows}),
        attention_count=sum(r.needs_attention for r in rows),
    )


FINNISH_WEEKDAYS = ["maanantai", "tiistai", "keskiviikko", "torstai", "perjantai", "lauantai", "sunnuntai"]


def finnish_date(day: date) -> str:
    """E.g. 'maanantai 30.11.2026'."""
    return f"{FINNISH_WEEKDAYS[day.weekday()]} {day.day}.{day.month}.{day.year}"
