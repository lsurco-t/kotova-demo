from dataclasses import replace
from datetime import date, datetime, timedelta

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
    sickness_problem,
    stale_problem,
    started_problem,
)

MATTI = Cleaner(1, "Matti", "Vantaa")
AINO = Cleaner(2, "Aino", "Espoo")
SITE = Site(1, "Kohde", "Vantaa", "Vantaa")
DAY = date(2026, 12, 1)  # Tuesday
NOW = datetime(2026, 12, 1, 5, 0)  # before every test shift


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 1, hour, minute)


def make_shift(shift_id: int, cleaner_id: int | None, status: str = SCHEDULED, start: int = 8) -> Shift:
    begin = datetime(2026, 12, 1, start)
    return Shift(shift_id, 1, cleaner_id, begin, begin.replace(hour=start + 2), status)


# --- affected shifts and statuses -------------------------------------------

def test_affected_shifts_are_the_sick_cleaners_covered_shifts():
    shifts = [make_shift(1, 1), make_shift(2, 2), make_shift(3, 1, REASSIGNED)]
    assert [s.id for s in find_affected_shifts(MATTI, DAY, shifts, NOW)] == [1, 3]


def test_shifts_already_open_are_not_affected_again():
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT), make_shift(2, 1, NO_CANDIDATES)]
    assert find_affected_shifts(MATTI, DAY, shifts, NOW) == []


def test_only_that_days_shifts_are_affected():
    tomorrow = replace(make_shift(2, 1), start=at(8) + timedelta(days=1), end=at(10) + timedelta(days=1))
    assert [s.id for s in find_affected_shifts(MATTI, DAY, [make_shift(1, 1), tomorrow], NOW)] == [1]


def test_shift_that_has_started_is_not_affected():
    shifts = [make_shift(1, 1, start=8), make_shift(2, 1, start=12)]
    assert [s.id for s in find_affected_shifts(MATTI, DAY, shifts, at(9))] == [2]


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
    plan = plan_sickness(MATTI, DAY, NOW, [MATTI, AINO], [SITE], shifts)
    # 08-10: Aino is free. 12-14: Aino has her own shift at the same time.
    assert plan.statuses == {1: NEEDS_REPLACEMENT, 2: NO_CANDIDATES}
    assert plan.message == (
        "Matti merkitty sairaaksi ti 1.12. 2 vuoroa tarvitsee sijaisen. 1 vuorolle ei löydy sijaista."
    )


def test_plan_sickness_removes_sick_cleaner_from_other_open_shifts():
    # Aino was the only candidate for Matti's open shift; when she gets sick, it has none.
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT)]
    plan = plan_sickness(AINO, DAY, NOW, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: NO_CANDIDATES}


def test_sickness_log_message_without_shifts():
    message = sickness_log_message(MATTI, DAY, 0, 0)
    assert message == "Matti merkitty sairaaksi ti 1.12. Ei tulevia vuoroja sinä päivänä."


def test_seed_sickness_flags_morning_red_and_afternoon_open():
    cleaners, sites = seed.make_cleaners(), seed.make_sites()
    week = [s for s in seed.make_shifts(date(2026, 11, 30)) if s.start < datetime(2026, 12, 7)]
    plan = plan_sickness(cleaners[0], DAY, NOW, cleaners, sites, week)
    morning, afternoon = seed.shift_id(DAY, 1), seed.shift_id(DAY, 10)  # Matti's two Tuesday shifts
    assert plan.statuses == {morning: NO_CANDIDATES, afternoon: NEEDS_REPLACEMENT}


def test_cannot_mark_sick_on_a_past_day_or_twice():
    assert sickness_problem(MATTI, date(2026, 11, 30), today=DAY) == "Mennyttä päivää ei voi muuttaa."
    sick = Cleaner(1, "Matti", "Vantaa", sick_days={DAY})
    assert sickness_problem(sick, DAY, today=DAY) == "Matti on jo merkitty sairaaksi ti 1.12."
    assert sickness_problem(sick, date(2026, 12, 2), today=DAY) is None  # another day is fine


def test_worked_shift_cannot_be_changed_once_started():
    shift = make_shift(1, 1, SCHEDULED, start=8)
    assert started_problem(shift, at(7, 59)) is None
    assert started_problem(shift, at(8)) == "Vuoro on jo alkanut, sitä ei voi enää muuttaa."


def test_open_shift_can_be_changed_until_its_time_is_over():
    shift = make_shift(1, 1, NEEDS_REPLACEMENT, start=8)  # 08:00–10:00
    assert started_problem(shift, at(9)) is None
    assert started_problem(shift, at(10)) == "Vuoron aika on jo ohi, sitä ei voi enää muuttaa."


def test_started_open_shift_cannot_be_offered_at_its_own_time():
    from app.workflow import late_offer_problem

    shift = make_shift(1, 1, NEEDS_REPLACEMENT, start=8)
    assert late_offer_problem(shift, at(7, 59)) is None
    assert late_offer_problem(shift, at(8)) == "Vuoro on jo alkanut: siirrä se myöhemmäksi tai peru se."


# --- offering a shift --------------------------------------------------------

def test_open_shift_can_be_offered_to_eligible_cleaner():
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    assert offer_problem(shift, AINO, [shift]) is None


def test_covered_shift_cannot_be_offered():
    shift = make_shift(1, 1, SCHEDULED)
    assert offer_problem(shift, AINO, [shift]) == "Vuoro ei tarvitse sijaista."


def test_offer_rejects_cleaner_over_weekly_limit():
    tired = Cleaner(3, "Väsynyt", "Vantaa", max_weekly_hours=37.5)
    shift = make_shift(1, 1, NEEDS_REPLACEMENT)
    thursday = datetime(2026, 12, 3)
    other_work = Shift(9, 1, 3, thursday, thursday + timedelta(hours=37))  # earlier in the same week
    problem = offer_problem(shift, tired, [shift, other_work])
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
    offered = plan.updated_shifts[0]
    assert (offered.cleaner_id, offered.original_cleaner_id, offered.original_start) == (2, 1, at(8))
    assert plan.message == "Kohde ti 1.12. 08:00–10:00: tarjottu – Aino."


def test_plan_offer_at_new_time_moves_the_shift():
    shift = make_shift(1, 1, NO_CANDIDATES)
    plan = plan_offer(shift, AINO, [MATTI, AINO], [SITE], [shift], new_start=at(12))
    moved = plan.updated_shifts[0]
    assert (moved.start, moved.end, moved.is_moved) == (at(12), at(14), True)
    assert plan.message == "Kohde ti 1.12. 08:00–10:00: tarjottu klo 12:00–14:00 – Aino."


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
    offered = plan_offer(shift, AINO, [MATTI, AINO], [SITE], [shift], new_start=new_start).updated_shifts[0]
    offered = replace(offered, status=OFFERED)
    return offered, [offered]


def test_answer_is_only_accepted_when_waiting_for_it():
    assert answer_problem(make_shift(1, 2, OFFERED), OFFERED) is None
    assert answer_problem(make_shift(1, 2, REASSIGNED), OFFERED) == "Vuoro ei odota tätä vastausta."


def test_cleaner_yes_confirms_the_replacement():
    shift, shifts = offered_to_aino()
    plan = plan_cleaner_answer(shift, True, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: REASSIGNED}
    assert plan.message == "Kohde ti 1.12. 08:00–10:00: Aino hyväksyi. Matti → Aino."


def test_cleaner_yes_to_a_moved_shift_waits_for_the_client():
    shift, shifts = offered_to_aino(new_start=at(12))
    plan = plan_cleaner_answer(shift, True, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: CLIENT_PENDING}
    assert plan.message == "Kohde ti 1.12.: Aino hyväksyi siirron klo 12:00–14:00. Odotetaan asiakasta."


def test_cleaner_no_reopens_at_original_time_and_excludes_them():
    shift, shifts = offered_to_aino(new_start=at(12))
    plan = plan_cleaner_answer(shift, False, [MATTI, AINO], [SITE], shifts)
    back = plan.updated_shifts[0]
    assert (back.cleaner_id, back.start, back.declined_cleaner_ids) == (1, at(8), {2})
    assert plan.statuses == {1: NO_CANDIDATES}  # Aino declined, Matti is the original: nobody left
    assert plan.message == "Kohde ti 1.12. 08:00–10:00: Aino kieltäytyi. Vuoro on taas avoin."


# --- the client's answer ---------------------------------------------------------

def client_pending_with_aino() -> tuple[Shift, list[Shift]]:
    shift, _ = offered_to_aino(new_start=at(12))
    shift = replace(shift, status=CLIENT_PENDING)
    return shift, [shift]


def test_client_accepts_new_time():
    shift, shifts = client_pending_with_aino()
    plan = plan_client_answer(shift, CLIENT_ACCEPTS, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses == {1: RESCHEDULED}
    assert plan.message == "Kohde ti 1.12.: asiakas hyväksyi uuden ajan klo 12:00–14:00. Matti → Aino."


def test_client_does_not_want_service_cancels_and_frees_cleaner():
    shift, shifts = client_pending_with_aino()
    plan = plan_client_answer(shift, CLIENT_DECLINES_CANCEL, [MATTI, AINO], [SITE], shifts)
    assert plan.statuses[1] == CANCELLED
    back = plan.updated_shifts[0]
    assert (back.cleaner_id, back.start) == (1, at(8))  # Aino no longer holds the shift
    assert plan.message == "Kohde ti 1.12. 08:00–10:00: asiakas ei halua uutta aikaa, vuoro peruttu."


def test_client_wants_original_time_reopens_shift():
    shift, shifts = client_pending_with_aino()
    plan = plan_client_answer(shift, CLIENT_DECLINES_RESTORE, [MATTI, AINO], [SITE], shifts)
    back = plan.updated_shifts[0]
    assert (back.cleaner_id, back.start, back.declined_cleaner_ids) == (1, at(8), set())
    assert plan.statuses == {1: NEEDS_REPLACEMENT}  # Aino did not decline, she can be asked for 08:00
    expected = "Kohde ti 1.12.: asiakas ei hyväksynyt uutta aikaa. Vuoro palautettu klo 08:00–10:00."
    assert plan.message == expected


def test_only_open_shift_can_be_cancelled():
    assert cancellation_problem(make_shift(1, 1, NO_CANDIDATES)) is None
    assert cancellation_problem(make_shift(1, 1, SCHEDULED)) == "Vain sijaista odottavan vuoron voi perua."


def test_plan_cancellation_sets_status_and_logs():
    plan = plan_cancellation(make_shift(1, 1, NO_CANDIDATES), SITE)
    assert plan.statuses == {1: CANCELLED}
    assert plan.message == "Kohde ti 1.12. 08:00–10:00 peruttu, asiakkaalle ilmoitettu."


def test_plan_sickness_marks_the_cleaner_sick():
    plan = plan_sickness(MATTI, DAY, NOW, [MATTI], [SITE], [])
    assert (plan.sick_cleaner_id, plan.sick_day) == (1, DAY)


# --- outdated page ------------------------------------------------------------

def test_stale_problem_when_shift_changed_since_page_was_shown():
    shift = replace(make_shift(1, 1), version=3)
    assert stale_problem(shift, seen_version=3) is None
    assert stale_problem(shift, seen_version=2).startswith("Vuoroa on muutettu")


# --- sickness of a cleaner with a pending offer -----------------------------------

def test_sickness_undoes_a_pending_offer_back_to_the_original_time():
    # Matti's 08:00 shift was offered to Aino at 12:00; before she answers, Aino falls sick.
    offered = Shift(
        1, 1, 2, at(12), at(14), OFFERED, original_cleaner_id=1, original_start=at(8), original_end=at(10)
    )
    sick_matti = Cleaner(1, "Matti", "Vantaa", sick_days={DAY})
    plan = plan_sickness(AINO, DAY, NOW, [sick_matti, AINO], [SITE], [offered])
    back = plan.updated_shifts[0]
    assert (back.cleaner_id, back.start, back.end) == (1, at(8), at(10))
    assert plan.statuses == {1: NO_CANDIDATES}  # nobody else left to take it


def test_client_cannot_get_the_original_time_back_once_it_has_passed():
    from app.workflow import client_answer_problem

    moved = Shift(1, 1, 7, at(8), at(12), CLIENT_PENDING, original_cleaner_id=1, original_start=at(6),
                  original_end=at(10))
    assert client_answer_problem(moved, CLIENT_DECLINES_RESTORE, at(5, 59)) is None
    problem = client_answer_problem(moved, CLIENT_DECLINES_RESTORE, at(6))
    assert problem.startswith("Alkuperäinen aika on jo mennyt")
    assert client_answer_problem(moved, CLIENT_ACCEPTS, at(7)) is None


def test_sickness_reaches_an_unanswered_offer_until_its_shift_ends():
    offered = make_shift(1, 2, OFFERED, start=8)  # offered to Aino, 08:00–10:00, no answer yet
    working = make_shift(2, 2, SCHEDULED, start=8)
    assert [s.id for s in find_affected_shifts(AINO, DAY, [offered, working], at(9))] == [1]
    assert find_affected_shifts(AINO, DAY, [offered], at(10)) == []  # over: history
