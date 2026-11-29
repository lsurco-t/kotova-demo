from app import clock


def test_local_now_is_wall_clock_time_without_timezone():
    # Shifts are stored as naive Finnish times, so "now" must be naive too.
    assert clock.local_now().tzinfo is None
