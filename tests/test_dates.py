from datetime import date

from app.dates import day_bounds, finnish_date, relative_day, short_date, week_start

TUESDAY = date(2026, 12, 1)


def test_finnish_date_has_weekday_and_date():
    assert finnish_date(date(2026, 12, 3)) == "torstai 3.12.2026"


def test_short_date_has_short_weekday():
    assert short_date(TUESDAY) == "ti 1.12."


def test_week_starts_on_monday():
    assert week_start(TUESDAY) == date(2026, 11, 30)
    assert week_start(date(2026, 11, 30)) == date(2026, 11, 30)
    assert week_start(date(2026, 12, 6)) == date(2026, 11, 30)  # Sunday belongs to the same week


def test_relative_day_names_today_and_tomorrow():
    assert relative_day(TUESDAY, TUESDAY) == "tänään"
    assert relative_day(date(2026, 12, 2), TUESDAY) == "huomenna"
    assert relative_day(date(2026, 12, 4), TUESDAY) == "pe 4.12."


def test_day_bounds_cover_whole_days():
    start, end = day_bounds(TUESDAY, 7)
    assert (start.isoformat(), end.isoformat()) == ("2026-12-01T00:00:00", "2026-12-08T00:00:00")


def test_log_time_adds_the_day_for_other_days():
    from datetime import datetime

    from app.dates import log_time

    assert log_time(datetime(2026, 12, 1, 16, 48), TUESDAY) == "16:48"
    assert log_time(datetime(2026, 11, 29, 16, 48), TUESDAY) == "su 29.11. 16:48"
