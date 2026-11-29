from datetime import date, datetime

from app.models import CANCELLED, NEEDS_REPLACEMENT, REASSIGNED, Cleaner, Shift, Site
from app.schedule import build_cleaner_rows, build_day_rows
from app.timeline import Bar, axis_percent, bar_position, build_timeline, hour_marks, now_position, stack_bars

DAY = date(2026, 12, 1)
SITES = [Site(1, "Kohde", "Vantaa", "Vantaa")]


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 1, hour, minute)


NOW = at(5, 30)  # the demo clock


def bar(start: datetime, end: datetime) -> Bar:
    row = build_day_rows([Shift(1, 1, 1, start, end)], SITES, [Cleaner(1, "A", "x")])[0]
    left, width = bar_position(start, end, DAY)
    return Bar(row=row, left=left, width=width, kind="scheduled")


# --- positions ------------------------------------------------------------------

def test_axis_runs_from_five_to_twenty_two():
    assert axis_percent(at(5), DAY) == 0
    assert axis_percent(at(22), DAY) == 100
    assert axis_percent(at(13, 30), DAY) == 50  # 8.5 h of 17 h


def test_times_outside_the_axis_are_clamped():
    assert axis_percent(at(3), DAY) == 0
    assert axis_percent(at(23), DAY) == 100


def test_bar_position_is_left_and_width_in_percent():
    left, width = bar_position(at(13, 30), at(22), DAY)
    assert (left, width) == (50, 50)


def test_now_line_sits_at_the_current_time_on_the_axis():
    assert now_position(at(13, 30), DAY) == 50


def test_now_line_is_hidden_outside_the_axis():
    assert now_position(at(4, 59), DAY) is None
    assert now_position(at(22, 1), DAY) is None


def test_hour_marks_cover_every_hour_of_the_axis():
    marks = hour_marks(DAY)
    assert marks[0] == ("05", 0) and marks[-1] == ("22", 100)
    assert len(marks) == 18


# --- stacking ----------------------------------------------------------------------

def test_bars_that_do_not_overlap_share_one_track():
    tracks = stack_bars([bar(at(14), at(16)), bar(at(6), at(8)), bar(at(8), at(10))])
    assert len(tracks) == 1
    assert [b.row.shift.start.hour for b in tracks[0]] == [6, 8, 14]


def test_touching_shifts_share_a_track_despite_rounding():
    # 05:30–08:00 and 08:00–12:00: rounded percentages add up to 17.650000000000002 > 17.65
    assert len(stack_bars([bar(at(5, 30), at(8)), bar(at(8), at(12))])) == 1


def test_overlapping_bars_go_to_separate_tracks():
    assert len(stack_bars([bar(at(6), at(9)), bar(at(8), at(11)), bar(at(10), at(12))])) == 2


def test_empty_lane_still_has_one_empty_track():
    assert stack_bars([]) == [[]]


# --- whole timeline -------------------------------------------------------------------

def test_open_shift_stays_in_the_sick_cleaners_lane_and_cancelled_is_a_ghost():
    matti = Cleaner(1, "Matti", "Vantaa", sick_days={DAY})
    aino = Cleaner(2, "Aino", "Vantaa")
    shifts = [
        Shift(1, 1, 1, at(6), at(10), NEEDS_REPLACEMENT),
        Shift(2, 1, 2, at(8), at(12)),
        Shift(3, 1, 1, at(15), at(18), CANCELLED),
    ]
    rows = build_day_rows(shifts, SITES, [matti, aino])
    cleaner_rows = build_cleaner_rows([matti, aino], shifts, DAY)
    aino_lane, matti_lane = build_timeline(rows, cleaner_rows, DAY, NOW).lanes
    assert [(b.row.shift.id, b.kind) for b in matti_lane.tracks[0]] == [(1, NEEDS_REPLACEMENT), (3, "ghost")]
    assert [(b.row.shift.id, b.kind) for b in aino_lane.tracks[0]] == [(2, "scheduled")]


def test_reassigned_shift_moves_to_the_new_cleaners_lane():
    matti = Cleaner(1, "Matti", "Vantaa", sick_days={DAY})
    aino = Cleaner(2, "Aino", "Vantaa")
    shifts = [Shift(1, 1, 2, at(6), at(10), REASSIGNED)]  # was Matti's, now Aino's
    rows = build_day_rows(shifts, SITES, [matti, aino])
    cleaner_rows = build_cleaner_rows([matti, aino], shifts, DAY)
    aino_lane, matti_lane = build_timeline(rows, cleaner_rows, DAY, NOW).lanes
    assert [b.kind for b in aino_lane.tracks[0]] == [REASSIGNED]
    assert matti_lane.tracks == [[]]


def test_started_and_finished_shifts_get_progress_colours():
    aino = Cleaner(2, "Aino", "Vantaa")
    shifts = [Shift(1, 1, 2, at(6), at(8)), Shift(2, 1, 2, at(9), at(12)), Shift(3, 1, 2, at(14), at(16))]
    rows = build_day_rows(shifts, SITES, [aino], now=at(10))
    lane = build_timeline(rows, build_cleaner_rows([aino], shifts, DAY), DAY, at(10)).lanes[0]
    assert [b.kind for b in lane.tracks[0]] == ["done", "in_progress", "scheduled"]
