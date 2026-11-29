from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from app import db, seed
from app.models import NO_CANDIDATES, OFFERED, Plan

TODAY = date(2026, 12, 1)    # a Tuesday
MONDAY = date(2026, 11, 30)  # the demo data starts from this week's Monday
SHIFTS_PER_DAY = len(seed.DAY_PATTERN)
FIRST, SECOND = seed.shift_id(MONDAY, 1), seed.shift_id(MONDAY, 2)


def fresh_engine(database_url: str):
    engine = db.make_engine(database_url)
    db.init_db(engine, TODAY)
    return engine


def test_init_db_seeds_empty_database_once(database_url: str):
    engine = db.make_engine(database_url)
    db.init_db(engine, TODAY)
    db.init_db(engine, TODAY)  # second start must not duplicate data
    assert len(db.load_cleaners(engine)) == len(seed.make_cleaners())
    assert len(db.load_sites(engine)) == len(seed.make_sites())


def test_loaded_cleaner_matches_seed(database_url: str):
    engine = db.make_engine(database_url)
    db.init_db(engine, TODAY)
    loaded = {c.id: c for c in db.load_cleaners(engine)}
    assert loaded[1] == seed.make_cleaners()[0]  # sets and floats survive the round trip


def test_loaded_sites_match_seed_including_contact_email(database_url: str):
    engine = db.make_engine(database_url)
    db.init_db(engine, TODAY)
    assert db.load_sites(engine) == seed.make_sites()


def test_load_shifts_for_day_returns_only_that_day(database_url: str):
    engine = fresh_engine(database_url)
    shifts = db.load_shifts_for_day(engine, TODAY)
    assert len(shifts) == SHIFTS_PER_DAY
    assert {s.start.date() for s in shifts} == {TODAY}
    assert db.load_shifts_for_day(engine, date(2026, 12, 5)) == []  # Saturday: no shifts


def test_seed_covers_two_weeks_of_weekdays(database_url: str):
    engine = fresh_engine(database_url)
    assert len(db.load_shifts_for_week(engine, TODAY)) == 5 * SHIFTS_PER_DAY
    assert len(db.load_shifts_for_week(engine, TODAY + timedelta(weeks=1))) == 5 * SHIFTS_PER_DAY
    assert db.load_shifts_for_week(engine, TODAY + timedelta(weeks=2)) == []
    assert db.demo_range(db.load_week_start(engine)) == (MONDAY, date(2026, 12, 13))


def test_sick_day_is_saved_for_that_day_only(database_url: str):
    engine = fresh_engine(database_url)
    plan = Plan(statuses={}, message="sairas", sick_cleaner_id=1, sick_day=TODAY)
    db.save_plan(engine, plan, db.load_shift(engine, FIRST).start, db.load_revision(engine))
    assert db.load_cleaner(engine, 1).sick_days == {TODAY}


def test_data_from_last_week_is_detected(database_url: str):
    engine = fresh_engine(database_url)
    assert not db.data_is_from_an_old_week(engine, date(2026, 12, 6))  # Sunday, same week
    assert db.data_is_from_an_old_week(engine, date(2026, 12, 7))      # next Monday


def test_aiven_postgres_url_uses_psycopg_driver():
    url = "postgres://avnadmin:secret@host.aivencloud.com:12345/defaultdb?sslmode=require"
    assert db.sqlalchemy_url(url) == (
        "postgresql+psycopg://avnadmin:secret@host.aivencloud.com:12345/defaultdb?sslmode=require"
    )


def test_postgresql_url_also_uses_psycopg_driver():
    assert db.sqlalchemy_url("postgresql://u:p@h/d").startswith("postgresql+psycopg://")


def test_sqlite_url_is_unchanged():
    assert db.sqlalchemy_url("sqlite:///kotova.db") == "sqlite:///kotova.db"


def test_database_description_hides_the_password():
    engine = db.make_engine("postgres://avnadmin:secret@pg-demo.aivencloud.com:12345/defaultdb")
    assert db.describe_database(engine) == "postgresql at pg-demo.aivencloud.com"


def test_database_description_for_sqlite_file():
    assert db.describe_database(db.make_engine("sqlite:///kotova.db")) == "sqlite file kotova.db"


def test_offer_details_survive_save_and_load(database_url: str):
    engine = fresh_engine(database_url)
    shift = db.load_shift(engine, FIRST)
    offered = replace(
        shift, cleaner_id=7, start=shift.start + timedelta(hours=2), end=shift.end + timedelta(hours=2),
        original_cleaner_id=1, original_start=shift.start, original_end=shift.end,
        declined_cleaner_ids={2, 4},
    )
    plan = Plan(statuses={FIRST: OFFERED}, message="test", updated_shifts=[offered])
    db.save_plan(engine, plan, shift.start, db.load_revision(engine))
    loaded = db.load_shift(engine, FIRST)
    assert loaded == replace(offered, status=OFFERED, version=shift.version + 1)
    assert loaded.is_moved


# --- versions and concurrent saves ------------------------------------------------

def test_save_bumps_version_of_changed_shifts_only(database_url: str):
    engine = fresh_engine(database_url)
    plan = Plan(statuses={FIRST: NO_CANDIDATES}, message="test")
    db.save_plan(engine, plan, db.load_shift(engine, FIRST).start, db.load_revision(engine))
    assert db.load_shift(engine, FIRST).version == 2
    assert db.load_shift(engine, SECOND).version == 1


def test_save_with_old_revision_is_rejected_and_writes_nothing(database_url: str):
    engine = fresh_engine(database_url)
    seen = db.load_revision(engine)
    now = db.load_shift(engine, FIRST).start
    db.save_plan(engine, Plan(statuses={SECOND: NO_CANDIDATES}, message="first"), now, seen)  # someone else
    with pytest.raises(db.ConcurrentChangeError):
        db.save_plan(engine, Plan(statuses={FIRST: NO_CANDIDATES}, message="second"), now, seen)
    assert db.load_shift(engine, FIRST).status != NO_CANDIDATES
    assert [e.message for e in db.load_log(engine, 10)] == ["first"]


def test_each_save_moves_the_revision_on(database_url: str):
    engine = fresh_engine(database_url)
    before = db.load_revision(engine)
    db.save_plan(engine, Plan(statuses={}, message="x"), db.load_shift(engine, FIRST).start, before)
    assert db.load_revision(engine) == before + 1


def test_reset_keeps_revision_counting_up(database_url: str):
    # An action that read the data before a reset must not be saved after it.
    engine = fresh_engine(database_url)
    before = db.load_revision(engine)
    db.replace_demo_data(engine, TODAY, before, datetime(2026, 12, 1, 9), "nollattu")
    assert db.load_revision(engine) > before


def test_old_schema_is_rebuilt_with_fresh_demo_data(database_url: str):
    from sqlalchemy import text

    engine = db.make_engine(database_url)
    with engine.begin() as conn:  # a table from an older version, missing the new columns
        conn.execute(text("CREATE TABLE shifts (id INTEGER PRIMARY KEY, status VARCHAR)"))
    assert not db.schema_is_current(engine)
    db.init_db(engine, TODAY)
    assert db.schema_is_current(engine)
    assert len(db.load_shifts_for_day(engine, TODAY)) == SHIFTS_PER_DAY


def test_shift_ids_are_unique_and_tied_to_the_date():
    ids = [s.id for s in seed.make_shifts(MONDAY)]
    assert len(ids) == len(set(ids))
    # A week later the data starts from another Monday, but the same day keeps the same ids.
    next_monday = MONDAY + timedelta(weeks=1)
    later = {s.id: s.start for s in seed.make_shifts(next_monday)}
    earlier = {s.id: s.start for s in seed.make_shifts(MONDAY)}
    assert all(earlier[i] == later[i] for i in earlier.keys() & later.keys())


def test_second_reset_at_the_same_moment_is_rejected(database_url: str):
    # Two requests both saw the old revision (e.g. both noticed a new week): only one may reload.
    engine = fresh_engine(database_url)
    seen = db.load_revision(engine)
    db.replace_demo_data(engine, TODAY, seen, datetime(2026, 12, 1, 9), "first")
    with pytest.raises(db.ConcurrentChangeError):
        db.replace_demo_data(engine, TODAY, seen, datetime(2026, 12, 1, 9), "second")
    assert len(db.load_shifts_for_week(engine, TODAY)) == 5 * SHIFTS_PER_DAY  # loaded once
    assert [e.message for e in db.load_log(engine, 10)] == ["first"]
