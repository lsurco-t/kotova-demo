"""Use cases: load data, call the pure logic, save the result.

Routes call these functions, so main.py has no business logic and these
functions keep the decisions in ranking.py, schedule.py and workflow.py.
"""

from dataclasses import dataclass

from sqlalchemy import Engine

from app import db
from app.clock import local_now, local_today
from app.config import LOG_ENTRIES_SHOWN
from app.models import Cleaner, Shift, Site
from app.ranking import RankingResult, find_replacement_candidates
from app.schedule import ShiftRow, build_cleaner_rows, build_day_rows, finnish_date, summarize_day
from app.workflow import (
    find_affected_shifts,
    reassignment_log_message,
    reassignment_problem,
    sickness_log_message,
    statuses_after_sickness,
)


class ActionError(Exception):
    """A user-facing error with an HTTP status and a Finnish message."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass
class CandidatesView:
    row: ShiftRow
    result: RankingResult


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


# --- use cases -----------------------------------------------------------

def today_page(engine: Engine) -> dict:
    """Everything the front page shows."""
    day = local_today()
    shifts = db.load_shifts_for_day(engine, day)
    cleaners = db.load_cleaners(engine)
    rows = build_day_rows(shifts, db.load_sites(engine), cleaners)
    return {
        "day_label": finnish_date(day),
        "rows": rows,
        "attention_rows": [r for r in rows if r.needs_attention],
        "summary": summarize_day(rows),
        "cleaner_rows": build_cleaner_rows(cleaners, shifts),
        "log": db.load_log(engine, LOG_ENTRIES_SHOWN),
    }


def mark_cleaner_sick(engine: Engine, cleaner_id: int) -> None:
    cleaner = get_cleaner(engine, cleaner_id)
    if cleaner.is_sick:
        raise ActionError(409, f"{cleaner.name} on jo merkitty sairaaksi.")
    affected = find_affected_shifts(cleaner, db.load_shifts_for_day(engine, local_today()))
    message = sickness_log_message(cleaner, affected)
    db.save_sickness(engine, cleaner.id, statuses_after_sickness(affected), local_now(), message)


def replacement_candidates(engine: Engine, shift_id: int) -> CandidatesView:
    shift = get_shift(engine, shift_id)
    site = get_site(engine, shift.site_id)
    cleaners = db.load_cleaners(engine)
    day_shifts = db.load_shifts_for_day(engine, shift.start.date())
    result = find_replacement_candidates(shift, site, cleaners, day_shifts)
    row = build_day_rows([shift], [site], cleaners)[0]
    return CandidatesView(row=row, result=result)


def assign_replacement(engine: Engine, shift_id: int, cleaner_id: int) -> None:
    shift = get_shift(engine, shift_id)
    new_cleaner = get_cleaner(engine, cleaner_id)
    problem = reassignment_problem(shift)
    if problem:
        raise ActionError(409, problem)
    old_cleaner = db.load_cleaner(engine, shift.cleaner_id) if shift.cleaner_id else None
    message = reassignment_log_message(shift, get_site(engine, shift.site_id), old_cleaner, new_cleaner)
    db.save_reassignment(engine, shift.id, new_cleaner.id, local_now(), message)


def reset_demo(engine: Engine) -> None:
    db.reset_demo_data(engine)
    db.add_log(engine, local_now(), "Demo nollattu: tämän päivän vuorot ladattu uudelleen.")
