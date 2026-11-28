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
