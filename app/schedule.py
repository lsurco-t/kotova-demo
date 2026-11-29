"""Builds the day view from plain data. Pure functions, no DB or HTTP."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.config import MISSING_ANSWER_MINUTES
from app.dates import short_date, week_start
from app.models import (
    DONE,
    HANDLED_STATUSES,
    IN_PROGRESS,
    MISSED,
    OPEN_STATUSES,
    OVERDUE,
    PENDING_STATUSES,
    PROGRESS_LABELS,
    STATUS_LABELS,
    UNCONFIRMED,
    WORKED_STATUSES,
    Cleaner,
    Shift,
    Site,
)
from app.ranking import weekly_hours
from app.workflow import is_locked


@dataclass
class ShiftRow:
    shift: Shift
    site: Site
    cleaner: Cleaner | None
    progress: str | None = None  # IN_PROGRESS / DONE for a worked shift, by the clock
    locked: bool = False         # nothing can be changed any more (see workflow.is_locked)

    @property
    def status_label(self) -> str:
        if self.progress:
            return PROGRESS_LABELS[self.progress]
        return STATUS_LABELS.get(self.shift.status, self.shift.status)

    @property
    def needs_attention(self) -> bool:
        """Open (needs a replacement) or pending (needs an answer recorded), and not started yet."""
        waiting = self.shift.status in OPEN_STATUSES or self.shift.status in PENDING_STATUSES
        return waiting and not self.locked

    @property
    def cleaner_is_sick(self) -> bool:
        return self.cleaner is not None and self.cleaner.is_sick_on(self.shift.start.date())


def shift_progress(shift: Shift, now: datetime) -> str | None:
    """How the shift stands by the clock, or None while nothing special has happened:
    worked shifts are in progress / done, offers without an answer become overdue / unconfirmed,
    and open shifts whose time ended without a cleaner were missed."""
    ended = shift.end <= now
    if shift.status in WORKED_STATUSES and shift.start <= now:
        return DONE if ended else IN_PROGRESS
    if shift.status in PENDING_STATUSES:
        if ended:
            return UNCONFIRMED
        return OVERDUE if now >= shift.start + timedelta(minutes=MISSING_ANSWER_MINUTES) else None
    if shift.status in OPEN_STATUSES and ended:
        return MISSED
    return None


@dataclass
class DaySummary:
    shift_count: int
    site_count: int
    attention_count: int


@dataclass
class CleanerRow:
    cleaner: Cleaner
    week_hours: float
    is_sick: bool = False  # on the day shown


def build_cleaner_rows(cleaners: list[Cleaner], week_shifts: list[Shift], day: date) -> list[CleanerRow]:
    """Each cleaner with the week's hours, by name (a stable order for the timeline rows)."""
    rows = [CleanerRow(c, weekly_hours(c, week_shifts), c.is_sick_on(day)) for c in cleaners]
    return sorted(rows, key=lambda r: r.cleaner.name)


def build_day_rows(
    shifts: list[Shift], sites: list[Site], cleaners: list[Cleaner], now: datetime | None = None
) -> list[ShiftRow]:
    """Join each shift with its site and cleaner, ordered by start time. With `now`, locked shifts
    are marked (see workflow.is_locked) and each shift shows its progress by the clock."""
    sites_by_id = {s.id: s for s in sites}
    cleaners_by_id = {c.id: c for c in cleaners}
    rows = [
        ShiftRow(
            shift=s, site=sites_by_id[s.site_id], cleaner=cleaners_by_id.get(s.cleaner_id),
            progress=shift_progress(s, now) if now else None, locked=now is not None and is_locked(s, now),
        )
        for s in shifts
    ]
    return sorted(rows, key=lambda r: (r.shift.start, r.site.name))


def summarize_day(rows: list[ShiftRow]) -> DaySummary:
    return DaySummary(
        shift_count=len(rows),
        site_count=len({r.site.id for r in rows}),
        attention_count=sum(r.needs_attention for r in rows),
    )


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
    shift_rows: list[ShiftRow]  # the cleaner's shifts that day, including ones they lost


def select_cleaner(
    cleaner_rows: list[CleanerRow], rows: list[ShiftRow], cleaner_id: int | None
) -> CleanerDetail | None:
    """The clicked cleaner with their shifts that day, or None."""
    cleaner_row = next((cr for cr in cleaner_rows if cr.cleaner.id == cleaner_id), None)
    if cleaner_row is None:
        return None
    return CleanerDetail(cleaner_row, [r for r in rows if r.shift.cleaner_id == cleaner_id])


# --- day navigation and the demo hint ------------------------------------------

@dataclass
class DayTab:
    day: date
    label: str       # "ti 1.12."
    is_today: bool
    is_past: bool    # read-only
    attention: int   # shifts that still need action that day


@dataclass
class WeekNav:
    tabs: list[DayTab]
    previous_week: date | None  # Monday to link to, or None outside the demo data
    next_week: date | None


def count_attention_by_day(rows: list[ShiftRow]) -> dict[date, int]:
    counts: dict[date, int] = {}
    for row in rows:
        if row.needs_attention:
            counts[row.shift.start.date()] = counts.get(row.shift.start.date(), 0) + 1
    return counts


def build_week_nav(viewed: date, today: date, week_rows: list[ShiftRow], first: date, last: date) -> WeekNav:
    """Tabs for the viewed day's week, with links to the weeks next to it inside [first, last]."""
    monday = week_start(viewed)
    attention = count_attention_by_day(week_rows)
    tabs = [
        DayTab(d, short_date(d), d == today, d < today, attention.get(d, 0))
        for d in (monday + timedelta(days=i) for i in range(7))
    ]
    previous_week, next_week = monday - timedelta(weeks=1), monday + timedelta(weeks=1)
    return WeekNav(
        tabs=tabs,
        previous_week=previous_week if previous_week >= week_start(first) else None,
        next_week=next_week if next_week <= last else None,
    )


def outside_demo_problem(day: date, first: date, last: date) -> str | None:
    """Only the weeks the demo data covers can be shown or changed (this also keeps far-off dates
    like year 9999 from overflowing the week maths)."""
    if not first <= day <= last:
        return f"Demossa on vuorot vain päiville {short_date(first)}–{short_date(last)}"
    return None


def next_demo_day(cleaner: Cleaner, cleaner_shifts: list[Shift], now: datetime) -> date | None:
    """First day the demo cleaner can be marked sick with the whole scenario still ahead:
    not sick yet, and none of their shifts that day has started."""
    days = sorted({s.start.date() for s in cleaner_shifts if s.start.date() >= now.date()})
    for day in days:
        that_day = [s for s in cleaner_shifts if s.start.date() == day]
        if not cleaner.is_sick_on(day) and all(s.start > now for s in that_day):
            return day
    return None
