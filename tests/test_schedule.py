from datetime import date, datetime

from app.models import NEEDS_REPLACEMENT, NO_CANDIDATES, Cleaner, Shift, Site
from app.schedule import build_day_rows, finnish_date, summarize_day

SITES = [Site(1, "B-kohde", "Espoo", "Espoo"), Site(2, "A-kohde", "Vantaa", "Vantaa")]
CLEANERS = [Cleaner(1, "Matti", "Vantaa")]


def at(hour: int) -> datetime:
    return datetime(2026, 12, 1, hour)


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


def test_finnish_date_has_weekday_and_date():
    assert finnish_date(date(2026, 12, 3)) == "torstai 3.12.2026"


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
    sick = [Cleaner(1, "Matti", "Vantaa", is_sick=True)]
    assert build_day_rows([Shift(1, 1, 1, at(8), at(9))], SITES, sick)[0].cleaner_is_sick


def test_select_row_opens_only_shifts_needing_action():
    from app.schedule import select_row

    shifts = [Shift(1, 1, 1, at(8), at(9)), Shift(2, 1, 1, at(10), at(11), status=NEEDS_REPLACEMENT)]
    rows = build_day_rows(shifts, SITES, CLEANERS)
    assert select_row(rows, 2).shift.id == 2
    assert select_row(rows, 1) is None      # covered shift: nothing to open
    assert select_row(rows, None) is None   # nothing clicked: no panel
    assert select_row(rows, 999) is None


def test_cleaner_rows_are_sorted_by_name_even_when_sick():
    from app.schedule import build_cleaner_rows

    cleaners = [Cleaner(1, "Ville", "x"), Cleaner(2, "Aino", "x", is_sick=True)]
    assert [r.cleaner.name for r in build_cleaner_rows(cleaners, [])] == ["Aino", "Ville"]


def test_select_cleaner_returns_cleaner_with_todays_shifts():
    from app.schedule import build_cleaner_rows, select_cleaner

    shifts = [Shift(1, 1, 1, at(8), at(9)), Shift(2, 2, 2, at(8), at(9))]
    rows = build_day_rows(shifts, SITES, CLEANERS + [Cleaner(2, "Aino", "x")])
    detail = select_cleaner(build_cleaner_rows(CLEANERS, shifts), rows, 1)
    assert detail.cleaner_row.cleaner.name == "Matti"
    assert [r.shift.id for r in detail.shift_rows] == [1]
    assert select_cleaner(build_cleaner_rows(CLEANERS, shifts), rows, 999) is None
