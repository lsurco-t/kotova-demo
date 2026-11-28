from datetime import date, datetime

import pytest

from app import seed
from app.models import Cleaner, Shift, Site
from app.ranking import (
    exclusion_reason,
    overlaps,
    rank_candidates,
    score_candidate,
    weekly_hours,
)

DAY = date(2026, 12, 1)


def t(hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(DAY.year, DAY.month, DAY.day, h, m)


def shift(id, cleaner_id, start, end, site_id=1):
    return Shift(id, site_id, cleaner_id, t(start), t(end))


SITE = Site(1, "Testikohde", "Helsinki", "Helsinki-keskusta", "window")


# --- overlaps -----------------------------------------------------------

def test_overlapping_ranges():
    assert overlaps(t("08:00"), t("10:00"), t("09:00"), t("11:00"))


def test_touching_ranges_do_not_overlap():
    assert not overlaps(t("08:00"), t("10:00"), t("10:00"), t("12:00"))


def test_contained_range_overlaps():
    assert overlaps(t("08:00"), t("12:00"), t("09:00"), t("10:00"))


# --- weekly hours ---------------------------------------------------------

def test_weekly_hours_adds_todays_shifts():
    c = Cleaner(2, "B", "x", hours_before_today=10)
    shifts = [shift(1, 2, "06:00", "09:00"), shift(2, 2, "12:00", "14:00"), shift(3, 9, "06:00", "08:00")]
    assert weekly_hours(c, shifts) == 15


# --- exclusions -----------------------------------------------------------

def test_sick_cleaner_is_excluded():
    c = Cleaner(2, "B", "x", is_sick=True)
    assert exclusion_reason(c, shift(1, 1, "08:00", "10:00"), []) == "sairaana"


def test_original_cleaner_is_excluded():
    c = Cleaner(1, "A", "x")
    target = shift(1, 1, "08:00", "10:00")
    assert exclusion_reason(c, target, [target]) is not None


def test_overlapping_shift_excludes():
    c = Cleaner(2, "B", "x")
    target = shift(1, 1, "08:00", "10:00")
    busy = shift(2, 2, "09:00", "11:00")
    reason = exclusion_reason(c, target, [target, busy])
    assert reason.startswith("päällekkäinen vuoro 09:00")


def test_shift_ending_at_start_does_not_exclude():
    c = Cleaner(2, "B", "x")
    target = shift(1, 1, "10:00", "12:00")
    earlier = shift(2, 2, "08:00", "10:00")
    assert exclusion_reason(c, target, [target, earlier]) is None


def test_exceeding_weekly_hours_excludes():
    c = Cleaner(2, "B", "x", max_weekly_hours=37.5, hours_before_today=36)
    target = shift(1, 1, "08:00", "10:00")
    reason = exclusion_reason(c, target, [target])
    assert "viikkotunnit ylittyisivät (38 / 37.5 h)" in reason


def test_reaching_exactly_the_limit_is_allowed():
    c = Cleaner(2, "B", "x", max_weekly_hours=30, hours_before_today=28)
    target = shift(1, 1, "08:00", "10:00")
    assert exclusion_reason(c, target, [target]) is None


# --- scoring --------------------------------------------------------------

def test_score_all_points():
    c = Cleaner(2, "B", "Helsinki-keskusta", {"window"}, 37.5, 0, {1})
    target = shift(1, 1, "08:00", "10:00")
    cand = score_candidate(c, target, SITE, [target])
    assert cand.score == 3 + 3 + 2 + 2
    assert len(cand.reasons) == 4


def test_score_no_points():
    c = Cleaner(2, "B", "Espoo", set(), 10, 8, set())
    target = shift(1, 1, "08:00", "10:00")
    cand = score_candidate(c, target, SITE, [target])
    assert cand.score == 0
    assert any("ei osaamista" in r for r in cand.reasons)
    assert any("paljon tunteja" in r for r in cand.reasons)


def test_skill_not_scored_when_site_needs_none():
    site = Site(2, "Ei taitoa", "Espoo", "Espoo")
    c = Cleaner(2, "B", "Vantaa", {"window"}, 37.5, 30, set())
    target = shift(1, 1, "08:00", "10:00", site_id=2)
    cand = score_candidate(c, target, site, [target])
    assert cand.score == 0
    assert not any("osaa" in r for r in cand.reasons)


@pytest.mark.parametrize("before,points", [(16, 2), (26, 1), (34, 0)])
def test_hours_points(before, points):
    # 2 h shift, max 37.5 -> 18 h = 48 %, 28 h = 75 %, 36 h = 96 %
    c = Cleaner(2, "B", "Espoo", set(), 37.5, before, set())
    site = Site(2, "S", "Espoo", "Vantaa")
    target = shift(1, 1, "08:00", "10:00", site_id=2)
    assert score_candidate(c, target, site, [target]).score == points


# --- ranking --------------------------------------------------------------

def test_ranking_orders_by_score_then_hours_then_name():
    target = shift(1, 1, "08:00", "10:00")
    cleaners = [
        Cleaner(1, "Sick", "x", is_sick=True),
        Cleaner(2, "Low", "Espoo", set(), 37.5, 30, set()),
        Cleaner(3, "Best", "Helsinki-keskusta", {"window"}, 37.5, 0, {1}),
        Cleaner(4, "Bertta", "Espoo", set(), 37.5, 20, set()),  # same score as Cecilia, fewer hours
        Cleaner(5, "Cecilia", "Espoo", set(), 37.5, 22, set()),
    ]
    result = rank_candidates(target, SITE, cleaners, [target])
    assert [c.cleaner.name for c in result.candidates] == ["Best", "Bertta", "Cecilia", "Low"]
    assert [e.cleaner.name for e in result.excluded] == ["Sick"]


def test_no_candidates_when_everyone_excluded():
    target = shift(1, 1, "08:00", "10:00")
    cleaners = [Cleaner(1, "A", "x", is_sick=True), Cleaner(2, "B", "x", max_weekly_hours=1)]
    result = rank_candidates(target, SITE, cleaners, [target])
    assert not result.has_candidates
    assert len(result.excluded) == 2


# --- seed data scenarios --------------------------------------------------

def _seed_with_matti_sick():
    cleaners = seed.make_cleaners()
    cleaners[0].is_sick = True
    return cleaners, {s.id: s for s in seed.make_sites()}, seed.make_shifts(DAY)


def test_seed_morning_shift_has_no_candidates():
    cleaners, sites, shifts = _seed_with_matti_sick()
    morning = shifts[0]
    result = rank_candidates(morning, sites[morning.site_id], cleaners, shifts)
    assert not result.has_candidates


def test_seed_afternoon_shift_ranks_and_excludes():
    cleaners, sites, shifts = _seed_with_matti_sick()
    afternoon = next(s for s in shifts if s.id == 10)
    result = rank_candidates(afternoon, sites[afternoon.site_id], cleaners, shifts)
    excluded = {e.cleaner.name: e.reason for e in result.excluded}
    assert "viikkotunnit" in excluded["Mikko Hämäläinen"]
    assert "viikkotunnit" in excluded["Elina Lehtonen"]
    assert "päällekkäinen" in excluded["Ville Järvinen"]
    assert "päällekkäinen" in excluded["Leena Nieminen"]
    assert "Juha Mäkinen" not in excluded  # his shift ends exactly at 15:00
    assert result.candidates[0].cleaner.name == "Aino Korhonen"
