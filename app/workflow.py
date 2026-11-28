"""Sick-leave workflow decisions and log texts. Pure functions, no DB or HTTP.

Each `plan_*` function works on copies of the data and returns what should be
saved (new shift statuses and a log message). services.py does the saving.
"""

from dataclasses import replace
from datetime import datetime

from app.escalation import moved_shift, possible_start_times, time_range
from app.models import (
    CANCELLED,
    COVERED_STATUSES,
    NEEDS_REPLACEMENT,
    NO_CANDIDATES,
    OPEN_STATUSES,
    REASSIGNED,
    RESCHEDULED,
    Cleaner,
    Plan,
    Shift,
    Site,
)
from app.ranking import exclusion_reason, find_replacement_candidates

# --- helpers ---------------------------------------------------------------

def find_affected_shifts(cleaner: Cleaner, shifts: list[Shift]) -> list[Shift]:
    """The sick cleaner's covered shifts, which now need a replacement."""
    return [s for s in shifts if s.cleaner_id == cleaner.id and s.status in COVERED_STATUSES]


def open_shift_status(shift: Shift, site: Site, cleaners: list[Cleaner], shifts: list[Shift]) -> str:
    """NO_CANDIDATES when nobody can take the open shift, else NEEDS_REPLACEMENT."""
    result = find_replacement_candidates(shift, site, cleaners, shifts)
    return NEEDS_REPLACEMENT if result.has_candidates else NO_CANDIDATES


def refresh_open_statuses(shifts: list[Shift], sites: list[Site], cleaners: list[Cleaner]) -> dict[int, str]:
    """Recheck every open shift: any change can add or remove candidates."""
    sites_by_id = {s.id: s for s in sites}
    return {
        s.id: open_shift_status(s, sites_by_id[s.site_id], cleaners, shifts)
        for s in shifts
        if s.status in OPEN_STATUSES
    }


def changed_statuses(shifts: list[Shift], new_statuses: dict[int, str]) -> dict[int, str]:
    """Keep only the statuses that differ from what is saved now."""
    current = {s.id: s.status for s in shifts}
    return {shift_id: status for shift_id, status in new_statuses.items() if current.get(shift_id) != status}


# --- sickness ----------------------------------------------------------------

def plan_sickness(cleaner: Cleaner, cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift]) -> Plan:
    affected_ids = {s.id for s in find_affected_shifts(cleaner, shifts)}
    new_shifts = [replace(s, status=NEEDS_REPLACEMENT) if s.id in affected_ids else s for s in shifts]
    new_cleaners = [replace(c, is_sick=True) if c.id == cleaner.id else c for c in cleaners]
    statuses = refresh_open_statuses(new_shifts, sites, new_cleaners)
    without_candidates = sum(1 for i in affected_ids if statuses[i] == NO_CANDIDATES)
    message = sickness_log_message(cleaner, len(affected_ids), without_candidates)
    return Plan(statuses=changed_statuses(shifts, statuses), message=message, sick_cleaner_id=cleaner.id)


def sickness_log_message(cleaner: Cleaner, affected: int, without_candidates: int) -> str:
    if affected == 0:
        return f"{cleaner.name} merkitty sairaaksi. Ei vuoroja tänään."
    message = f"{cleaner.name} merkitty sairaaksi. {affected} vuoroa tarvitsee sijaisen."
    if without_candidates:
        message += f" {without_candidates} vuorolle ei löydy sijaista."
    return message


# --- reassignment and moving ----------------------------------------------

def reassignment_problem(shift: Shift, new_cleaner: Cleaner, shifts: list[Shift]) -> str | None:
    """Why the cleaner cannot take the shift right now, or None if they can.

    Rechecked on the server because the page may be stale or the form edited.
    """
    if shift.status not in OPEN_STATUSES:
        return "Vuoro ei tarvitse sijaista."
    reason = exclusion_reason(new_cleaner, shift, shifts)
    if reason:
        return f"{new_cleaner.name} ei voi ottaa vuoroa: {reason}."
    return None


def reschedule_problem(
    shift: Shift, new_start: datetime, new_cleaner: Cleaner, shifts: list[Shift]
) -> str | None:
    """Like reassignment_problem, for the shift moved to new_start."""
    if new_start not in possible_start_times(shift):
        return "Ehdotettu aika ei ole sallittu."
    moved = moved_shift(shift, new_start)
    return reassignment_problem(moved, new_cleaner, [moved if s.id == shift.id else s for s in shifts])


def plan_reassignment(
    shift: Shift, new: Cleaner, cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift],
    new_start: datetime | None = None,
) -> Plan:
    """Give the shift to `new`, optionally moved to `new_start`, and recheck other open shifts."""
    status = RESCHEDULED if new_start else REASSIGNED
    target = moved_shift(shift, new_start) if new_start else shift
    taken = replace(target, cleaner_id=new.id, status=status)
    new_shifts = [taken if s.id == shift.id else s for s in shifts]
    statuses = {shift.id: status, **refresh_open_statuses(new_shifts, sites, cleaners)}
    site = next(s for s in sites if s.id == shift.site_id)
    old = next((c for c in cleaners if c.id == shift.cleaner_id), None)
    message = reassignment_log_message(shift, site, old, new)
    if new_start:
        message += f" Siirretty klo {time_range(taken.start, taken.end)}, asiakkaalle ilmoitettu."
    return Plan(statuses=changed_statuses(shifts, statuses), message=message, updated_shift=taken)


def reassignment_log_message(shift: Shift, site: Site, old: Cleaner | None, new: Cleaner) -> str:
    old_name = old.name if old else "ei tekijää"
    return f"{site.name} {time_range(shift.start, shift.end)}: {old_name} → {new.name}."


# --- cancellation ------------------------------------------------------------

def cancellation_problem(shift: Shift) -> str | None:
    if shift.status not in OPEN_STATUSES:
        return "Vain sijaista odottavan vuoron voi perua."
    return None


def plan_cancellation(shift: Shift, site: Site) -> Plan:
    message = f"{site.name} {time_range(shift.start, shift.end)} peruttu, asiakkaalle ilmoitettu."
    return Plan(statuses={shift.id: CANCELLED}, message=message)
