"""Use cases: load data, call the pure logic, save the result.

Routes call these functions, so main.py has no business logic and these
functions keep the decisions in ranking.py, schedule.py and workflow.py.
"""

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import ClassVar

from sqlalchemy import Engine

from app import clock, db
from app.config import LOG_ENTRIES_SHOWN
from app.contact import MessageDraft
from app.dates import finnish_date, log_time, relative_day, short_date
from app.escalation import (
    TimeSuggestion,
    cancellation_draft,
    cleaner_offer_draft,
    earliest_start,
    not_needed_draft,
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
    build_week_nav,
    current_step,
    next_demo_day,
    outside_demo_problem,
    select_cleaner,
    select_row,
    summarize_day,
)
from app.seed import DEMO_CLEANER_ID
from app.timeline import build_timeline
from app.workflow import (
    answer_problem,
    cancellation_problem,
    client_answer_problem,
    late_offer_problem,
    name_of,
    offer_problem,
    original_time_passed,
    plan_cancellation,
    plan_cleaner_answer,
    plan_client_answer,
    plan_offer,
    plan_sickness,
    reschedule_problem,
    sickness_problem,
    stale_problem,
    started_problem,
)

NEW_WEEK_MESSAGE = "Uusi viikko alkoi: demon vuorot ladattu uudelleen."
RESET_MESSAGE = "Demo nollattu: vuorot ladattu uudelleen."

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
    started: bool                      # start has passed: only moving to later or cancelling is left


@dataclass
class PendingDetail:
    """Drawer for an offered shift: the message to send and the answer buttons."""

    template: ClassVar[str] = "_drawer_pending.html"
    row: ShiftRow
    original_cleaner_name: str
    original_time: str
    cleaner_draft: MessageDraft  # SMS offer to the replacement
    client_draft: MessageDraft   # email about the new time, used while waiting for the client
    not_needed_draft: MessageDraft  # SMS to the replacement if the client says no
    original_passed: bool        # the original time is over: the client can no longer get it back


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
    """The shift, if it has not started and not changed since the page the action came from was shown."""
    shift = get_shift(engine, shift_id)
    day_url = f"/?day={shift.start.date().isoformat()}"
    raise_if(started_problem(shift, clock.local_now()), back_url=day_url)
    problem = stale_problem(shift, seen_version)
    if problem:
        raise ActionError(409, problem, back_url=f"{day_url}&shift={shift_id}")
    return shift


def get_site(engine: Engine, site_id: int) -> Site:
    return next(s for s in db.load_sites(engine) if s.id == site_id)


def log_lines(engine: Engine, today: date) -> list[tuple[str, str]]:
    """Latest log entries as (time label, message)."""
    return [(log_time(e.created_at, today), e.message) for e in db.load_log(engine, LOG_ENTRIES_SHOWN)]


def demo_bounds(engine: Engine) -> tuple[date, date]:
    """First and last day of the demo data."""
    return db.demo_range(db.load_week_start(engine) or clock.local_today())


def check_inside_demo(day: date, first: date, last: date) -> None:
    problem = outside_demo_problem(day, first, last)
    if problem:
        raise ActionError(404, problem)


def raise_if(problem: str | None, back_url: str = "/") -> None:
    """Turn a workflow problem text into a 409 error page."""
    if problem:
        raise ActionError(409, problem, back_url)


def save(engine: Engine, plan: Plan, revision: int) -> None:
    """Save a plan, or show a 409 page if someone else saved since `revision` was read."""
    try:
        db.save_plan(engine, plan, clock.local_now(), revision)
    except db.ConcurrentChangeError:
        raise ActionError(409, CONCURRENT_CHANGE_MESSAGE) from None


# --- use cases -----------------------------------------------------------

def today_page(
    engine: Engine, day: date | None = None, shift_id: int | None = None, cleaner_id: int | None = None
) -> dict:
    """Everything the front page shows for one day (default today): the timeline, the week tabs,
    and a drawer for the clicked open shift (?shift=ID) or cleaner (?cleaner=ID)."""
    now = clock.local_now()
    start_new_week_if_needed(engine, now.date())
    day = day or now.date()
    first, last = demo_bounds(engine)
    check_inside_demo(day, first, last)
    cleaners, sites = db.load_cleaners(engine), db.load_sites(engine)
    week_shifts = db.load_shifts_for_week(engine, day)
    week_rows = build_day_rows(week_shifts, sites, cleaners, now)
    rows = [r for r in week_rows if r.shift.start.date() == day]
    cleaner_rows = build_cleaner_rows(cleaners, week_shifts, day)
    selected = select_row(rows, shift_id)
    return {
        "day": day,
        "read_only": day < now.date(),
        "day_label": finnish_date(day),
        "day_short": short_date(day),
        "clock_label": f"{now:%H:%M}",
        "week_nav": build_week_nav(day, now.date(), week_rows, first, last),
        "timeline": build_timeline(rows, cleaner_rows, day, now),
        "selected": selected,
        "shift_detail": shift_detail(selected, cleaners, week_shifts, now) if selected else None,
        "cleaner_detail": None if selected else select_cleaner(cleaner_rows, rows, cleaner_id),
        **guide_context(engine, rows, cleaners, day, now),
        "skill_labels": SKILL_LABELS,
        "scoring_rules": scoring_rules(),
        "log": log_lines(engine, now.date()),
    }


def guide_context(
    engine: Engine, rows: list[ShiftRow], cleaners: list[Cleaner], day: date, now: datetime
) -> dict:
    """The step strip, the red banner and the demo hint (which day to mark the demo cleaner sick)."""
    open_rows = [r for r in rows if r.needs_attention]
    demo_cleaner = next((c for c in cleaners if c.id == DEMO_CLEANER_ID), None)
    demo_day = None
    if demo_cleaner:
        demo_day = next_demo_day(demo_cleaner, db.load_shifts_for_cleaner(engine, demo_cleaner.id), now)
    return {
        "next_open": open_rows[0] if open_rows else None,
        "summary": summarize_day(rows),
        "step": current_step(rows),
        "sick_cleaners": [c for c in cleaners if c.is_sick_on(day)],
        "demo_cleaner": demo_cleaner if demo_day else None,
        "demo_day": demo_day,
        "demo_day_text": relative_day(demo_day, now.date()) if demo_day else "",
        "demo_day_short": short_date(demo_day) if demo_day else "",
    }


def start_new_week_if_needed(engine: Engine, today: date) -> None:
    """The demo data covers this week and the next. When a new week starts, load it fresh.
    Runs before every page and action, so nothing is ever decided on last week's data."""
    revision = db.load_revision(engine)
    if not db.data_is_from_an_old_week(engine, today):
        return
    try:
        db.replace_demo_data(engine, today, revision, clock.local_now(), NEW_WEEK_MESSAGE)
    except db.ConcurrentChangeError:
        pass  # another request started the new week at the same moment: nothing left to do


def begin_action(engine: Engine) -> int:
    """Every action starts here: roll over to a new week if needed, then read the revision
    that the action's save is checked against (see db.save_plan)."""
    start_new_week_if_needed(engine, clock.local_today())
    return db.load_revision(engine)


# Each action reads the revision first, then the data, and saves with that revision
# (see db.save_plan). Shift actions also check the version the page showed.

def mark_cleaner_sick(engine: Engine, cleaner_id: int, day: date) -> date:
    """Mark the cleaner sick for that day. Returns the day, for the redirect."""
    revision = begin_action(engine)
    cleaner = get_cleaner(engine, cleaner_id)
    check_inside_demo(day, *demo_bounds(engine))
    now = clock.local_now()
    raise_if(sickness_problem(cleaner, day, now.date()), back_url=f"/?day={day.isoformat()}")
    shifts = db.load_shifts_for_week(engine, day)
    plan = plan_sickness(cleaner, day, now, db.load_cleaners(engine), db.load_sites(engine), shifts)
    save(engine, plan, revision)
    return day


def shift_detail(
    row: ShiftRow, cleaners: list[Cleaner], week_shifts: list[Shift], now: datetime
) -> ShiftDetail | PendingDetail:
    """What the drawer shows for the clicked shift, depending on its status."""
    if row.shift.status in PENDING_STATUSES:
        return pending_detail(row, cleaners, now)
    shift, site = row.shift, row.site
    result = find_replacement_candidates(shift, site, cleaners, week_shifts)
    started = shift.start <= now
    if result.has_candidates and not started:
        suggestions = []
    else:
        suggestions = suggest_time_slots(shift, site, cleaners, week_shifts, earliest_start(now))
    return ShiftDetail(row, result, suggestions, cancellation_draft(shift, site), started)


def pending_detail(row: ShiftRow, cleaners: list[Cleaner], now: datetime) -> PendingDetail:
    shift, site = row.shift, row.site
    original_start, original_end = shift.original_start or shift.start, shift.original_end or shift.end
    original = replace(shift, start=original_start, end=original_end)
    return PendingDetail(
        row=row,
        original_cleaner_name=name_of(cleaners, shift.original_cleaner_id),
        original_time=time_range(original_start, original_end),
        cleaner_draft=cleaner_offer_draft(shift, site, row.cleaner.name if row.cleaner else ""),
        client_draft=reschedule_draft(original, site, shift.start, shift.end),
        not_needed_draft=not_needed_draft(shift, site, row.cleaner.name if row.cleaner else ""),
        original_passed=original_time_passed(shift, now),
    )


def offer_shift(
    engine: Engine, shift_id: int, version: int, cleaner_id: int, new_start_hhmm: str | None = None
) -> date:
    """Offer an open shift to a replacement, optionally at another time. Returns the shift's day."""
    revision = begin_action(engine)
    shift = get_current_shift(engine, shift_id, version)
    new_cleaner = get_cleaner(engine, cleaner_id)
    shifts = db.load_shifts_for_week(engine, shift.start.date())
    new_start = parse_time_on_day(new_start_hhmm, shift) if new_start_hhmm else None
    if new_start:
        raise_if(reschedule_problem(shift, new_start, new_cleaner, shifts, earliest_start(clock.local_now())))
    else:
        raise_if(late_offer_problem(shift, clock.local_now()))
        raise_if(offer_problem(shift, new_cleaner, shifts))
    cleaners, sites = db.load_cleaners(engine), db.load_sites(engine)
    plan = plan_offer(shift, new_cleaner, cleaners, sites, shifts, new_start=new_start)
    save(engine, plan, revision)
    return shift.start.date()


def record_cleaner_answer(engine: Engine, shift_id: int, version: int, accepted: bool) -> date:
    revision = begin_action(engine)
    shift = get_current_shift(engine, shift_id, version)
    raise_if(answer_problem(shift, OFFERED))
    shifts = db.load_shifts_for_week(engine, shift.start.date())
    plan = plan_cleaner_answer(shift, accepted, db.load_cleaners(engine), db.load_sites(engine), shifts)
    save(engine, plan, revision)
    return shift.start.date()


def record_client_answer(engine: Engine, shift_id: int, version: int, answer: str) -> date:
    revision = begin_action(engine)
    shift = get_current_shift(engine, shift_id, version)
    raise_if(answer_problem(shift, CLIENT_PENDING))
    raise_if(client_answer_problem(shift, answer, clock.local_now()))
    shifts = db.load_shifts_for_week(engine, shift.start.date())
    plan = plan_client_answer(shift, answer, db.load_cleaners(engine), db.load_sites(engine), shifts)
    save(engine, plan, revision)
    return shift.start.date()


def cancel_shift(engine: Engine, shift_id: int, version: int) -> date:
    revision = begin_action(engine)
    shift = get_current_shift(engine, shift_id, version)
    raise_if(cancellation_problem(shift))
    save(engine, plan_cancellation(shift, get_site(engine, shift.site_id)), revision)
    return shift.start.date()


def parse_time_on_day(hhmm: str, shift: Shift) -> datetime:
    """'08:30' -> that time on the shift's day. Invalid input gives a 400 page."""
    try:
        return datetime.combine(shift.start.date(), datetime.strptime(hhmm, "%H:%M").time())
    except ValueError:
        raise ActionError(400, "Virheellinen kellonaika.") from None


def reset_demo(engine: Engine) -> None:
    now = clock.local_now()
    try:
        db.replace_demo_data(engine, now.date(), db.load_revision(engine), now, RESET_MESSAGE)
    except db.ConcurrentChangeError:
        raise ActionError(409, CONCURRENT_CHANGE_MESSAGE) from None
