from datetime import date, datetime, timedelta

import pytest

from app import seed
from app.models import NEEDS_REPLACEMENT, NO_CANDIDATES, Cleaner, Shift, Site
from app.ranking import (
    exclusion_reason,
    find_replacement_candidates,
    hours_after_taking,
    overlaps,
    score_candidate,
    weekly_hours,
)

DAY = date(2026, 12, 1)
SITE = Site(1, "Testikohde", "Helsinki", "Helsinki-keskusta", "window")


def t(hhmm: str) -> datetime:
    hour, minute = map(int, hhmm.split(":"))
    return datetime(DAY.year, DAY.month, DAY.day, hour, minute)


def make_shift(shift_id: int, cleaner_id: int, start: str, end: str, site_id: int = 1) -> Shift:
    return Shift(shift_id, site_id, cleaner_id, t(start), t(end))


def other_work_this_week(cleaner_id: int, hours: float) -> list[Shift]:
    """The cleaner's other shifts this week: one block on Thursday, so it never overlaps the
    Tuesday shifts the tests rank. Weekly hours are counted from the week's shifts."""
    start = datetime(2026, 12, 3)
    return [Shift(900 + cleaner_id, 9, cleaner_id, start, start + timedelta(hours=hours))] if hours else []


# --- overlaps -----------------------------------------------------------

def test_partly_overlapping_ranges_overlap():
    assert overlaps(t("08:00"), t("10:00"), t("09:00"), t("11:00"))


def test_touching_ranges_do_not_overlap():
    assert not overlaps(t("08:00"), t("10:00"), t("10:00"), t("12:00"))


def test_range_inside_another_overlaps():
    assert overlaps(t("08:00"), t("12:00"), t("09:00"), t("10:00"))


# --- weekly hours ---------------------------------------------------------

def test_weekly_hours_adds_only_own_shifts_of_the_week():
    cleaner = Cleaner(2, "B", "x")
    shifts = other_work_this_week(2, 10) + [
        make_shift(1, 2, "06:00", "09:00"),
        make_shift(2, 2, "12:00", "14:00"),
        make_shift(3, 9, "06:00", "08:00"),
    ]
    assert weekly_hours(cleaner, shifts) == 15


def test_weekly_hours_ignores_open_shifts_of_sick_cleaner():
    cleaner = Cleaner(1, "A", "x")
    open_shift = Shift(1, 1, 1, t("06:00"), t("10:00"), status=NEEDS_REPLACEMENT)
    flagged = Shift(2, 1, 1, t("12:00"), t("14:00"), status=NO_CANDIDATES)
    shifts = other_work_this_week(1, 10) + [open_shift, flagged, make_shift(3, 1, "15:00", "16:00")]
    assert weekly_hours(cleaner, shifts) == 11


def test_hours_after_taking_ignores_the_target_shift_owner():
    cleaner = Cleaner(2, "B", "x")
    target = make_shift(1, 2, "08:00", "10:00")  # already theirs: not counted twice
    assert hours_after_taking(cleaner, target, [target, *other_work_this_week(2, 10)]) == 12


# --- exclusions -----------------------------------------------------------

def test_excludes_sick_cleaner():
    cleaner = Cleaner(2, "B", "x", sick_days={DAY})
    assert exclusion_reason(cleaner, make_shift(1, 1, "08:00", "10:00"), []) == "sairaana"


def test_sickness_on_another_day_does_not_exclude():
    cleaner = Cleaner(2, "B", "x", sick_days={date(2026, 12, 2)})
    assert exclusion_reason(cleaner, make_shift(1, 1, "08:00", "10:00"), []) is None


def test_excludes_original_cleaner_of_the_shift():
    cleaner = Cleaner(1, "A", "x")
    target = make_shift(1, 1, "08:00", "10:00")
    assert exclusion_reason(cleaner, target, [target]) == "vuoron alkuperäinen tekijä"


def test_excludes_cleaner_with_overlapping_shift():
    cleaner = Cleaner(2, "B", "x")
    target = make_shift(1, 1, "08:00", "10:00")
    busy = make_shift(2, 2, "09:00", "11:00")
    assert exclusion_reason(cleaner, target, [target, busy]) == "päällekkäinen vuoro 09:00–11:00"


def test_allows_cleaner_whose_shift_ends_when_target_starts():
    cleaner = Cleaner(2, "B", "x")
    target = make_shift(1, 1, "10:00", "12:00")
    earlier = make_shift(2, 2, "08:00", "10:00")
    assert exclusion_reason(cleaner, target, [target, earlier]) is None


def test_excludes_cleaner_over_weekly_limit():
    cleaner = Cleaner(2, "B", "x", max_weekly_hours=37.5)
    target = make_shift(1, 1, "08:00", "10:00")
    reason = exclusion_reason(cleaner, target, [target, *other_work_this_week(2, 36)])
    assert reason == "viikkotunnit ylittyisivät (38 / 37.5 h)"


def test_allows_cleaner_reaching_exactly_weekly_limit():
    cleaner = Cleaner(2, "B", "x", max_weekly_hours=30)
    target = make_shift(1, 1, "08:00", "10:00")
    assert exclusion_reason(cleaner, target, [target, *other_work_this_week(2, 28)]) is None


# --- scoring --------------------------------------------------------------

def test_score_gives_all_points_to_ideal_cleaner():
    cleaner = Cleaner(2, "B", "Helsinki-keskusta", {"window"}, 37.5, {1})
    target = make_shift(1, 1, "08:00", "10:00")
    candidate = score_candidate(cleaner, target, SITE, [target])
    assert candidate.score == 3 + 3 + 2 + 2
    assert len(candidate.reasons) == 4


def test_score_zero_and_reasons_for_missing_skill_and_high_hours():
    cleaner = Cleaner(2, "B", "Espoo", set(), 10)
    target = make_shift(1, 1, "08:00", "10:00")
    candidate = score_candidate(cleaner, target, SITE, [target, *other_work_this_week(2, 8)])
    assert candidate.score == 0
    texts = [str(r) for r in candidate.reasons]
    assert "+0 ei osaamista: ikkunanpesu" in texts
    assert any("paljon tunteja" in t for t in texts)


def test_skill_ignored_when_site_needs_no_skill():
    site = Site(2, "Ei taitoa", "Espoo", "Espoo")
    cleaner = Cleaner(2, "B", "Vantaa", {"window"}, 37.5)
    target = make_shift(1, 1, "08:00", "10:00", site_id=2)
    candidate = score_candidate(cleaner, target, site, [target, *other_work_this_week(2, 30)])
    assert candidate.score == 0
    assert not any("osaa" in str(r) for r in candidate.reasons)


@pytest.mark.parametrize(
    "hours_before,points",
    [
        (16.75, 2),  # 18.75 h = exactly 50 %  -> low
        (17, 1),     # 19 h    = just over 50 % -> medium
        (28, 1),     # 30 h    = exactly 80 %  -> medium
        (34, 0),     # 36 h    = 96 %          -> high
    ],
)
def test_hours_points_by_weekly_load(hours_before: float, points: int):
    cleaner = Cleaner(2, "B", "Espoo", set(), 37.5)
    site = Site(2, "S", "Espoo", "Vantaa")
    target = make_shift(1, 1, "08:00", "10:00", site_id=2)
    week = [target, *other_work_this_week(2, hours_before)]
    assert score_candidate(cleaner, target, site, week).score == points


# --- ranking --------------------------------------------------------------

def test_ranking_orders_by_score_then_hours_then_name():
    target = make_shift(1, 1, "08:00", "10:00")
    cleaners = [
        Cleaner(1, "Sick", "x", sick_days={DAY}),
        Cleaner(2, "Low", "Espoo", set(), 37.5),
        Cleaner(3, "Best", "Helsinki-keskusta", {"window"}, 37.5, {1}),
        Cleaner(4, "Bertta", "Espoo", set(), 37.5),
        Cleaner(5, "Cecilia", "Espoo", set(), 37.5),  # same score as Bertta, more hours
    ]
    week = other_work_this_week(2, 30) + other_work_this_week(4, 20) + other_work_this_week(5, 22)
    result = find_replacement_candidates(target, SITE, cleaners, [target, *week])
    assert [c.cleaner.name for c in result.candidates] == ["Best", "Bertta", "Cecilia", "Low"]
    assert [e.cleaner.name for e in result.excluded] == ["Sick"]


def test_no_candidates_when_everyone_is_excluded():
    target = make_shift(1, 1, "08:00", "10:00")
    cleaners = [Cleaner(1, "A", "x", sick_days={DAY}), Cleaner(2, "B", "x", max_weekly_hours=1)]
    result = find_replacement_candidates(target, SITE, cleaners, [target])
    assert not result.has_candidates
    assert len(result.excluded) == 2


def test_no_candidates_when_there_are_no_cleaners():
    target = make_shift(1, 1, "08:00", "10:00")
    result = find_replacement_candidates(target, SITE, [], [target])
    assert not result.has_candidates
    assert result.excluded == []


# --- seed data demo scenarios -------------------------------------------

MONDAY = date(2026, 11, 30)


def rank_seed_shift_with_matti_sick(shift_id: int):
    """Rank a seed shift of Tuesday with Matti sick that day, against the whole week."""
    cleaners = seed.make_cleaners()
    cleaners[0].sick_days = {DAY}
    sites = {s.id: s for s in seed.make_sites()}
    week = [s for s in seed.make_shifts(MONDAY) if s.start.date() < MONDAY + timedelta(days=7)]
    target = next(s for s in week if s.id == shift_id)
    return find_replacement_candidates(target, sites[target.site_id], cleaners, week)


def test_seed_matti_morning_shift_has_no_candidates():
    assert not rank_seed_shift_with_matti_sick(seed.shift_id(DAY, 1)).has_candidates


def test_seed_matti_afternoon_shift_ranks_and_excludes():
    result = rank_seed_shift_with_matti_sick(seed.shift_id(DAY, 10))
    excluded = {e.cleaner.name: e.reason for e in result.excluded}
    assert "viikkotunnit" in excluded["Mikko Hämäläinen"]
    assert "viikkotunnit" in excluded["Elina Lehtonen"]
    assert "päällekkäinen" in excluded["Ville Järvinen"]
    assert "päällekkäinen" in excluded["Leena Nieminen"]
    assert "Juha Mäkinen" not in excluded  # his shift ends exactly at 15:00
    assert result.candidates[0].cleaner.name == "Aino Korhonen"


def test_cancelled_shift_does_not_block_or_count_hours():
    cleaner = Cleaner(2, "B", "x", max_weekly_hours=10)
    target = make_shift(1, 1, "08:00", "10:00")
    cancelled = Shift(2, 1, 2, t("08:00"), t("12:00"), status="cancelled")
    assert exclusion_reason(cleaner, target, [target, cancelled, *other_work_this_week(2, 8)]) is None


def test_scoring_rules_text_matches_config_weights():
    from app import config
    from app.ranking import scoring_rules

    rules = scoring_rules()
    assert [points for _, points in rules] == [
        config.POINTS_WORKED_AT_SITE,
        config.POINTS_HAS_SKILL,
        config.POINTS_SAME_AREA,
        config.POINTS_LOW_HOURS,
        config.POINTS_MEDIUM_HOURS,
    ]
    assert "50 %" in rules[3][0] and "80 %" in rules[4][0]


def test_reasons_have_short_tags_for_the_ui():
    cleaner = Cleaner(2, "B", "Helsinki-keskusta", {"window"}, 37.5, {1})
    target = make_shift(1, 1, "08:00", "10:00")
    tags = [r.tag for r in score_candidate(cleaner, target, SITE, [target]).reasons]
    assert tags == ["kohde tuttu", "ikkunanpesu", "sama alue", "viikko 2 / 37.5 h"]


def test_excludes_cleaner_who_declined_this_shift():
    cleaner = Cleaner(2, "B", "x")
    target = Shift(1, 1, 1, t("08:00"), t("10:00"), declined_cleaner_ids={2})
    assert exclusion_reason(cleaner, target, [target]) == "kieltäytyi tästä vuorosta"


def test_offered_shift_reserves_the_cleaners_time():
    cleaner = Cleaner(2, "B", "x")
    target = make_shift(1, 1, "08:00", "10:00")
    offered = Shift(2, 1, 2, t("09:00"), t("11:00"), status="offered")
    assert exclusion_reason(cleaner, target, [target, offered]).startswith("päällekkäinen vuoro")
