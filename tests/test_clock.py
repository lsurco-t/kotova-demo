from datetime import time

from app import clock


def test_planning_now_uses_fixed_demo_time(monkeypatch):
    monkeypatch.setattr(clock, "DEMO_TIME", time(5, 30))
    now = clock.planning_now()
    assert (now.date(), now.time()) == (clock.local_today(), time(5, 30))


def test_planning_now_follows_real_clock_without_demo_time(monkeypatch):
    monkeypatch.setattr(clock, "DEMO_TIME", None)
    assert abs((clock.planning_now() - clock.local_now()).total_seconds()) < 5
