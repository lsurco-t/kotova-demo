"""Sick-leave workflow decisions and log texts. Pure functions, no DB or HTTP."""

from app.models import NEEDS_REPLACEMENT, REASSIGNED, SCHEDULED, Cleaner, Shift, Site

# Shifts in these statuses are covered by someone, so a sickness affects them.
COVERED_STATUSES = {SCHEDULED, REASSIGNED}


def find_affected_shifts(cleaner: Cleaner, shifts: list[Shift]) -> list[Shift]:
    """The sick cleaner's covered shifts, which now need a replacement."""
    return [s for s in shifts if s.cleaner_id == cleaner.id and s.status in COVERED_STATUSES]


def statuses_after_sickness(affected: list[Shift]) -> dict[int, str]:
    """New status for each affected shift."""
    return {s.id: NEEDS_REPLACEMENT for s in affected}


def sickness_log_message(cleaner: Cleaner, affected: list[Shift]) -> str:
    if not affected:
        return f"{cleaner.name} merkitty sairaaksi. Ei vuoroja tänään."
    return f"{cleaner.name} merkitty sairaaksi. {len(affected)} vuoroa tarvitsee sijaisen."


def reassignment_log_message(shift: Shift, site: Site, old: Cleaner | None, new: Cleaner) -> str:
    time_range = f"{shift.start:%H:%M}–{shift.end:%H:%M}"
    old_name = old.name if old else "ei tekijää"
    return f"{site.name} {time_range}: {old_name} → {new.name}."


def reassignment_problem(shift: Shift) -> str | None:
    """Why the shift cannot be reassigned right now, or None if it can."""
    if shift.status != NEEDS_REPLACEMENT:
        return "Vuoro ei tarvitse sijaista."
    return None
