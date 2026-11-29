from datetime import date, datetime

from app.models import (
    CANCELLED,
    DONE,
    IN_PROGRESS,
    MISSED,
    NEEDS_REPLACEMENT,
    NO_CANDIDATES,
    OFFERED,
    OVERDUE,
    UNCONFIRMED,
    Cleaner,
    Shift,
    Site,
)
from app.schedule import (
    build_cleaner_rows,
    build_day_rows,
    build_week_nav,
    next_demo_day,
    shift_progress,
    summarize_day,
)

DAY = date(2026, 12, 1)  # a Tuesday

SITES = [Site(1, "B-kohde", "Espoo", "Espoo"), Site(2, "A-kohde", "Vantaa", "Vantaa")]
CLEANERS = [Cleaner(1, "Matti", "Vantaa")]


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 1, hour, minute)


def test_rows_are_sorted_by_start_time_then_site_name():
    shifts = [Shift(1, 1, 1, at(10), at(12)), Shift(2, 1, 1, at(8), at(9)), Shift(3, 2, 1, at(10), at(11))]
    rows = build_day_rows(shifts, SITES, CLEANERS)
    assert [r.shift.id for r in rows] == [2, 3, 1]


def test_row_without_cleaner_has_none():
    rows = build_day_rows([Shift(1, 1, None, at(8), at(9))], SITES, CLEANERS)
    assert rows[0].cleaner is None


def test_summary_counts_shifts_sites_and_attention():
    shifts = [
        Shift(1, 1, 1, at(8), at(9)),
        Shift(2, 1, 1, at(10), at(11), status=NEEDS_REPLACEMENT),
        Shift(3, 2, 1, at(12), at(13), status=NO_CANDIDATES),
    ]
    summary = summarize_day(build_day_rows(shifts, SITES, CLEANERS))
    assert (summary.shift_count, summary.site_count, summary.attention_count) == (3, 2, 2)


def test_summary_of_empty_day_is_zero():
    summary = summarize_day([])
    assert (summary.shift_count, summary.site_count, summary.attention_count) == (0, 0, 0)


def test_current_step_follows_the_workflow():
    from app.models import REASSIGNED
    from app.schedule import current_step

    def rows_with(status: str):
        return build_day_rows([Shift(1, 1, 1, at(8), at(9), status=status)], SITES, CLEANERS)

    assert current_step(rows_with("scheduled")) == 1
    assert current_step(rows_with(NEEDS_REPLACEMENT)) == 2
    assert current_step(rows_with(REASSIGNED)) == 3
    assert current_step([]) == 1


def test_row_knows_when_cleaner_is_sick():
    sick = [Cleaner(1, "Matti", "Vantaa", sick_days={DAY})]
    assert build_day_rows([Shift(1, 1, 1, at(8), at(9))], SITES, sick)[0].cleaner_is_sick


def test_row_ignores_sickness_on_another_day():
    sick_tomorrow = [Cleaner(1, "Matti", "Vantaa", sick_days={date(2026, 12, 2)})]
    assert not build_day_rows([Shift(1, 1, 1, at(8), at(9))], SITES, sick_tomorrow)[0].cleaner_is_sick


def test_select_row_opens_only_shifts_needing_action():
    from app.schedule import select_row

    shifts = [Shift(1, 1, 1, at(8), at(9)), Shift(2, 1, 1, at(10), at(11), status=NEEDS_REPLACEMENT)]
    rows = build_day_rows(shifts, SITES, CLEANERS)
    assert select_row(rows, 2).shift.id == 2
    assert select_row(rows, 1) is None      # covered shift: nothing to open
    assert select_row(rows, None) is None   # nothing clicked: no panel
    assert select_row(rows, 999) is None


def test_cleaner_rows_are_sorted_by_name_even_when_sick():
    cleaners = [Cleaner(1, "Ville", "x"), Cleaner(2, "Aino", "x", sick_days={DAY})]
    rows = build_cleaner_rows(cleaners, [], DAY)
    assert [(r.cleaner.name, r.is_sick) for r in rows] == [("Aino", True), ("Ville", False)]


def test_select_cleaner_returns_cleaner_with_todays_shifts():
    from app.schedule import select_cleaner

    shifts = [Shift(1, 1, 1, at(8), at(9)), Shift(2, 2, 2, at(8), at(9))]
    rows = build_day_rows(shifts, SITES, CLEANERS + [Cleaner(2, "Aino", "x")])
    detail = select_cleaner(build_cleaner_rows(CLEANERS, shifts, DAY), rows, 1)
    assert detail.cleaner_row.cleaner.name == "Matti"
    assert [r.shift.id for r in detail.shift_rows] == [1]
    assert select_cleaner(build_cleaner_rows(CLEANERS, shifts, DAY), rows, 999) is None


# --- the clock: progress and locking ----------------------------------------------

def test_worked_shift_is_in_progress_between_start_and_end_then_done():
    shift = Shift(1, 1, 1, at(8), at(10))
    assert shift_progress(shift, at(7)) is None
    assert shift_progress(shift, at(8)) == IN_PROGRESS
    assert shift_progress(shift, at(10)) == DONE


def test_open_shift_is_missed_only_once_its_time_is_over():
    open_shift = Shift(1, 1, 1, at(8), at(10), status=NEEDS_REPLACEMENT)
    assert shift_progress(open_shift, at(9)) is None
    assert shift_progress(open_shift, at(10)) == MISSED
    assert shift_progress(Shift(1, 1, 1, at(8), at(10), status=CANCELLED), at(11)) is None


def test_offer_without_answer_becomes_overdue_then_unconfirmed():
    offered = Shift(1, 1, 1, at(8), at(10), status=OFFERED)
    assert shift_progress(offered, at(8, 14)) is None    # within the 15 min grace
    assert shift_progress(offered, at(8, 15)) == OVERDUE
    assert shift_progress(offered, at(10)) == UNCONFIRMED


def test_worked_shift_locks_at_start_but_open_shift_only_at_end():
    shifts = [Shift(1, 1, 1, at(8), at(10), status=NEEDS_REPLACEMENT), Shift(2, 1, 1, at(8), at(13))]
    open_row, worked_row = build_day_rows(shifts, SITES, CLEANERS, now=at(9))
    assert not open_row.locked and open_row.needs_attention  # can still be moved or cancelled
    assert worked_row.locked
    open_row = build_day_rows(shifts[:1], SITES, CLEANERS, now=at(10))[0]
    assert open_row.locked and not open_row.needs_attention


def test_row_label_shows_progress_once_started():
    row = build_day_rows([Shift(1, 1, 1, at(8), at(10))], SITES, CLEANERS, now=at(11))[0]
    assert row.status_label == "Tehty"


# --- week tabs -----------------------------------------------------------------

FIRST, LAST = date(2026, 11, 30), date(2026, 12, 13)  # two demo weeks, Mon to Sun


def test_week_nav_shows_the_viewed_week_with_past_and_today_marked():
    nav = build_week_nav(DAY, DAY, [], FIRST, LAST)
    assert [t.label for t in nav.tabs][:3] == ["ma 30.11.", "ti 1.12.", "ke 2.12."]
    assert [t.is_past for t in nav.tabs][:3] == [True, False, False]
    assert nav.tabs[1].is_today


def test_week_nav_counts_shifts_needing_action_per_day():
    shifts = [Shift(1, 1, 1, at(8), at(10), status=NEEDS_REPLACEMENT)]
    nav = build_week_nav(DAY, DAY, build_day_rows(shifts, SITES, CLEANERS, now=at(5)), FIRST, LAST)
    assert [t.attention for t in nav.tabs][:3] == [0, 1, 0]


def test_week_nav_links_only_to_weeks_with_demo_data():
    this_week = build_week_nav(DAY, DAY, [], FIRST, LAST)
    assert (this_week.previous_week, this_week.next_week) == (None, date(2026, 12, 7))
    next_week = build_week_nav(date(2026, 12, 9), DAY, [], FIRST, LAST)
    assert (next_week.previous_week, next_week.next_week) == (FIRST, None)


# --- which day the demo hint offers ------------------------------------------------

TOMORROW_SHIFT = Shift(2, 1, 1, datetime(2026, 12, 2, 6), datetime(2026, 12, 2, 10))

def test_demo_day_is_today_while_all_of_todays_shifts_are_ahead():
    matti = CLEANERS[0]
    shifts = [Shift(1, 1, 1, at(6), at(10)), TOMORROW_SHIFT]
    assert next_demo_day(matti, shifts, now=at(5)) == DAY


def test_demo_day_moves_to_the_next_day_once_a_shift_has_started():
    matti = CLEANERS[0]
    shifts = [Shift(1, 1, 1, at(6), at(10)), TOMORROW_SHIFT]
    assert next_demo_day(matti, shifts, now=at(7)) == date(2026, 12, 2)


def test_demo_day_skips_days_the_cleaner_is_already_sick_and_can_run_out():
    matti = Cleaner(1, "Matti", "Vantaa", sick_days={DAY})
    assert next_demo_day(matti, [Shift(1, 1, 1, at(6), at(10))], now=at(5)) is None
