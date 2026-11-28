"""Day timeline: where each shift bar sits. Pure functions, no DB or HTTP.

The axis runs over the working day from config (05:00–22:00). Positions are
percentages, so the browser does the pixel maths with plain CSS.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from app import config
from app.models import CANCELLED, OPEN_STATUSES
from app.schedule import CleanerRow, ShiftRow


@dataclass
class Bar:
    row: ShiftRow
    left: float   # % from the start of the axis
    width: float  # % of the axis
    kind: str     # CSS modifier: the shift status, or "ghost" for a sick cleaner's lost shift


@dataclass
class Lane:
    cleaner_row: CleanerRow | None  # None for the open-shifts lane
    tracks: list[list[Bar]] = field(default_factory=list)  # bars in one track never overlap


@dataclass
class Timeline:
    hour_marks: list[tuple[str, float]]  # ("06", 5.9) = label and % position
    open_lane: Lane
    lanes: list[Lane]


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


def cleaner_bar_kind(row: ShiftRow) -> str:
    """In the cleaner's own lane, a shift they will not work is shown as a ghost."""
    if row.shift.status in OPEN_STATUSES or row.shift.status == CANCELLED:
        return "ghost"
    return row.shift.status


def build_timeline(rows: list[ShiftRow], cleaner_rows: list[CleanerRow], day: date) -> Timeline:
    open_bars = [make_bar(r, day, r.shift.status) for r in rows if r.needs_attention]
    lanes = [
        Lane(
            cleaner_row=cr,
            tracks=stack_bars(
                [make_bar(r, day, cleaner_bar_kind(r)) for r in rows if r.shift.cleaner_id == cr.cleaner.id]
            ),
        )
        for cr in cleaner_rows
    ]
    return Timeline(hour_marks=hour_marks(day), open_lane=Lane(None, stack_bars(open_bars)), lanes=lanes)
