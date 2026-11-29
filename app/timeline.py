"""Day timeline: where each shift bar sits. Pure functions, no DB or HTTP.

The axis runs over the working day from config (05:00–22:00). Positions are
percentages, so the browser does the pixel maths with plain CSS.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from app import config
from app.models import CANCELLED
from app.schedule import CleanerRow, ShiftRow


@dataclass
class Bar:
    row: ShiftRow
    left: float   # % from the start of the axis
    width: float  # % of the axis
    kind: str     # CSS modifier: the shift status, or "ghost" for a cancelled shift


@dataclass
class Lane:
    cleaner_row: CleanerRow
    tracks: list[list[Bar]] = field(default_factory=list)  # bars in one track never overlap


@dataclass
class Timeline:
    hour_marks: list[tuple[str, float]]  # ("06", 5.9) = label and % position
    lanes: list[Lane]
    now_left: float | None = None  # % position of the "now" line, None when now is off the axis


def axis_bounds(day: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(day, time(config.SHIFT_DAY_START_HOUR)),
        datetime.combine(day, time(config.SHIFT_DAY_END_HOUR)),
    )


def axis_percent(moment: datetime, day: date) -> float:
    """Where a moment sits on the axis, 0–100 %. Moments outside the axis are clamped."""
    axis_start, axis_end = axis_bounds(day)
    moment = min(max(moment, axis_start), axis_end)
    return round((moment - axis_start) / (axis_end - axis_start) * 100, 2)


def bar_position(start: datetime, end: datetime, day: date) -> tuple[float, float]:
    """Left and width in % of the axis. Parts outside the axis are cut off."""
    left = axis_percent(start, day)
    return left, round(axis_percent(end, day) - left, 2)


def now_position(now: datetime, day: date) -> float | None:
    """Where the "now" line sits, or None outside the axis (a line clamped to the edge would mislead)."""
    axis_start, axis_end = axis_bounds(day)
    if not axis_start <= now <= axis_end:
        return None
    return axis_percent(now, day)


def hour_marks(day: date) -> list[tuple[str, float]]:
    hours = range(config.SHIFT_DAY_START_HOUR, config.SHIFT_DAY_END_HOUR + 1)
    return [(f"{h:02d}", axis_percent(datetime.combine(day, time(h)), day)) for h in hours]


def stack_bars(bars: list[Bar]) -> list[list[Bar]]:
    """Put bars into tracks so that no two bars in a track overlap (greedy, by start).

    Compares real shift times, not the rounded percentages, so touching shifts
    (08:00 end, 08:00 start) stay on one track.
    """
    tracks: list[list[Bar]] = []
    for bar in sorted(bars, key=lambda b: b.row.shift.start):
        track = next((t for t in tracks if t[-1].row.shift.end <= bar.row.shift.start), None)
        if track is None:
            tracks.append([bar])
        else:
            track.append(bar)
    return tracks or [[]]


def make_bar(row: ShiftRow, day: date, kind: str) -> Bar:
    left, width = bar_position(row.shift.start, row.shift.end, day)
    return Bar(row=row, left=left, width=width, kind=kind)


def bar_kind(row: ShiftRow) -> str:
    """Colour of a bar: its status, or in progress / done once a worked shift has started.
    A cancelled shift is a grey ghost nobody works.

    Open shifts stay in the sick cleaner's row (red/orange) until someone takes
    them; then the shift's cleaner changes and the bar moves to that row.
    """
    if row.shift.status == CANCELLED:
        return "ghost"
    return row.progress or row.shift.status


def build_timeline(
    rows: list[ShiftRow], cleaner_rows: list[CleanerRow], day: date, now: datetime
) -> Timeline:
    lanes = []
    for cleaner_row in cleaner_rows:
        own = [r for r in rows if r.shift.cleaner_id == cleaner_row.cleaner.id]
        lanes.append(Lane(cleaner_row, stack_bars([make_bar(r, day, bar_kind(r)) for r in own])))
    return Timeline(hour_marks=hour_marks(day), lanes=lanes, now_left=now_position(now, day))
