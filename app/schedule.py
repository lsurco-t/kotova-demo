"""Builds the 'today' view from plain data. Pure functions, no DB or HTTP."""

from dataclasses import dataclass
from datetime import date

from app.models import HANDLED_STATUSES, OPEN_STATUSES, PENDING_STATUSES, STATUS_LABELS, Cleaner, Shift, Site
from app.ranking import weekly_hours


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
        """Open (needs a replacement) or pending (needs an answer recorded)."""
        return self.shift.status in OPEN_STATUSES or self.shift.status in PENDING_STATUSES

    @property
    def cleaner_is_sick(self) -> bool:
        return self.cleaner is not None and self.cleaner.is_sick


@dataclass
class DaySummary:
    shift_count: int
    site_count: int
    attention_count: int


@dataclass
class CleanerRow:
    cleaner: Cleaner
    week_hours: float


def build_cleaner_rows(cleaners: list[Cleaner], shifts: list[Shift]) -> list[CleanerRow]:
    """Each cleaner with this week's hours, by name (a stable order for the timeline rows)."""
    rows = [CleanerRow(c, weekly_hours(c, shifts)) for c in cleaners]
    return sorted(rows, key=lambda r: r.cleaner.name)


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


def current_step(rows: list[ShiftRow]) -> int:
    """Which demo step to highlight: 1 mark sick, 2 pick replacement, 3 done."""
    if any(r.needs_attention for r in rows):
        return 2
    if any(r.shift.status in HANDLED_STATUSES for r in rows):
        return 3
    return 1


def select_row(rows: list[ShiftRow], requested_id: int | None) -> ShiftRow | None:
    """The clicked shift, if it exists and needs action. Covered shifts have nothing to open."""
    return next((r for r in rows if r.shift.id == requested_id and r.needs_attention), None)


@dataclass
class CleanerDetail:
    cleaner_row: CleanerRow
    shift_rows: list[ShiftRow]  # the cleaner's shifts today, including ones they lost


def select_cleaner(
    cleaner_rows: list[CleanerRow], rows: list[ShiftRow], cleaner_id: int | None
) -> CleanerDetail | None:
    """The clicked cleaner with their shifts today, or None."""
    cleaner_row = next((cr for cr in cleaner_rows if cr.cleaner.id == cleaner_id), None)
    if cleaner_row is None:
        return None
    return CleanerDetail(cleaner_row, [r for r in rows if r.shift.cleaner_id == cleaner_id])
