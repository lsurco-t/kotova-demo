"""What to do when nobody can take a shift. Pure functions, no DB or HTTP.

1. Suggest moving the shift to an earlier or later time when someone is free.
2. Draft a message to the client about the new time or the cancellation
   (email), and the offer to the replacement (SMS).
"""

from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta

from app import config
from app.contact import MessageDraft, email_draft, sms_draft
from app.dates import short_date
from app.models import Cleaner, Shift, Site
from app.ranking import Candidate, find_replacement_candidates


@dataclass
class TimeSuggestion:
    start: datetime
    end: datetime
    candidate: Candidate


def moved_shift(shift: Shift, start: datetime) -> Shift:
    """Copy of the shift at a new start time, same length."""
    return replace(shift, start=start, end=start + (shift.end - shift.start))


def earliest_start(now: datetime) -> datetime:
    """A moved shift cannot start in the past, and the cleaner needs time to get there."""
    return now + timedelta(minutes=config.MIN_NOTICE_MINUTES)


def possible_start_times(shift: Shift, earliest: datetime) -> list[datetime]:
    """Start times inside the working day and not before `earliest`, nearest to the
    original first (earlier wins ties)."""
    day = shift.start.date()
    first = datetime.combine(day, time(config.SHIFT_DAY_START_HOUR))
    last_end = datetime.combine(day, time(config.SHIFT_DAY_END_HOUR))
    step = timedelta(minutes=config.TIME_SLOT_STEP_MINUTES)
    starts = []
    start = first
    while start + (shift.end - shift.start) <= last_end:
        if start != shift.start and start >= earliest:
            starts.append(start)
        start += step
    return sorted(starts, key=lambda s: (abs(s - shift.start), s))


def first_new_candidate(candidates: list[Candidate], used_ids: set[int]) -> Candidate | None:
    """Best-ranked candidate not already suggested at another time."""
    return next((c for c in candidates if c.cleaner.id not in used_ids), None)


def suggest_time_slots(
    shift: Shift, site: Site, cleaners: list[Cleaner], shifts: list[Shift], earliest: datetime
) -> list[TimeSuggestion]:
    """Nearest other times when someone could take the shift, one cleaner per suggestion.

    Brute force: rank the moved shift at every possible start time. With a
    day of 30-minute steps that is at most ~35 rankings, which is instant.
    """
    suggestions: list[TimeSuggestion] = []
    used_ids: set[int] = set()
    for start in possible_start_times(shift, earliest):
        moved = moved_shift(shift, start)
        others = [moved if s.id == shift.id else s for s in shifts]
        ranked = find_replacement_candidates(moved, site, cleaners, others).candidates
        candidate = first_new_candidate(ranked, used_ids)
        if candidate:
            suggestions.append(TimeSuggestion(moved.start, moved.end, candidate))
            used_ids.add(candidate.cleaner.id)
        if len(suggestions) == config.MAX_TIME_SUGGESTIONS:
            break
    return sorted(suggestions, key=lambda s: s.start)


# --- client messages (Finnish, shown to the supervisor to copy and send) ---

def time_range(start: datetime, end: datetime) -> str:
    return f"{start:%H:%M}–{end:%H:%M}"


def day_and_time(shift: Shift) -> str:
    """E.g. 'ti 1.12. klo 06:00–10:00'."""
    return f"{short_date(shift.start.date())} klo {time_range(shift.start, shift.end)}"


def reschedule_message(shift: Shift, site: Site, new_start: datetime, new_end: datetime) -> str:
    return (
        f"Hei,\n\n{site.name}: siivous {day_and_time(shift)} "
        f"ei toteudu sovitusti henkilöstön sairastumisen vuoksi. "
        f"Ehdotamme uudeksi ajaksi klo {time_range(new_start, new_end)}. "
        f"Vahvistattehan, sopiiko aika.\n\nPahoittelemme muutosta.\nYstävällisin terveisin"
    )


def cancellation_message(shift: Shift, site: Site) -> str:
    return (
        f"Hei,\n\n{site.name}: joudumme valitettavasti perumaan siivouksen "
        f"{day_and_time(shift)} henkilöstön sairastumisen vuoksi. "
        f"Otamme yhteyttä uuden ajan sopimiseksi.\n\nPahoittelemme muutosta.\nYstävällisin terveisin"
    )


def reschedule_subject(shift: Shift, site: Site) -> str:
    return f"Siivouksen ajan muutos {short_date(shift.start.date())}: {site.name}"


def cancellation_subject(shift: Shift, site: Site) -> str:
    return f"Siivous peruttu {short_date(shift.start.date())}: {site.name}"


def cleaner_offer_message(shift: Shift, site: Site, cleaner_name: str) -> str:
    """Offer to the replacement, e.g. as a text message."""
    first_name = cleaner_name.split()[0]
    # A moved time still needs the client's OK: say so, so a later "not needed" is no surprise.
    pending_client = " Aika on uusi, joten vahvistan sen vielä asiakkaan kanssa." if shift.is_moved else ""
    return (
        f"Hei {first_name},\n\nvoisitko ottaa vuoron {short_date(shift.start.date())}: {site.name} "
        f"({site.area}) klo {time_range(shift.start, shift.end)}? Vuoron tekijä on sairastunut."
        f"{pending_client}\n\nVastaathan mahdollisimman pian. Kiitos!"
    )


def not_needed_message(shift: Shift, site: Site, cleaner_name: str) -> str:
    """To the replacement who said yes to a new time that the client then did not accept."""
    first_name = cleaner_name.split()[0]
    return (
        f"Hei {first_name},\n\nasiakas ei hyväksynyt uutta aikaa ({site.name} {day_and_time(shift)}), "
        f"joten vuoroa ei tarvita. Kiitos, että lupauduit!"
    )


# --- drafts with an sms:/mailto: link (see contact.py) ---

def cleaner_offer_draft(shift: Shift, site: Site, cleaner_name: str) -> MessageDraft:
    return sms_draft(cleaner_name, cleaner_offer_message(shift, site, cleaner_name))


def not_needed_draft(shift: Shift, site: Site, cleaner_name: str) -> MessageDraft:
    return sms_draft(cleaner_name, not_needed_message(shift, site, cleaner_name))


def reschedule_draft(original: Shift, site: Site, new_start: datetime, new_end: datetime) -> MessageDraft:
    text = reschedule_message(original, site, new_start, new_end)
    return email_draft(site.contact_email, reschedule_subject(original, site), text)


def cancellation_draft(shift: Shift, site: Site) -> MessageDraft:
    text = cancellation_message(shift, site)
    return email_draft(site.contact_email, cancellation_subject(shift, site), text)
