from dataclasses import replace
from datetime import datetime

from app import seed
from app.models import (
    CANCELLED,
    CLIENT_PENDING,
    NEEDS_REPLACEMENT,
    NO_CANDIDATES,
    OFFERED,
    REASSIGNED,
    RESCHEDULED,
    SCHEDULED,
    Cleaner,
    Shift,
    Site,
)
from app.workflow import (
    CLIENT_ACCEPTS,
    CLIENT_DECLINES_CANCEL,
    CLIENT_DECLINES_RESTORE,
    answer_problem,
    cancellation_problem,
    changed_statuses,
    find_affected_shifts,
    offer_problem,
    plan_cancellation,
    plan_cleaner_answer,
    plan_client_answer,
    plan_offer,
    plan_sickness,
    refresh_open_statuses,
    reschedule_problem,
    sickness_log_message,
    stale_problem,
)

MATTI = Cleaner(1, "Matti", "Vantaa")
AINO = Cleaner(2, "Aino", "Espoo")
SITE = Site(1, "Kohde", "Vantaa", "Vantaa")


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 1, hour, minute)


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


# --- offering a shift --------------------------------------------------------

def test_open_shift_can_be_offered_to_eligible_cleaner():
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    assert offer_problem(shift, AINO, [shift]) is None


def test_covered_shift_cannot_be_offered():
    shift = make_shift(1, 1, SCHEDULED)
    assert offer_problem(shift, AINO, [shift]) == "Vuoro ei tarvitse sijaista."


def test_offer_rejects_cleaner_over_weekly_limit():
    tired = Cleaner(3, "Väsynyt", "Vantaa", max_weekly_hours=37.5, hours_before_today=37)
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    problem = offer_problem(shift, tired, [shift])
    assert problem == "Väsynyt ei voi ottaa vuoroa: viikkotunnit ylittyisivät (39 / 37.5 h)."


def test_offer_rejects_cleaner_with_overlapping_shift():
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    problem = offer_problem(shift, AINO, [shift, make_shift(2, 2, start=9)])
    assert problem.startswith("Aino ei voi ottaa vuoroa: päällekkäinen vuoro")


def test_offer_rejects_cleaner_who_declined_this_shift():
    shift = replace(make_shift(1, 1, NEEDS_REPLACEMENT), declined_cleaner_ids={2})
    assert offer_problem(shift, AINO, [shift]) == "Aino ei voi ottaa vuoroa: kieltäytyi tästä vuorosta."


def test_plan_offer_reserves_cleaner_and_remembers_original():
    # Aino is offered 08-10, so her time is reserved and she can no longer cover the open 09-11 shift.
    first = make_shift(1, 1, NEEDS_REPLACEMENT)
    second = make_shift(2, 1, NEEDS_REPLACEMENT, start=9)
    plan = plan_offer(first, AINO, [MATTI, AINO], [SITE], [first, second])
    assert plan.statuses == {1: OFFERED, 2: NO_CANDIDATES}
    offered = plan.updated_shift
    assert (offered.cleaner_id, offered.original_cleaner_id, offered.original_start) == (2, 1, at(8))
    assert plan.message == "Kohde 08:00–10:00: tarjottu – Aino."


def test_plan_offer_at_new_time_moves_the_shift():
    shift = make_shift(1, 1, NO_CANDIDATES)
    plan = plan_offer(shift, AINO, [MATTI, AINO], [SITE], [shift], new_start=at(12))
    moved = plan.updated_shift
    assert (moved.start, moved.end, moved.is_moved) == (at(12), at(14), True)
    assert plan.message == "Kohde 08:00–10:00: tarjottu klo 12:00–14:00 – Aino."


# --- moving ---------------------------------------------------------------------

DAWN = at(4)  # early enough that the clock does not limit the allowed times


def test_reschedule_rejects_time_outside_allowed_slots():
    shift = make_shift(1, 1, NO_CANDIDATES)
    assert reschedule_problem(shift, at(8, 10), AINO, [shift], DAWN) == "Ehdotettu aika ei ole sallittu."


def test_reschedule_rejects_time_that_is_too_soon():
    shift = make_shift(1, 1, NO_CANDIDATES)
    problem = reschedule_problem(shift, at(12), AINO, [shift], earliest=at(12, 15))
    assert problem == "Ehdotettu aika ei ole sallittu."


def test_reschedule_rejects_cleaner_busy_at_new_time():
    shift = make_shift(1, 1, NO_CANDIDATES)
    busy = make_shift(2, 2, start=12)
    problem = reschedule_problem(shift, at(12), AINO, [shift, busy], DAWN)
    assert problem.startswith("Aino ei voi ottaa vuoroa: päällekkäinen vuoro")


def test_reschedule_allows_free_cleaner_at_new_time():
    shift = make_shift(1, 1, NO_CANDIDATES)
    busy = make_shift(2, 2, start=8)  # busy at the old time only
    assert reschedule_problem(shift, at(12), AINO, [shift, busy], DAWN) is None


# --- the cleaner's answer -------------------------------------------------------

def offered_to_aino(new_start: datetime | None = None) -> tuple[Shift, list[Shift]]:
    shift = make_shift(1, 1, NO_CANDIDATES)
    offered = plan_offer(shift, AINO, [MATTI, AINO], [SITE], [shift], new_start=new_start).updated_shift
    offered = replace(offered, status=OFFERED)
    return offered, [offered]


def test_answer_is_only_accepted_when_waiting_for_it():
    assert answer_problem(make_shift(1, 2, OFFERED), OFFERED) is None
    assert answer_problem(make_shift(1, 2, REASSIGNED), OFFERED) == "Vuoro ei odota tätä vastausta."


def test_cleaner_yes_confirms_the_replacement():
    shift, shifts = offered_to_aino()
    plan = plan_cleaner_answer(shift, True, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: REASSIGNED}
    assert plan.message == "Kohde 08:00–10:00: Aino hyväksyi. Matti → Aino."


def test_cleaner_yes_to_a_moved_shift_waits_for_the_client():
    shift, shifts = offered_to_aino(new_start=at(12))
    plan = plan_cleaner_answer(shift, True, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: CLIENT_PENDING}
    assert plan.message == "Kohde: Aino hyväksyi siirron klo 12:00–14:00. Odotetaan asiakasta."


def test_cleaner_no_reopens_at_original_time_and_excludes_them():
    shift, shifts = offered_to_aino(new_start=at(12))
    plan = plan_cleaner_answer(shift, False, [MATTI, AINO], [SITE], shifts)
    back = plan.updated_shift
    assert (back.cleaner_id, back.start, back.declined_cleaner_ids) == (1, at(8), {2})
    assert plan.statuses == {1: NO_CANDIDATES}  # Aino declined, Matti is the original: nobody left
    assert plan.message == "Kohde 08:00–10:00: Aino kieltäytyi. Vuoro on taas avoin."


# --- the client's answer ---------------------------------------------------------

def client_pending_with_aino() -> tuple[Shift, list[Shift]]:
    shift, _ = offered_to_aino(new_start=at(12))
    shift = replace(shift, status=CLIENT_PENDING)
    return shift, [shift]


def test_client_accepts_new_time():
    shift, shifts = client_pending_with_aino()
    plan = plan_client_answer(shift, CLIENT_ACCEPTS, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: RESCHEDULED}
    assert plan.message == "Kohde: asiakas hyväksyi uuden ajan klo 12:00–14:00. Matti → Aino."


def test_client_does_not_want_service_cancels_and_frees_cleaner():
    shift, shifts = client_pending_with_aino()
    plan = plan_client_answer(shift, CLIENT_DECLINES_CANCEL, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses[1] == CANCELLED
    back = plan.updated_shift
    assert (back.cleaner_id, back.start) == (1, at(8))  # Aino no longer holds the shift
    assert plan.message == "Kohde 08:00–10:00: asiakas ei halua uutta aikaa, vuoro peruttu."


def test_client_wants_original_time_reopens_shift():
    shift, shifts = client_pending_with_aino()
    plan = plan_client_answer(shift, CLIENT_DECLINES_RESTORE, [MATTI, AINO], [SITE], shifts)
    back = plan.updated_shift
    assert (back.cleaner_id, back.start, back.declined_cleaner_ids) == (1, at(8), set())
    assert plan.statuses == {1: NEEDS_REPLACEMENT}  # Aino did not decline, she can be asked for 08:00
    assert plan.message == "Kohde: asiakas ei hyväksynyt uutta aikaa. Vuoro palautettu klo 08:00–10:00."


def test_only_open_shift_can_be_cancelled():
    assert cancellation_problem(make_shift(1, 1, NO_CANDIDATES)) is None
    assert cancellation_problem(make_shift(1, 1, SCHEDULED)) == "Vain sijaista odottavan vuoron voi perua."


def test_plan_cancellation_sets_status_and_logs():
    plan = plan_cancellation(make_shift(1, 1, NO_CANDIDATES), SITE)
    assert plan.statuses == {1: CANCELLED}
    assert plan.message == "Kohde 08:00–10:00 peruttu, asiakkaalle ilmoitettu."


def test_plan_sickness_marks_the_cleaner_sick():
    assert plan_sickness(MATTI, [MATTI], [SITE], []).sick_cleaner_id == 1


# --- outdated page ------------------------------------------------------------

def test_stale_problem_when_shift_changed_since_page_was_shown():
    shift = replace(make_shift(1, 1), version=3)
    assert stale_problem(shift, seen_version=3) is None
    assert stale_problem(shift, seen_version=2).startswith("Vuoroa on muutettu")
