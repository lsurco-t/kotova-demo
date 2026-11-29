"""Sick-leave workflow decisions and log texts. Pure functions, no DB or HTTP.

Each `plan_*` function works on copies of the data and returns what should be
saved (new shift statuses and a log message). services.py does the saving.
"""

from dataclasses import replace
from datetime import date, datetime

from app.dates import short_date
from app.escalation import moved_shift, possible_start_times, time_range
from app.models import (
    CANCELLED,
    CLIENT_PENDING,
    COVERED_STATUSES,
    NEEDS_REPLACEMENT,
    NO_CANDIDATES,
    OFFERED,
    OPEN_STATUSES,
    PENDING_STATUSES,
    REASSIGNED,
    RESCHEDULED,
    Cleaner,
    Plan,
    Shift,
    Site,
)
from app.ranking import exclusion_reason, find_replacement_candidates

# --- helpers ---------------------------------------------------------------

def find_affected_shifts(cleaner: Cleaner, day: date, shifts: list[Shift], now: datetime) -> list[Shift]:
    """The sick cleaner's covered shifts that day which are not locked yet (see is_locked): shifts
    they were to work that have not started, and offers they have not answered until the shift ends."""
    own = [s for s in shifts if s.cleaner_id == cleaner.id and s.status in COVERED_STATUSES]
    return [s for s in own if s.start.date() == day and not is_locked(s, now)]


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


def stale_problem(shift: Shift, seen_version: int) -> str | None:
    """The page the action came from showed an older version of the shift."""
    if shift.version != seen_version:
        return (
            "Vuoroa on muutettu sen jälkeen, kun sivu avattiin (esimerkiksi toisessa välilehdessä "
            "tai toisen esihenkilön toimesta). Mitään ei tallennettu: tarkista tilanne ja yritä uudelleen."
        )
    return None


def is_locked(shift: Shift, now: datetime) -> bool:
    """A worked shift is history once it starts. An open or waiting shift still needs a decision
    (a late answer, a move to later, a cancellation), so it stays changeable until its time is over."""
    if shift.status in OPEN_STATUSES or shift.status in PENDING_STATUSES:
        return shift.end <= now
    return shift.start <= now


def started_problem(shift: Shift, now: datetime) -> str | None:
    """Locked shifts (see is_locked) cannot be changed any more."""
    if not is_locked(shift, now):
        return None
    if shift.status in OPEN_STATUSES or shift.status in PENDING_STATUSES:
        return "Vuoron aika on jo ohi, sitä ei voi enää muuttaa."
    return "Vuoro on jo alkanut, sitä ei voi enää muuttaa."


def late_offer_problem(shift: Shift, now: datetime) -> str | None:
    """An open shift whose start has passed can be moved to later or cancelled, not offered as is."""
    if shift.start <= now:
        return "Vuoro on jo alkanut: siirrä se myöhemmäksi tai peru se."
    return None


def day_title(site_name: str, shift: Shift) -> str:
    """'Aviapoliksen hotelli ti 1.12.' – log texts name the day, since the view covers two weeks."""
    return f"{site_name} {short_date(shift.start.date())}"


# --- sickness ----------------------------------------------------------------

def sickness_problem(cleaner: Cleaner, day: date, today: date) -> str | None:
    if day < today:
        return "Mennyttä päivää ei voi muuttaa."
    if cleaner.is_sick_on(day):
        return f"{cleaner.name} on jo merkitty sairaaksi {short_date(day)}"
    return None


def plan_sickness(
    cleaner: Cleaner, day: date, now: datetime,
    cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift],
) -> Plan:
    """Mark the cleaner sick for one day. Their shifts that day which are not locked get flagged."""
    reopened = {s.id: reopen_for_sickness(s) for s in find_affected_shifts(cleaner, day, shifts, now)}
    new_shifts = [reopened.get(s.id, s) for s in shifts]
    new_cleaners = [replace(c, sick_days=c.sick_days | {day}) if c.id == cleaner.id else c for c in cleaners]
    statuses = refresh_open_statuses(new_shifts, sites, new_cleaners)
    without_candidates = sum(1 for i in reopened if statuses[i] == NO_CANDIDATES)
    message = sickness_log_message(cleaner, day, len(reopened), without_candidates)
    restored = [s for s in reopened.values() if s.cleaner_id != cleaner.id]  # pending offers undone
    return Plan(
        statuses=changed_statuses(shifts, statuses), message=message,
        sick_cleaner_id=cleaner.id, sick_day=day, updated_shifts=restored,
    )


def reopen_for_sickness(shift: Shift) -> Shift:
    """An affected shift becomes open. A pending offer (the sick cleaner had not confirmed yet) is
    undone first: back to its original cleaner and time, since the client never agreed to a new time."""
    if shift.status in PENDING_STATUSES:
        return replace(restore_original(shift), status=NEEDS_REPLACEMENT)
    return replace(shift, status=NEEDS_REPLACEMENT)


def sickness_log_message(cleaner: Cleaner, day: date, affected: int, without_candidates: int) -> str:
    sick = f"{cleaner.name} merkitty sairaaksi {short_date(day)}"
    if affected == 0:
        return f"{sick} Ei tulevia vuoroja sinä päivänä."
    message = f"{sick} {affected} vuoroa tarvitsee sijaisen."
    if without_candidates:
        message += f" {without_candidates} vuorolle ei löydy sijaista."
    return message


# --- small helpers for the plans below ------------------------------------

def with_shift(shifts: list[Shift], changed: Shift) -> list[Shift]:
    """The day's shifts with one shift replaced by its changed copy."""
    return [changed if s.id == changed.id else s for s in shifts]


def site_of(sites: list[Site], shift: Shift) -> Site:
    return next(s for s in sites if s.id == shift.site_id)


def name_of(cleaners: list[Cleaner], cleaner_id: int | None) -> str:
    return next((c.name for c in cleaners if c.id == cleaner_id), "ei tekijää")


def restore_original(shift: Shift) -> Shift:
    """Undo an offer: the original cleaner and time come back."""
    return replace(
        shift,
        cleaner_id=shift.original_cleaner_id,
        start=shift.original_start or shift.start,
        end=shift.original_end or shift.end,
    )


def reopen(shift: Shift, cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift]) -> Plan:
    """Put a shift back to open and recheck all open shifts (someone's time was freed)."""
    back = replace(shift, status=NEEDS_REPLACEMENT)
    statuses = refresh_open_statuses(with_shift(shifts, back), sites, cleaners)
    return Plan(statuses=changed_statuses(shifts, statuses), message="", updated_shifts=[back])


# --- offering a shift to a replacement (optionally at another time) -----------

def offer_problem(shift: Shift, new_cleaner: Cleaner, shifts: list[Shift]) -> str | None:
    """Why the shift cannot be offered to this cleaner, or None if it can.

    Rechecked on the server because the page may be stale or the form edited.
    """
    if shift.status not in OPEN_STATUSES:
        return "Vuoro ei tarvitse sijaista."
    reason = exclusion_reason(new_cleaner, shift, shifts)
    if reason:
        return f"{new_cleaner.name} ei voi ottaa vuoroa: {reason}."
    return None


def reschedule_problem(
    shift: Shift, new_start: datetime, new_cleaner: Cleaner, shifts: list[Shift], earliest: datetime
) -> str | None:
    """Like offer_problem, for the shift moved to new_start (not before `earliest`)."""
    if new_start not in possible_start_times(shift, earliest):
        return "Ehdotettu aika ei ole sallittu."
    moved = moved_shift(shift, new_start)
    return offer_problem(moved, new_cleaner, with_shift(shifts, moved))


def plan_offer(
    shift: Shift, new: Cleaner, cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift],
    new_start: datetime | None = None,
) -> Plan:
    """Offer the shift to `new` (optionally moved to `new_start`). Their time is reserved
    until they answer, and the original cleaner and time are kept so a "no" can undo it."""
    target = moved_shift(shift, new_start) if new_start else shift
    offered = replace(
        target, cleaner_id=new.id, status=OFFERED,
        original_cleaner_id=shift.cleaner_id, original_start=shift.start, original_end=shift.end,
    )
    statuses = {shift.id: OFFERED, **refresh_open_statuses(with_shift(shifts, offered), sites, cleaners)}
    when = f" klo {time_range(offered.start, offered.end)}" if new_start else ""
    site = day_title(site_of(sites, shift).name, shift)
    message = f"{site} {time_range(shift.start, shift.end)}: tarjottu{when} – {new.name}."
    return Plan(statuses=changed_statuses(shifts, statuses), message=message, updated_shifts=[offered])


# --- the replacement's answer ---------------------------------------------

def answer_problem(shift: Shift, waiting_for: str) -> str | None:
    if shift.status != waiting_for:
        return "Vuoro ei odota tätä vastausta."
    return None


def plan_cleaner_answer(
    shift: Shift, accepted: bool, cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift]
) -> Plan:
    if accepted:
        return plan_cleaner_yes(shift, cleaners, sites)
    return plan_cleaner_no(shift, cleaners, sites, shifts)


def plan_cleaner_yes(shift: Shift, cleaners: list[Cleaner], sites: list[Site]) -> Plan:
    """Confirmed, or on to the client if the shift was moved to a new time."""
    site, who = day_title(site_of(sites, shift).name, shift), name_of(cleaners, shift.cleaner_id)
    when = time_range(shift.start, shift.end)
    if shift.is_moved:
        message = f"{site}: {who} hyväksyi siirron klo {when}. Odotetaan asiakasta."
        return Plan(statuses={shift.id: CLIENT_PENDING}, message=message)
    original = name_of(cleaners, shift.original_cleaner_id)
    message = f"{site} {when}: {who} hyväksyi. {original} → {who}."
    return Plan(statuses={shift.id: REASSIGNED}, message=message)


def plan_cleaner_no(shift: Shift, cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift]) -> Plan:
    """Back to open at the original time; this cleaner is not suggested again."""
    who = name_of(cleaners, shift.cleaner_id)
    declined = replace(
        restore_original(shift), declined_cleaner_ids=shift.declined_cleaner_ids | {shift.cleaner_id}
    )
    plan = reopen(declined, cleaners, sites, shifts)
    when = time_range(declined.start, declined.end)
    site = day_title(site_of(sites, shift).name, shift)
    plan.message = f"{site} {when}: {who} kieltäytyi. Vuoro on taas avoin."
    return plan


# --- the client's answer to a new time ---------------------------------------

CLIENT_ACCEPTS = "accept"
CLIENT_DECLINES_CANCEL = "cancel"      # client does not want the service that day
CLIENT_DECLINES_RESTORE = "restore"    # client wants the original time; find someone else
CLIENT_ANSWERS = (CLIENT_ACCEPTS, CLIENT_DECLINES_CANCEL, CLIENT_DECLINES_RESTORE)


def plan_client_answer(
    shift: Shift, answer: str, cleaners: list[Cleaner], sites: list[Site], shifts: list[Shift]
) -> Plan:
    site = day_title(site_of(sites, shift).name, shift)
    if answer == CLIENT_ACCEPTS:
        moved = f"{name_of(cleaners, shift.original_cleaner_id)} → {name_of(cleaners, shift.cleaner_id)}"
        message = f"{site}: asiakas hyväksyi uuden ajan klo {time_range(shift.start, shift.end)}. {moved}."
        return Plan(statuses={shift.id: RESCHEDULED}, message=message)
    original = restore_original(shift)
    original_time = time_range(original.start, original.end)
    if answer == CLIENT_DECLINES_CANCEL:
        plan = reopen(original, cleaners, sites, shifts)  # frees the replacement's time
        plan.statuses[shift.id] = CANCELLED
        plan.message = f"{site} {original_time}: asiakas ei halua uutta aikaa, vuoro peruttu."
        return plan
    plan = reopen(original, cleaners, sites, shifts)
    plan.message = f"{site}: asiakas ei hyväksynyt uutta aikaa. Vuoro palautettu klo {original_time}."
    return plan


def client_answer_problem(shift: Shift, answer: str, now: datetime) -> str | None:
    """Going back to the original time only works while that time is still ahead."""
    if answer == CLIENT_DECLINES_RESTORE and original_time_passed(shift, now):
        return "Alkuperäinen aika on jo mennyt. Kirjaa, että asiakas hyväksyi uuden ajan, tai peru vuoro."
    return None


def original_time_passed(shift: Shift, now: datetime) -> bool:
    return (shift.original_start or shift.start) <= now


# --- cancellation ------------------------------------------------------------

def cancellation_problem(shift: Shift) -> str | None:
    if shift.status not in OPEN_STATUSES:
        return "Vain sijaista odottavan vuoron voi perua."
    return None


def plan_cancellation(shift: Shift, site: Site) -> Plan:
    when = time_range(shift.start, shift.end)
    message = f"{day_title(site.name, shift)} {when} peruttu, asiakkaalle ilmoitettu."
    return Plan(statuses={shift.id: CANCELLED}, message=message)
