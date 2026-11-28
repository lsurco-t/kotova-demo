from datetime import datetime

from app.models import NEEDS_REPLACEMENT, NO_CANDIDATES, REASSIGNED, SCHEDULED, Cleaner, Shift, Site
from app.workflow import (
    find_affected_shifts,
    reassignment_log_message,
    reassignment_problem,
    sickness_log_message,
    statuses_after_sickness,
)

MATTI = Cleaner(1, "Matti", "Vantaa")
AINO = Cleaner(2, "Aino", "Espoo")
SITE = Site(1, "Kohde", "Vantaa", "Vantaa")


def make_shift(shift_id: int, cleaner_id: int | None, status: str = SCHEDULED) -> Shift:
    return Shift(shift_id, 1, cleaner_id, datetime(2026, 12, 1, 8), datetime(2026, 12, 1, 10), status)


def test_affected_shifts_are_the_sick_cleaners_covered_shifts():
    shifts = [make_shift(1, 1), make_shift(2, 2), make_shift(3, 1, REASSIGNED)]
    assert [s.id for s in find_affected_shifts(MATTI, shifts)] == [1, 3]


def test_shifts_already_needing_replacement_are_not_affected_again():
    shifts = [make_shift(1, 1, NEEDS_REPLACEMENT), make_shift(2, 1, NO_CANDIDATES)]
    assert find_affected_shifts(MATTI, shifts) == []


def test_affected_shifts_need_replacement():
    assert statuses_after_sickness([make_shift(1, 1), make_shift(3, 1)]) == {
        1: NEEDS_REPLACEMENT,
        3: NEEDS_REPLACEMENT,
    }


def test_sickness_log_message_counts_shifts():
    message = sickness_log_message(MATTI, [make_shift(1, 1), make_shift(2, 1)])
    assert message == "Matti merkitty sairaaksi. 2 vuoroa tarvitsee sijaisen."


def test_sickness_log_message_without_shifts():
    assert sickness_log_message(MATTI, []) == "Matti merkitty sairaaksi. Ei vuoroja tänään."


def test_reassignment_log_message_names_both_cleaners():
    message = reassignment_log_message(make_shift(1, 1), SITE, MATTI, AINO)
    assert message == "Kohde 08:00–10:00: Matti → Aino."


def test_only_shift_needing_replacement_can_be_reassigned():
    assert reassignment_problem(make_shift(1, 1, NEEDS_REPLACEMENT)) is None
    assert reassignment_problem(make_shift(1, 1, SCHEDULED)) == "Vuoro ei tarvitse sijaista."
