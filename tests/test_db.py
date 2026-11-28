from app import db, seed
from app.clock import local_today


def test_init_db_seeds_empty_database_once(database_url: str):
    engine = db.make_engine(database_url)
    db.init_db(engine)
    db.init_db(engine)  # second start must not duplicate data
    assert len(db.load_cleaners(engine)) == len(seed.make_cleaners())
    assert len(db.load_sites(engine)) == len(seed.make_sites())


def test_loaded_cleaner_matches_seed(database_url: str):
    engine = db.make_engine(database_url)
    db.init_db(engine)
    loaded = {c.id: c for c in db.load_cleaners(engine)}
    assert loaded[1] == seed.make_cleaners()[0]  # sets and floats survive the round trip


def test_load_shifts_for_day_returns_only_that_day(database_url: str):
    engine = db.make_engine(database_url)
    db.init_db(engine)
    today = local_today()
    assert len(db.load_shifts_for_day(engine, today)) == len(seed.make_shifts(today))
    assert db.load_shifts_for_day(engine, today.replace(year=today.year - 1)) == []
