"""Plain data models shared by the ranking logic, the database layer and the UI.

They are simple dataclasses on purpose: no database or web code here, so the
ranking module can be tested without any setup.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from app.config import DEFAULT_MAX_WEEKLY_HOURS

# Skill keys used in code, with the Finnish label shown in the UI.
SKILL_LABELS = {
    "window": "ikkunanpesu",
    "floor_care": "lattianhoito",
}

# Shift statuses.
SCHEDULED = "scheduled"            # normal, cleaner assigned
NEEDS_REPLACEMENT = "needs_replacement"  # cleaner is sick, nobody picked yet
NO_CANDIDATES = "no_candidates"    # cleaner is sick and nobody can take it
OFFERED = "offered"                # offered to a replacement, waiting for their answer
CLIENT_PENDING = "client_pending"  # replacement said yes to a new time, waiting for the client
REASSIGNED = "reassigned"          # replacement confirmed
RESCHEDULED = "rescheduled"        # moved to another time, confirmed by cleaner and client
CANCELLED = "cancelled"            # nobody could do it, or the client declined

# Shifts that have lost their cleaner and wait for a replacement.
OPEN_STATUSES = {NEEDS_REPLACEMENT, NO_CANDIDATES}

# Shifts waiting for an answer the supervisor must record.
PENDING_STATUSES = {OFFERED, CLIENT_PENDING}

# Shifts someone will work. Pending offers count too: the cleaner's time is
# reserved, so nobody else can be offered the same hours.
COVERED_STATUSES = {SCHEDULED, REASSIGNED, RESCHEDULED, OFFERED, CLIENT_PENDING}

# Shifts that are (or were) worked as planned. Once started they show as in progress / done.
WORKED_STATUSES = {SCHEDULED, REASSIGNED, RESCHEDULED}

# Shifts the supervisor has finished dealing with after a sickness.
HANDLED_STATUSES = {REASSIGNED, RESCHEDULED, CANCELLED}

# Finnish status labels for the UI.
STATUS_LABELS = {
    SCHEDULED: "Kunnossa",
    NEEDS_REPLACEMENT: "Tarvitsee sijaisen",
    NO_CANDIDATES: "Ei sijaista",
    OFFERED: "Odottaa siivoojaa",
    CLIENT_PENDING: "Odottaa asiakasta",
    REASSIGNED: "Sijainen vahvistettu",
    RESCHEDULED: "Siirretty",
    CANCELLED: "Peruttu",
}

# How a shift stands by the clock (see schedule.shift_progress).
IN_PROGRESS = "in_progress"  # worked shift between start and end
DONE = "done"                # worked shift that has ended
OVERDUE = "overdue"          # offer whose shift has started, still no answer
UNCONFIRMED = "unconfirmed"  # offer whose shift ended without an answer
MISSED = "missed"            # open shift whose time ended without a cleaner
PROGRESS_LABELS = {
    IN_PROGRESS: "Käynnissä",
    DONE: "Tehty",
    OVERDUE: "Vastaus puuttuu",
    UNCONFIRMED: "Vahvistamatta",
    MISSED: "Jäi tekemättä",
}


@dataclass
class Cleaner:
    id: int
    name: str
    area: str
    skills: set[str] = field(default_factory=set)
    max_weekly_hours: float = DEFAULT_MAX_WEEKLY_HOURS
    past_site_ids: set[int] = field(default_factory=set)
    sick_days: set[date] = field(default_factory=set)  # sickness is per day

    def is_sick_on(self, day: date) -> bool:
        return day in self.sick_days


@dataclass
class Site:
    id: int
    name: str
    city: str
    area: str
    required_skill: str | None = None
    contact_email: str = ""  # the client's contact, for the message drafts


@dataclass
class Shift:
    id: int
    site_id: int
    cleaner_id: int | None
    start: datetime
    end: datetime
    status: str = SCHEDULED
    checked_in_at: datetime | None = None
    # Set when the shift is offered to a replacement, so a "no" can undo the offer.
    original_cleaner_id: int | None = None
    original_start: datetime | None = None
    original_end: datetime | None = None
    # Cleaners who said no to this shift; they are not suggested again.
    declined_cleaner_ids: set[int] = field(default_factory=set)
    # Goes up on every change. Forms send the version they showed, so an action based on
    # an outdated page (another tab, another supervisor) is rejected instead of saved.
    version: int = 1

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600

    @property
    def is_moved(self) -> bool:
        """True while the shift is offered at a different time than originally planned."""
        return self.original_start is not None and self.original_start != self.start


@dataclass
class LogEntry:
    id: int
    created_at: datetime
    message: str


@dataclass
class Plan:
    """What a workflow step wants saved. Built by workflow.py, saved by db.save_plan."""

    statuses: dict[int, str]              # shift id -> new status
    message: str                          # log text
    sick_cleaner_id: int | None = None    # cleaner to mark sick ...
    sick_day: date | None = None          # ... on this day
    updated_shifts: list[Shift] = field(default_factory=list)  # shifts with a new cleaner and/or time
