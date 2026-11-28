from datetime import datetime

from app import seed
from app.escalation import (
    cancellation_message,
    moved_shift,
    possible_start_times,
    reschedule_message,
    suggest_time_slots,
)
from app.models import NEEDS_REPLACEMENT, Cleaner, Shift, Site

SITE = Site(1, "Kohde", "Vantaa", "Vantaa")


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 1, hour, minute)


def open_shift(start: int = 8, hours: int = 2) -> Shift:
    return Shift(1, 1, 1, at(start), at(start + hours), NEEDS_REPLACEMENT)


def test_moved_shift_keeps_length():
    moved = moved_shift(open_shift(8, 2), at(13, 30))
    assert (moved.start, moved.end) == (at(13, 30), at(15, 30))


def test_start_times_are_nearest_first_and_earlier_wins_ties():
    starts = possible_start_times(open_shift(8))
    assert starts[:3] == [at(7, 30), at(8, 30), at(7)]
    assert at(8) not in starts


def test_start_times_stay_inside_working_day():
    starts = possible_start_times(open_shift(8, hours=4))
    assert min(starts) == at(5)
    assert max(starts) == at(18)  # 18:00 + 4 h = 22:00, the latest end


def test_suggests_time_when_busy_cleaner_becomes_free():
    aino = Cleaner(2, "Aino", "Vantaa")
    busy = Shift(2, 1, 2, at(7), at(10))
    suggestions = suggest_time_slots(open_shift(8), SITE, [aino], [open_shift(8), busy])
    # 10:00 (2 h later) is nearer than 05:00 (3 h earlier).
    assert [(s.start, s.candidate.cleaner.name) for s in suggestions] == [(at(10), "Aino")]


def test_each_suggestion_has_a_different_cleaner():
    cleaners = [Cleaner(2, "Aino", "Vantaa"), Cleaner(3, "Bertta", "Vantaa")]
    busy = [Shift(2, 1, 2, at(7), at(10)), Shift(3, 1, 3, at(7), at(10))]
    suggestions = suggest_time_slots(open_shift(8), SITE, cleaners, [open_shift(8), *busy])
    names = [s.candidate.cleaner.name for s in suggestions]
    assert len(names) == len(set(names)) == 2


def test_no_suggestions_when_nobody_is_ever_free():
    tired = Cleaner(2, "Väsynyt", "Vantaa", max_weekly_hours=1)
    assert suggest_time_slots(open_shift(8), SITE, [tired], [open_shift(8)]) == []


def test_seed_morning_shift_gets_three_suggestions_sorted_by_time():
    cleaners, sites, shifts = seed.make_cleaners(), seed.make_sites(), seed.make_shifts()
    cleaners[0].is_sick = True
    shifts[0].status = NEEDS_REPLACEMENT
    suggestions = suggest_time_slots(shifts[0], sites[10], cleaners, shifts)
    assert [f"{s.start:%H:%M} {s.candidate.cleaner.name}" for s in suggestions] == [
        "08:00 Pekka Heikkinen",
        "08:30 Ville Järvinen",
        "09:00 Aino Korhonen",
    ]


def test_reschedule_message_has_old_and_new_time():
    message = reschedule_message(open_shift(8), SITE, at(13), at(15))
    assert "Kohde" in message and "08:00–10:00" in message and "13:00–15:00" in message


def test_cancellation_message_has_site_and_time():
    message = cancellation_message(open_shift(8), SITE)
    assert "Kohde" in message and "perumaan" in message and "08:00–10:00" in message
