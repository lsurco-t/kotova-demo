"""Use cases: load data, call the pure logic, save the result.

Routes call these functions, so main.py has no business logic and these
functions keep the decisions in ranking.py, schedule.py and workflow.py.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import ClassVar

from sqlalchemy import Engine

from app import db
from app.clock import local_now, local_today, planning_now
from app.config import LOG_ENTRIES_SHOWN
from app.contact import MessageDraft
from app.escalation import (
    TimeSuggestion,
    cancellation_draft,
    cleaner_offer_draft,
    earliest_start,
    reschedule_draft,
    suggest_time_slots,
    time_range,
)
from app.models import CLIENT_PENDING, OFFERED, PENDING_STATUSES, SKILL_LABELS, Cleaner, Plan, Shift, Site
from app.ranking import RankingResult, find_replacement_candidates, scoring_rules
from app.schedule import (
    ShiftRow,
    build_cleaner_rows,
    build_day_rows,
    current_step,
    finnish_date,
    select_cleaner,
    select_row,
    summarize_day,
)
from app.seed import DEMO_CLEANER_ID
from app.timeline import build_timeline
from app.workflow import (
    answer_problem,
    cancellation_problem,
    name_of,
    offer_problem,
    plan_cancellation,
    plan_cleaner_answer,
    plan_client_answer,
    plan_offer,
    plan_sickness,
    reschedule_problem,
    stale_problem,
)

CONCURRENT_CHANGE_MESSAGE = (
    "Joku muu tallensi muutoksen samalla hetkellä. "
    "Mitään ei tallennettu: tarkista tilanne ja yritä uudelleen."
)


class ActionError(Exception):
    """A user-facing error with an HTTP status and a Finnish message."""

    def __init__(self, status_code: int, message: str, back_url: str = "/"):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.back_url = back_url  # where the error page's button leads


@dataclass
class ShiftDetail:
    """Drawer for an open shift: who could take it, or other times if nobody can."""

    template: ClassVar[str] = "_drawer_shift.html"
    row: ShiftRow
    result: RankingResult
    suggestions: list[TimeSuggestion]  # only filled when nobody can take the shift as is
    cancellation: MessageDraft         # email to the client if the shift is cancelled


@dataclass
class PendingDetail:
    """Drawer for an offered shift: the message to send and the answer buttons."""

    template: ClassVar[str] = "_drawer_pending.html"
    row: ShiftRow
    original_cleaner_name: str
    original_time: str
    cleaner_draft: MessageDraft  # SMS offer to the replacement
    client_draft: MessageDraft   # email about the new time, used while waiting for the client


# --- loading helpers -----------------------------------------------------

def get_cleaner(engine: Engine, cleaner_id: int) -> Cleaner:
    cleaner = db.load_cleaner(engine, cleaner_id)
    if cleaner is None:
        raise ActionError(404, "Siivoojaa ei löytynyt.")
    return cleaner


def get_shift(engine: Engine, shift_id: int) -> Shift:
    shift = db.load_shift(engine, shift_id)
    if shift is None:
        raise ActionError(404, "Vuoroa ei löytynyt.")
    return shift


def get_current_shift(engine: Engine, shift_id: int, seen_version: int) -> Shift:
    """The shift, if it has not changed since the page the action came from was shown."""
    shift = get_shift(engine, shift_id)
    problem = stale_problem(shift, seen_version)
    if problem:
        raise ActionError(409, problem, back_url=f"/?shift={shift_id}")
    return shift


def get_site(engine: Engine, site_id: int) -> Site:
    return next(s for s in db.load_sites(engine) if s.id == site_id)


def raise_if(problem: str | None) -> None:
    """Turn a workflow problem text into a 409 error page."""
    if problem:
        raise ActionError(409, problem)


def save(engine: Engine, plan: Plan, revision: int) -> None:
    """Save a plan, or show a 409 page if someone else saved since `revision` was read."""
    try:
        db.save_plan(engine, plan, local_now(), revision)
    except db.ConcurrentChangeError:
        raise ActionError(409, CONCURRENT_CHANGE_MESSAGE) from None


# --- use cases -----------------------------------------------------------

def today_page(engine: Engine, shift_id: int | None = None, cleaner_id: int | None = None) -> dict:
    """Everything the front page shows: the day timeline, and a drawer for the
    clicked open shift (?shift=ID) or cleaner (?cleaner=ID)."""
    day = local_today()
    shifts, cleaners = db.load_shifts_for_day(engine, day), db.load_cleaners(engine)
    rows = build_day_rows(shifts, db.load_sites(engine), cleaners)
    cleaner_rows = build_cleaner_rows(cleaners, shifts)
    selected = select_row(rows, shift_id)
    open_rows = [r for r in rows if r.needs_attention]
    return {
        "day_label": finnish_date(day),
        "clock_label": f"{planning_now():%H:%M}",
        "timeline": build_timeline(rows, cleaner_rows, day, planning_now()),
        "selected": selected,
        "shift_detail": shift_detail(selected, cleaners, shifts) if selected else None,
        "cleaner_detail": None if selected else select_cleaner(cleaner_rows, rows, cleaner_id),
        "next_open": open_rows[0] if open_rows else None,
        "summary": summarize_day(rows),
        "step": current_step(rows),
        "sick_cleaners": [c for c in cleaners if c.is_sick],
        "demo_cleaner": next((c for c in cleaners if c.id == DEMO_CLEANER_ID and not c.is_sick), None),
        "skill_labels": SKILL_LABELS,
        "scoring_rules": scoring_rules(),
        "log": db.load_log(engine, LOG_ENTRIES_SHOWN),
    }


# Each action reads the revision first, then the data, and saves with that revision
# (see db.save_plan). Shift actions also check the version the page showed.

def mark_cleaner_sick(engine: Engine, cleaner_id: int) -> None:
    revision = db.load_revision(engine)
    cleaner = get_cleaner(engine, cleaner_id)
    raise_if(f"{cleaner.name} on jo merkitty sairaaksi." if cleaner.is_sick else None)
    shifts = db.load_shifts_for_day(engine, local_today())
    plan = plan_sickness(cleaner, db.load_cleaners(engine), db.load_sites(engine), shifts)
    save(engine, plan, revision)


def shift_detail(
    row: ShiftRow, cleaners: list[Cleaner], day_shifts: list[Shift]
) -> ShiftDetail | PendingDetail:
    """What the drawer shows for the clicked shift, depending on its status."""
    if row.shift.status in PENDING_STATUSES:
        return pending_detail(row, cleaners)
    shift, site = row.shift, row.site
    result = find_replacement_candidates(shift, site, cleaners, day_shifts)
    if result.has_candidates:
        suggestions = []
    else:
        suggestions = suggest_time_slots(shift, site, cleaners, day_shifts, earliest_start(planning_now()))
    return ShiftDetail(row, result, suggestions, cancellation_draft(shift, site))


def pending_detail(row: ShiftRow, cleaners: list[Cleaner]) -> PendingDetail:
    shift, site = row.shift, row.site
    original_start, original_end = shift.original_start or shift.start, shift.original_end or shift.end
    original = replace(shift, start=original_start, end=original_end)
    return PendingDetail(
        row=row,
        original_cleaner_name=name_of(cleaners, shift.original_cleaner_id),
        original_time=time_range(original_start, original_end),
        cleaner_draft=cleaner_offer_draft(shift, site, row.cleaner.name if row.cleaner else ""),
        client_draft=reschedule_draft(original, site, shift.start, shift.end),
    )


def offer_shift(
    engine: Engine, shift_id: int, version: int, cleaner_id: int, new_start_hhmm: str | None = None
) -> None:
    """Offer an open shift to a replacement, optionally at another time."""
    revision = db.load_revision(engine)
    shift = get_current_shift(engine, shift_id, version)
    new_cleaner = get_cleaner(engine, cleaner_id)
    shifts = db.load_shifts_for_day(engine, shift.start.date())
    new_start = parse_time_on_day(new_start_hhmm, shift) if new_start_hhmm else None
    if new_start:
        raise_if(reschedule_problem(shift, new_start, new_cleaner, shifts, earliest_start(planning_now())))
    else:
        raise_if(offer_problem(shift, new_cleaner, shifts))
    cleaners, sites = db.load_cleaners(engine), db.load_sites(engine)
    plan = plan_offer(shift, new_cleaner, cleaners, sites, shifts, new_start=new_start)
    save(engine, plan, revision)


def record_cleaner_answer(engine: Engine, shift_id: int, version: int, accepted: bool) -> None:
    revision = db.load_revision(engine)
    shift = get_current_shift(engine, shift_id, version)
    raise_if(answer_problem(shift, OFFERED))
    shifts = db.load_shifts_for_day(engine, shift.start.date())
    plan = plan_cleaner_answer(shift, accepted, db.load_cleaners(engine), db.load_sites(engine), shifts)
    save(engine, plan, revision)


def record_client_answer(engine: Engine, shift_id: int, version: int, answer: str) -> None:
    revision = db.load_revision(engine)
    shift = get_current_shift(engine, shift_id, version)
    raise_if(answer_problem(shift, CLIENT_PENDING))
    shifts = db.load_shifts_for_day(engine, shift.start.date())
    plan = plan_client_answer(shift, answer, db.load_cleaners(engine), db.load_sites(engine), shifts)
    save(engine, plan, revision)


def cancel_shift(engine: Engine, shift_id: int, version: int) -> None:
    revision = db.load_revision(engine)
    shift = get_current_shift(engine, shift_id, version)
    raise_if(cancellation_problem(shift))
    save(engine, plan_cancellation(shift, get_site(engine, shift.site_id)), revision)


def parse_time_on_day(hhmm: str, shift: Shift) -> datetime:
    """'08:30' -> that time on the shift's day. Invalid input gives a 400 page."""
    try:
        return datetime.combine(shift.start.date(), datetime.strptime(hhmm, "%H:%M").time())
    except ValueError:
        raise ActionError(400, "Virheellinen kellonaika.") from None


def reset_demo(engine: Engine) -> None:
    db.reset_demo_data(engine)
    db.add_log(engine, local_now(), "Demo nollattu: tämän päivän vuorot ladattu uudelleen.")
