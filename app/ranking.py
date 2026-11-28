"""Replacement ranking: pure functions, no database or web code.

Given one shift that needs a replacement, decide which cleaners are excluded
(and why) and rank the rest by a simple additive score with readable reasons.
"""

from dataclasses import dataclass, field
from datetime import datetime

from app.models import SKILL_LABELS, Cleaner, Shift, Site

# Score weights. Kept as named constants so they are easy to explain and tune.
POINTS_WORKED_AT_SITE = 3
POINTS_HAS_SKILL = 3
POINTS_SAME_AREA = 2
POINTS_LOW_HOURS = 2      # weekly load after the shift is at most 50 % of max
POINTS_MEDIUM_HOURS = 1   # weekly load after the shift is at most 80 % of max


@dataclass
class Candidate:
    cleaner: Cleaner
    score: int
    reasons: list[str] = field(default_factory=list)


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


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """True if two time ranges overlap. Touching ends (10:00 / 10:00) do not overlap."""
    return a_start < b_end and b_start < a_end


def weekly_hours(cleaner: Cleaner, shifts: list[Shift]) -> float:
    """Hours this week: earlier days plus today's shifts assigned to the cleaner."""
    today = sum(s.hours for s in shifts if s.cleaner_id == cleaner.id)
    return cleaner.hours_before_today + today


def exclusion_reason(cleaner: Cleaner, shift: Shift, shifts: list[Shift]) -> str | None:
    """Return why the cleaner cannot take the shift, or None if they can."""
    if cleaner.is_sick:
        return "sairaana"
    if cleaner.id == shift.cleaner_id:
        return "vuoron alkuperäinen tekijä"

    others = [s for s in shifts if s.id != shift.id]
    for other in others:
        if other.cleaner_id == cleaner.id and overlaps(shift.start, shift.end, other.start, other.end):
            return f"päällekkäinen vuoro {other.start:%H:%M}–{other.end:%H:%M}"

    total = weekly_hours(cleaner, others) + shift.hours
    if total > cleaner.max_weekly_hours:
        return f"viikkotunnit ylittyisivät ({total:g} / {cleaner.max_weekly_hours:g} h)"
    return None


def score_candidate(cleaner: Cleaner, shift: Shift, site: Site, shifts: list[Shift]) -> Candidate:
    """Add up points for an eligible cleaner and collect the reasons."""
    score = 0
    reasons: list[str] = []

    if site.id in cleaner.past_site_ids:
        score += POINTS_WORKED_AT_SITE
        reasons.append(f"+{POINTS_WORKED_AT_SITE} on työskennellyt kohteessa aiemmin")

    if site.required_skill:
        label = SKILL_LABELS.get(site.required_skill, site.required_skill)
        if site.required_skill in cleaner.skills:
            score += POINTS_HAS_SKILL
            reasons.append(f"+{POINTS_HAS_SKILL} osaa: {label}")
        else:
            reasons.append(f"+0 ei osaamista: {label}")

    if cleaner.area == site.area:
        score += POINTS_SAME_AREA
        reasons.append(f"+{POINTS_SAME_AREA} asuu samalla alueella ({site.area})")

    others = [s for s in shifts if s.id != shift.id]
    after = weekly_hours(cleaner, others) + shift.hours
    load = after / cleaner.max_weekly_hours
    hours_text = f"{after:g} / {cleaner.max_weekly_hours:g} h viikolla"
    if load <= 0.5:
        score += POINTS_LOW_HOURS
        reasons.append(f"+{POINTS_LOW_HOURS} vähän tunteja ({hours_text})")
    elif load <= 0.8:
        score += POINTS_MEDIUM_HOURS
        reasons.append(f"+{POINTS_MEDIUM_HOURS} kohtuullisesti tunteja ({hours_text})")
    else:
        reasons.append(f"+0 paljon tunteja ({hours_text})")

    return Candidate(cleaner=cleaner, score=score, reasons=reasons)


def rank_candidates(shift: Shift, site: Site, cleaners: list[Cleaner], shifts: list[Shift]) -> RankingResult:
    """Split cleaners into excluded and ranked candidates (best first).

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
