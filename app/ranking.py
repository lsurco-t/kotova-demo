"""Replacement ranking: pure functions, no database or web code.

Given one shift that needs a replacement, decide which cleaners are excluded
(and why) and rank the rest by a simple additive score with readable reasons.
"""

from dataclasses import dataclass, field
from datetime import datetime

from app import config
from app.models import COVERED_STATUSES, SKILL_LABELS, Cleaner, Shift, Site


@dataclass
class Reason:
    """One scoring rule's result, shown as a short tag with the full text on hover."""

    points: int
    tag: str    # e.g. "kohde tuttu"
    text: str   # e.g. "on työskennellyt kohteessa aiemmin"

    def __str__(self) -> str:
        return f"+{self.points} {self.text}"


@dataclass
class Candidate:
    cleaner: Cleaner
    score: int
    reasons: list[Reason] = field(default_factory=list)


@dataclass
class Excluded:
    cleaner: Cleaner
    reason: str


@dataclass
class RankingResult:
    candidates: list[Candidate]
    excluded: list[Excluded]

    @property
    def has_candidates(self) -> bool:
        return bool(self.candidates)


# --- time and hours helpers ----------------------------------------------

def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """True if two time ranges overlap. Touching ends (10:00 / 10:00) do not overlap."""
    return a_start < b_end and b_start < a_end


def weekly_hours(cleaner: Cleaner, shifts: list[Shift]) -> float:
    """The cleaner's hours in `shifts`, which the caller gives as one week's shifts (Mon–Sun).

    Only covered shifts count: the sick cleaner will not work their open
    shifts, and nobody works a cancelled one.
    """
    return sum(s.hours for s in shifts if s.cleaner_id == cleaner.id and s.status in COVERED_STATUSES)


def hours_after_taking(cleaner: Cleaner, shift: Shift, shifts: list[Shift]) -> float:
    """Weekly hours if the cleaner also took this shift."""
    others = [s for s in shifts if s.id != shift.id]
    return weekly_hours(cleaner, others) + shift.hours


def hours_text(hours: float, cleaner: Cleaner) -> str:
    return f"{hours:g} / {cleaner.max_weekly_hours:g} h"


# --- exclusion rules -----------------------------------------------------

def find_overlapping_shift(cleaner: Cleaner, shift: Shift, shifts: list[Shift]) -> Shift | None:
    """Return another shift of the cleaner that overlaps this one, if any."""
    for other in shifts:
        if other.id == shift.id or other.cleaner_id != cleaner.id or other.status not in COVERED_STATUSES:
            continue
        if overlaps(shift.start, shift.end, other.start, other.end):
            return other
    return None


def exclusion_reason(cleaner: Cleaner, shift: Shift, shifts: list[Shift]) -> str | None:
    """Return why the cleaner cannot take the shift, or None if they can."""
    if cleaner.is_sick_on(shift.start.date()):
        return "sairaana"
    if cleaner.id == shift.cleaner_id:
        return "vuoron alkuperäinen tekijä"
    if cleaner.id in shift.declined_cleaner_ids:
        return "kieltäytyi tästä vuorosta"
    busy = find_overlapping_shift(cleaner, shift, shifts)
    if busy:
        return f"päällekkäinen vuoro {busy.start:%H:%M}–{busy.end:%H:%M}"
    total = hours_after_taking(cleaner, shift, shifts)
    if total > cleaner.max_weekly_hours:
        return f"viikkotunnit ylittyisivät ({hours_text(total, cleaner)})"
    return None


# --- scoring rules (each returns a Reason, or None when the rule does not apply) ---

def site_history_points(cleaner: Cleaner, site: Site) -> Reason | None:
    if site.id in cleaner.past_site_ids:
        return Reason(config.POINTS_WORKED_AT_SITE, "kohde tuttu", "on työskennellyt kohteessa aiemmin")
    return None


def skill_points(cleaner: Cleaner, site: Site) -> Reason | None:
    if not site.required_skill:
        return None
    label = SKILL_LABELS.get(site.required_skill, site.required_skill)
    if site.required_skill in cleaner.skills:
        return Reason(config.POINTS_HAS_SKILL, label, f"osaa: {label}")
    return Reason(0, f"ei {label}a", f"ei osaamista: {label}")


def area_points(cleaner: Cleaner, site: Site) -> Reason | None:
    if cleaner.area == site.area:
        return Reason(config.POINTS_SAME_AREA, "sama alue", f"asuu samalla alueella ({site.area})")
    return None


def hours_points(cleaner: Cleaner, hours_after: float) -> Reason:
    load = hours_after / cleaner.max_weekly_hours
    text = f"{hours_text(hours_after, cleaner)} viikolla"
    tag = f"viikko {hours_text(hours_after, cleaner)}"
    if load <= config.LOW_LOAD_RATIO:
        return Reason(config.POINTS_LOW_HOURS, tag, f"vähän tunteja ({text})")
    if load <= config.MEDIUM_LOAD_RATIO:
        return Reason(config.POINTS_MEDIUM_HOURS, tag, f"kohtuullisesti tunteja ({text})")
    return Reason(0, tag, f"paljon tunteja ({text})")


def score_candidate(cleaner: Cleaner, shift: Shift, site: Site, shifts: list[Shift]) -> Candidate:
    """Sum the scoring rules for an eligible cleaner and collect the reasons."""
    results = [
        site_history_points(cleaner, site),
        skill_points(cleaner, site),
        area_points(cleaner, site),
        hours_points(cleaner, hours_after_taking(cleaner, shift, shifts)),
    ]
    reasons = [r for r in results if r is not None]
    return Candidate(cleaner=cleaner, score=sum(r.points for r in reasons), reasons=reasons)


# --- main entry point ----------------------------------------------------

def find_replacement_candidates(
    shift: Shift, site: Site, cleaners: list[Cleaner], shifts: list[Shift]
) -> RankingResult:
    """Split cleaners into excluded and ranked candidates (best first).

    `shifts` are the shift's whole week (Mon–Sun): needed for overlaps and weekly hours.

    Ties are broken by fewer weekly hours, then by name, so the order is stable.
    """
    candidates: list[Candidate] = []
    excluded: list[Excluded] = []
    for cleaner in cleaners:
        reason = exclusion_reason(cleaner, shift, shifts)
        if reason:
            excluded.append(Excluded(cleaner=cleaner, reason=reason))
        else:
            candidates.append(score_candidate(cleaner, shift, site, shifts))
    candidates.sort(key=lambda c: (-c.score, weekly_hours(c.cleaner, shifts), c.cleaner.name))
    return RankingResult(candidates=candidates, excluded=excluded)


# --- explanation for the UI ------------------------------------------------

def scoring_rules() -> list[tuple[str, int]]:
    """Scoring rules with their points, built from config so the UI never drifts from the code."""
    low, medium = round(config.LOW_LOAD_RATIO * 100), round(config.MEDIUM_LOAD_RATIO * 100)
    return [
        ("On työskennellyt kohteessa aiemmin", config.POINTS_WORKED_AT_SITE),
        ("Osaa kohteen vaatiman taidon (esim. ikkunanpesu)", config.POINTS_HAS_SKILL),
        ("Asuu samalla alueella kuin kohde", config.POINTS_SAME_AREA),
        (f"Viikkotunnit vuoron jälkeen enintään {low} % maksimista", config.POINTS_LOW_HOURS),
        (f"Viikkotunnit vuoron jälkeen enintään {medium} % maksimista", config.POINTS_MEDIUM_HOURS),
    ]
