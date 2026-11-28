"""Plain data models shared by the ranking logic, the database layer and the UI.

They are simple dataclasses on purpose: no database or web code here, so the
ranking module can be tested without any setup.
"""

from dataclasses import dataclass, field
from datetime import datetime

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
REASSIGNED = "reassigned"          # replacement picked by the supervisor

# Shifts that have lost their cleaner and wait for a replacement.
OPEN_STATUSES = {NEEDS_REPLACEMENT, NO_CANDIDATES}

# Finnish status labels for the UI.
STATUS_LABELS = {
    SCHEDULED: "Kunnossa",
    NEEDS_REPLACEMENT: "Tarvitsee sijaisen",
    NO_CANDIDATES: "Ei sijaista",
    REASSIGNED: "Sijainen valittu",
}


@dataclass
class Cleaner:
    id: int
    name: str
    area: str
    skills: set[str] = field(default_factory=set)
    max_weekly_hours: float = DEFAULT_MAX_WEEKLY_HOURS
    # Hours already worked earlier this week (before today). Today's hours are
    # calculated from today's shifts, so there is nothing to keep in sync.
    hours_before_today: float = 0.0
    past_site_ids: set[int] = field(default_factory=set)
    is_sick: bool = False


@dataclass
class Site:
    id: int
    name: str
    city: str
    area: str
    required_skill: str | None = None


@dataclass
class Shift:
    id: int
    site_id: int
    cleaner_id: int | None
    start: datetime
    end: datetime
    status: str = SCHEDULED
    checked_in_at: datetime | None = None

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600


@dataclass
class LogEntry:
    id: int
    created_at: datetime
    message: str
