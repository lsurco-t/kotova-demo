from datetime import datetime

from app import seed
from app.models import (
    CANCELLED,
    NEEDS_REPLACEMENT,
    NO_CANDIDATES,
    REASSIGNED,
    RESCHEDULED,
    SCHEDULED,
    Cleaner,
    Shift,
    Site,
)
from app.workflow import (
    cancellation_problem,
    changed_statuses,
    find_affected_shifts,
    plan_cancellation,
    plan_reassignment,
    plan_sickness,
    reassignment_log_message,
    reassignment_problem,
    refresh_open_statuses,
    reschedule_problem,
    sickness_log_message,
)

MATTI = Cleaner(1, "Matti", "Vantaa")
AINO = Cleaner(2, "Aino", "Espoo")
SITE = Site(1, "Kohde", "Vantaa", "Vantaa")


def make_shift(shift_id: int, cleaner_id: int | None, status: str = SCHEDULED, start: int = 8) -> Shift:
    begin = datetime(2026, 12, 1, start)
    return Shift(shift_id, 1, cleaner_id, begin, begin.replace(hour=start + 2), status)


# --- affected shifts and statuses -------------------------------------------

def test_affected_shifts_are_the_sick_cleaners_covered_shifts():
    shifts = [make_shift(1, 1), make_shift(2, 2), make_shift(3, 1, REASSIGNED)]
    assert [s.id for s in find_affected_shifts(MATTI, shifts)] == [1, 3]


def test_shifts_already_open_are_not_affected_again():
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT), make_shift(2, 1, NO_CANDIDATES)]
    assert find_affected_shifts(MATTI, shifts) == []


def test_open_shift_with_candidate_needs_replacement():
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT)]
    assert refresh_open_statuses(shifts, [SITE], [MATTI, AINO]) == {1: NEEDS_REPLACEMENT}


def test_open_shift_without_candidates_is_flagged():
    busy_aino = make_shift(2, 2, start=9)  # overlaps 08-10
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT), busy_aino]
    assert refresh_open_statuses(shifts, [SITE], [MATTI, AINO]) == {1: NO_CANDIDATES}


def test_covered_shifts_are_not_rechecked():
    assert refresh_open_statuses([make_shift(1, 1)], [SITE], [MATTI]) == {}


def test_changed_statuses_drops_unchanged():
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT), make_shift(2, 1, SCHEDULED)]
    assert changed_statuses(shifts, {1: NEEDS_REPLACEMENT, 2: NO_CANDIDATES}) == {2: NO_CANDIDATES}


# --- sickness plan ------------------------------------------------------------

def test_plan_sickness_flags_each_affected_shift():
    shifts = [make_shift(1, 1), make_shift(2, 1, start=12), make_shift(3, 2, start=12)]
    plan = plan_sickness(MATTI, [MATTI, AINO], [SITE], shifts)
    # 08-10: Aino is free. 12-14: Aino has her own shift at the same time.
    assert plan.statuses == {1: NEEDS_REPLACEMENT, 2: NO_CANDIDATES}
    assert plan.message == (
        "Matti merkitty sairaaksi. 2 vuoroa tarvitsee sijaisen. 1 vuorolle ei löydy sijaista."
    )


def test_plan_sickness_removes_sick_cleaner_from_other_open_shifts():
    # Aino was the only candidate for Matti's open shift; when she gets sick, it has none.
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT)]
    plan = plan_sickness(AINO, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: NO_CANDIDATES}


def test_sickness_log_message_without_shifts():
    assert sickness_log_message(MATTI, 0, 0) == "Matti merkitty sairaaksi. Ei vuoroja tänään."


def test_seed_sickness_flags_morning_red_and_afternoon_open():
    cleaners, sites, shifts = seed.make_cleaners(), seed.make_sites(), seed.make_shifts()
    plan = plan_sickness(cleaners[0], cleaners, sites, shifts)
    assert plan.statuses == {1: NO_CANDIDATES, 10: NEEDS_REPLACEMENT}


# --- reassignment -------------------------------------------------------------

def test_open_shift_can_be_given_to_eligible_cleaner():
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    assert reassignment_problem(shift, AINO, [shift]) is None


def test_covered_shift_cannot_be_reassigned():
    shift = make_shift(1, 1, SCHEDULED)
    assert reassignment_problem(shift, AINO, [shift]) == "Vuoro ei tarvitse sijaista."


def test_reassignment_rejects_cleaner_over_weekly_limit():
    tired = Cleaner(3, "Väsynyt", "Vantaa", max_weekly_hours=37.5, hours_before_today=37)
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    problem = reassignment_problem(shift, tired, [shift])
    assert problem == "Väsynyt ei voi ottaa vuoroa: viikkotunnit ylittyisivät (39 / 37.5 h)."


def test_reassignment_rejects_cleaner_with_overlapping_shift():
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    problem = reassignment_problem(shift, AINO, [shift, make_shift(2, 2, start=9)])
    assert problem.startswith("Aino ei voi ottaa vuoroa: päällekkäinen vuoro")


def test_plan_reassignment_marks_shift_and_rechecks_others():
    # Aino takes 08-10, so she can no longer cover the open 09-11 shift.
    first = make_shift(1, 1, NEEDS_REPLACEMENT)
    second = make_shift(2, 1, NEEDS_REPLACEMENT, start=9)
    plan = plan_reassignment(first, AINO, [MATTI, AINO], [SITE], [first, second])
    assert plan.statuses == {1: REASSIGNED, 2: NO_CANDIDATES}
    assert plan.message == "Kohde 08:00–10:00: Matti → Aino."


def test_reassignment_log_message_without_old_cleaner():
    message = reassignment_log_message(make_shift(1, None), SITE, None, AINO)
    assert message == "Kohde 08:00–10:00: ei tekijää → Aino."


# --- moving and cancelling ---------------------------------------------------

def test_reschedule_rejects_time_outside_allowed_slots():
    shift = make_shift(1, 1, NO_CANDIDATES)
    odd_time = datetime(2026, 12, 1, 8, 10)
    assert reschedule_problem(shift, odd_time, AINO, [shift]) == "Ehdotettu aika ei ole sallittu."


def test_reschedule_rejects_cleaner_busy_at_new_time():
    shift = make_shift(1, 1, NO_CANDIDATES)
    busy = make_shift(2, 2, start=12)
    problem = reschedule_problem(shift, datetime(2026, 12, 1, 12), AINO, [shift, busy])
    assert problem.startswith("Aino ei voi ottaa vuoroa: päällekkäinen vuoro")


def test_reschedule_allows_free_cleaner_at_new_time():
    shift = make_shift(1, 1, NO_CANDIDATES)
    busy = make_shift(2, 2, start=8)  # busy at the old time only
    assert reschedule_problem(shift, datetime(2026, 12, 1, 12), AINO, [shift, busy]) is None


def test_plan_reschedule_moves_shift_and_logs_new_time():
    shift = make_shift(1, 1, NO_CANDIDATES)
    plan = plan_reassignment(shift, AINO, [MATTI, AINO], [SITE], [shift], new_start=datetime(2026, 12, 1, 12))
    assert plan.statuses == {1: RESCHEDULED}
    moved = plan.updated_shift
    assert (moved.start.hour, moved.end.hour, moved.cleaner_id) == (12, 14, 2)
    assert plan.message == (
        "Kohde 08:00–10:00: Matti → Aino. Siirretty klo 12:00–14:00, asiakkaalle ilmoitettu."
    )


def test_only_open_shift_can_be_cancelled():
    assert cancellation_problem(make_shift(1, 1, NO_CANDIDATES)) is None
    assert cancellation_problem(make_shift(1, 1, SCHEDULED)) == "Vain sijaista odottavan vuoron voi perua."


def test_plan_cancellation_sets_status_and_logs():
    plan = plan_cancellation(make_shift(1, 1, NO_CANDIDATES), SITE)
    assert plan.statuses == {1: CANCELLED}
    assert plan.message == "Kohde 08:00–10:00 peruttu, asiakkaalle ilmoitettu."


def test_plan_sickness_marks_the_cleaner_sick():
    assert plan_sickness(MATTI, [MATTI], [SITE], []).sick_cleaner_id == 1
