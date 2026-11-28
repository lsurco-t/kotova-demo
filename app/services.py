"""Use cases: load data, call the pure logic, save the result.

Routes call these functions, so main.py has no business logic and these
functions keep the decisions in ranking.py, schedule.py and workflow.py.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine

from app import db
from app.clock import local_now, local_today
from app.config import LOG_ENTRIES_SHOWN
from app.escalation import TimeSuggestion, cancellation_message, reschedule_message, suggest_time_slots
from app.models import SKILL_LABELS, Cleaner, Shift, Site
from app.ranking import RankingResult, find_replacement_candidates, scoring_rules
from app.schedule import (
    ShiftRow,
    build_cleaner_rows,
    build_day_rows,
    current_step,
    finnish_date,
    select_row,
    summarize_day,
)
from app.seed import DEMO_CLEANER_ID
from app.workflow import (
    cancellation_problem,
    plan_cancellation,
    plan_reassignment,
    plan_sickness,
    reassignment_problem,
    reschedule_problem,
)


class ActionError(Exception):
    """A user-facing error with an HTTP status and a Finnish message."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass
class SuggestionView:
    suggestion: TimeSuggestion
    client_message: str


@dataclass
class ShiftDetail:
    row: ShiftRow
    result: RankingResult | None       # None when the shift needs no action
    suggestions: list[SuggestionView]  # only filled when nobody can take the shift as is
    cancellation_message: str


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


def get_site(engine: Engine, site_id: int) -> Site:
    return next(s for s in db.load_sites(engine) if s.id == site_id)


def raise_if(problem: str | None) -> None:
    """Turn a workflow problem text into a 409 error page."""
    if problem:
        raise ActionError(409, problem)


# --- use cases -----------------------------------------------------------

def today_page(engine: Engine, selected_shift_id: int | None = None, show_cleaners: bool = False) -> dict:
    """Everything the front page shows.

    The right-hand pane shows the selected shift, or the first shift needing
    action, or the cleaner list when nothing needs action (step 1 of the demo).
    """
    day = local_today()
    shifts, cleaners = db.load_shifts_for_day(engine, day), db.load_cleaners(engine)
    rows = build_day_rows(shifts, db.load_sites(engine), cleaners)
    selected = None if show_cleaners else select_row(rows, selected_shift_id)
    return {
        "day_label": finnish_date(day),
        "attention_rows": [r for r in rows if r.needs_attention],
        "other_rows": [r for r in rows if not r.needs_attention],
        "selected": selected,
        "detail": shift_detail(selected, cleaners, shifts) if selected else None,
        "show_cleaners": show_cleaners,
        "skill_labels": SKILL_LABELS,
        "summary": summarize_day(rows),
        "step": current_step(rows),
        "demo_cleaner": next((c for c in cleaners if c.id == DEMO_CLEANER_ID and not c.is_sick), None),
        "scoring_rules": scoring_rules(),
        "cleaner_rows": build_cleaner_rows(cleaners, shifts),
        "log": db.load_log(engine, LOG_ENTRIES_SHOWN),
    }


def mark_cleaner_sick(engine: Engine, cleaner_id: int) -> None:
    cleaner = get_cleaner(engine, cleaner_id)
    raise_if(f"{cleaner.name} on jo merkitty sairaaksi." if cleaner.is_sick else None)
    shifts = db.load_shifts_for_day(engine, local_today())
    plan = plan_sickness(cleaner, db.load_cleaners(engine), db.load_sites(engine), shifts)
    db.save_plan(engine, plan, local_now())


def shift_detail(row: ShiftRow, cleaners: list[Cleaner], day_shifts: list[Shift]) -> ShiftDetail:
    """Candidates for the selected shift; other times and client messages if nobody can take it."""
    shift, site = row.shift, row.site
    if not row.needs_attention:
        return ShiftDetail(row=row, result=None, suggestions=[], cancellation_message="")
    result = find_replacement_candidates(shift, site, cleaners, day_shifts)
    suggestions = [] if result.has_candidates else suggest_time_slots(shift, site, cleaners, day_shifts)
    return ShiftDetail(
        row=row,
        result=result,
        suggestions=[SuggestionView(s, reschedule_message(shift, site, s.start, s.end)) for s in suggestions],
        cancellation_message=cancellation_message(shift, site),
    )


def assign_replacement(engine: Engine, shift_id: int, cleaner_id: int) -> None:
    shift = get_shift(engine, shift_id)
    new_cleaner = get_cleaner(engine, cleaner_id)
    shifts = db.load_shifts_for_day(engine, shift.start.date())
    raise_if(reassignment_problem(shift, new_cleaner, shifts))
    plan = plan_reassignment(shift, new_cleaner, db.load_cleaners(engine), db.load_sites(engine), shifts)
    db.save_plan(engine, plan, local_now())


def reschedule_shift(engine: Engine, shift_id: int, new_start_hhmm: str, cleaner_id: int) -> None:
    shift = get_shift(engine, shift_id)
    new_cleaner = get_cleaner(engine, cleaner_id)
    new_start = parse_time_on_day(new_start_hhmm, shift)
    shifts = db.load_shifts_for_day(engine, shift.start.date())
    raise_if(reschedule_problem(shift, new_start, new_cleaner, shifts))
    cleaners, sites = db.load_cleaners(engine), db.load_sites(engine)
    plan = plan_reassignment(shift, new_cleaner, cleaners, sites, shifts, new_start=new_start)
    db.save_plan(engine, plan, local_now())


def cancel_shift(engine: Engine, shift_id: int) -> None:
    shift = get_shift(engine, shift_id)
    raise_if(cancellation_problem(shift))
    db.save_plan(engine, plan_cancellation(shift, get_site(engine, shift.site_id)), local_now())


def parse_time_on_day(hhmm: str, shift: Shift) -> datetime:
    """'08:30' -> that time on the shift's day. Invalid input gives a 400 page."""
    try:
        return datetime.combine(shift.start.date(), datetime.strptime(hhmm, "%H:%M").time())
    except ValueError:
        raise ActionError(400, "Virheellinen kellonaika.") from None


def reset_demo(engine: Engine) -> None:
    db.reset_demo_data(engine)
    db.add_log(engine, local_now(), "Demo nollattu: tämän päivän vuorot ladattu uudelleen.")
