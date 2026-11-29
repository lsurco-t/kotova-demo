from datetime import date, datetime

from app import seed
from app.escalation import (
    cancellation_message,
    cleaner_offer_message,
    earliest_start,
    moved_shift,
    not_needed_message,
    possible_start_times,
    reschedule_message,
    suggest_time_slots,
)
from app.models import NEEDS_REPLACEMENT, Cleaner, Shift, Site

SITE = Site(1, "Kohde", "Vantaa", "Vantaa")


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 1, hour, minute)


# Early enough that the clock does not limit the suggestions.
DAWN = at(4)


def open_shift(start: int = 8, hours: int = 2) -> Shift:
    return Shift(1, 1, 1, at(start), at(start + hours), NEEDS_REPLACEMENT)


def test_moved_shift_keeps_length():
    moved = moved_shift(open_shift(8, 2), at(13, 30))
    assert (moved.start, moved.end) == (at(13, 30), at(15, 30))


def test_start_times_are_nearest_first_and_earlier_wins_ties():
    starts = possible_start_times(open_shift(8), DAWN)
    assert starts[:3] == [at(7, 30), at(8, 30), at(7)]
    assert at(8) not in starts


def test_start_times_stay_inside_working_day():
    starts = possible_start_times(open_shift(8, hours=4), DAWN)
    assert min(starts) == at(5)
    assert max(starts) == at(18)  # 18:00 + 4 h = 22:00, the latest end


def test_earliest_start_leaves_time_to_get_there():
    assert earliest_start(at(5, 30)) == at(6, 30)  # MIN_NOTICE_MINUTES = 60


def test_start_times_never_before_earliest():
    starts = possible_start_times(open_shift(8), earliest=at(9, 15))
    assert min(starts) == at(9, 30)
    assert at(7, 30) not in starts


def test_no_start_times_when_the_day_is_over():
    assert possible_start_times(open_shift(8, hours=2), earliest=at(20, 30)) == []


def test_suggests_only_future_times_even_if_earlier_ones_are_free():
    aino = Cleaner(2, "Aino", "Vantaa")
    busy = Shift(2, 1, 2, at(8), at(9))  # Aino is free at 07:00, but that is already past
    suggestions = suggest_time_slots(open_shift(8), SITE, [aino], [open_shift(8), busy], earliest=at(9))
    assert [s.start for s in suggestions] == [at(9)]


def test_suggests_time_when_busy_cleaner_becomes_free():
    aino = Cleaner(2, "Aino", "Vantaa")
    busy = Shift(2, 1, 2, at(7), at(10))
    suggestions = suggest_time_slots(open_shift(8), SITE, [aino], [open_shift(8), busy], DAWN)
    # 10:00 (2 h later) is nearer than 05:00 (3 h earlier).
    assert [(s.start, s.candidate.cleaner.name) for s in suggestions] == [(at(10), "Aino")]


def test_each_suggestion_has_a_different_cleaner():
    cleaners = [Cleaner(2, "Aino", "Vantaa"), Cleaner(3, "Bertta", "Vantaa")]
    busy = [Shift(2, 1, 2, at(7), at(10)), Shift(3, 1, 3, at(7), at(10))]
    suggestions = suggest_time_slots(open_shift(8), SITE, cleaners, [open_shift(8), *busy], DAWN)
    names = [s.candidate.cleaner.name for s in suggestions]
    assert len(names) == len(set(names)) == 2


def test_no_suggestions_when_nobody_is_ever_free():
    tired = Cleaner(2, "Väsynyt", "Vantaa", max_weekly_hours=1)
    assert suggest_time_slots(open_shift(8), SITE, [tired], [open_shift(8)], DAWN) == []


def test_seed_morning_shift_gets_three_suggestions_sorted_by_time():
    cleaners, sites = seed.make_cleaners(), seed.make_sites()
    week = [s for s in seed.make_shifts(date(2026, 11, 30)) if s.start < datetime(2026, 12, 7)]
    morning = next(s for s in week if s.id == seed.shift_id(date(2026, 12, 1), 1))  # Matti, Tue 06:00
    cleaners[0].sick_days = {morning.start.date()}
    morning.status = NEEDS_REPLACEMENT
    now = morning.start.replace(hour=5, minute=30)
    suggestions = suggest_time_slots(morning, sites[10], cleaners, week, earliest_start(now))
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


def test_offer_for_a_moved_shift_says_the_client_still_has_to_agree():
    same_time = cleaner_offer_message(open_shift(8), SITE, "Pekka Heikkinen")
    moved = Shift(1, 1, 7, at(10), at(12), original_start=at(8), original_end=at(10))
    assert "vahvistan sen vielä asiakkaan kanssa" not in same_time
    assert "vahvistan sen vielä asiakkaan kanssa" in cleaner_offer_message(moved, SITE, "Pekka Heikkinen")


def test_not_needed_message_names_the_shift_and_thanks_the_cleaner():
    message = not_needed_message(open_shift(8), SITE, "Pekka Heikkinen")
    assert message.startswith("Hei Pekka,")
    assert "Kohde ti 1.12. klo 08:00–10:00" in message and "vuoroa ei tarvita" in message
