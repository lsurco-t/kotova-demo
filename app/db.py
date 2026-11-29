"""Database access with SQLAlchemy Core.

The same code runs on local SQLite and on Aiven PostgreSQL; only the
DATABASE_URL changes. Rows are converted to the plain dataclasses in
models.py so the rest of the app never sees database objects.
"""

import os
from datetime import date, datetime, timedelta

from sqlalchemy import (
    JSON,
    Column,
    Connection,
    Date,
    DateTime,
    Engine,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    delete,
    func,
    insert,
    inspect,
    select,
    update,
)

from app import seed
from app.config import DEMO_WEEKS
from app.dates import day_bounds, week_start
from app.models import Cleaner, LogEntry, Plan, Shift, Site

DEFAULT_DATABASE_URL = "sqlite:///kotova.db"

# Largest INTEGER value PostgreSQL stores (32 bits). Routes reject bigger ids before they get here.
MAX_INT = 2**31 - 1

metadata = MetaData()

cleaners_table = Table(
    "cleaners",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String, nullable=False),
    Column("area", String, nullable=False),
    Column("skills", JSON, nullable=False),  # list of skill keys
    Column("max_weekly_hours", Float, nullable=False),
    Column("past_site_ids", JSON, nullable=False),  # list of site ids
    Column("sick_days", JSON, nullable=False, default=list),  # list of ISO dates, e.g. "2026-12-01"
)

sites_table = Table(
    "sites",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String, nullable=False),
    Column("city", String, nullable=False),
    Column("area", String, nullable=False),
    Column("required_skill", String, nullable=True),
    Column("contact_email", String, nullable=False, default=""),
)

shifts_table = Table(
    "shifts",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("site_id", ForeignKey("sites.id"), nullable=False),
    Column("cleaner_id", ForeignKey("cleaners.id"), nullable=True),
    Column("starts_at", DateTime, nullable=False),  # "end" is reserved in SQL
    Column("ends_at", DateTime, nullable=False),
    Column("status", String, nullable=False),
    Column("checked_in_at", DateTime, nullable=True),
    Column("original_cleaner_id", ForeignKey("cleaners.id"), nullable=True),
    Column("original_starts_at", DateTime, nullable=True),
    Column("original_ends_at", DateTime, nullable=True),
    Column("declined_cleaner_ids", JSON, nullable=False, default=list),  # list of cleaner ids
    Column("version", Integer, nullable=False, default=1),  # +1 on every change, see Shift.version
)

log_table = Table(
    "log_entries",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", DateTime, nullable=False),
    Column("message", String, nullable=False),
)


# --- setup ---------------------------------------------------------------

# One row. Every save checks that nothing was saved since its data was read, and adds 1.
# This stops two actions at the same moment from both passing their checks on old data.
app_state_table = Table(
    "app_state",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("revision", Integer, nullable=False),
    Column("week_start", Date, nullable=False),  # Monday of the first week the demo data covers
)


class ConcurrentChangeError(Exception):
    """Someone else saved a change between this action reading the data and saving."""


def database_url() -> str:
    return os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL


def sqlalchemy_url(url: str) -> str:
    """Point PostgreSQL URLs at the psycopg 3 driver.

    Aiven gives 'postgres://...'; SQLAlchemy needs 'postgresql+psycopg://...'.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


def make_engine(url: str) -> Engine:
    # pre_ping replaces connections the cloud database closed while idle.
    return create_engine(sqlalchemy_url(url), pool_pre_ping=True)


def describe_database(engine: Engine) -> str:
    """Which database is in use, for the startup log. Never includes the password."""
    url = engine.url
    if url.host:
        return f"{url.get_backend_name()} at {url.host}"
    return f"{url.get_backend_name()} file {url.database}"


def init_db(engine: Engine, today: date) -> None:
    """Create tables and load the fake data if the database is empty.

    There is no migration tool: if the tables were made by an older version of
    the code (columns differ), the demo data is rebuilt from scratch.
    """
    if not schema_is_current(engine):
        metadata.drop_all(engine)
    metadata.create_all(engine)
    if is_empty(engine):
        insert_seed_data(engine, week_start(today))


def schema_is_current(engine: Engine) -> bool:
    """True if every table that exists has exactly the columns the code expects."""
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    return all(
        {c["name"] for c in inspector.get_columns(table.name)} == set(table.columns.keys())
        for table in metadata.sorted_tables
        if table.name in existing
    )


def replace_demo_data(engine: Engine, today: date, revision: int, created_at: datetime, message: str) -> None:
    """Replace all data with fresh fake data from this week's Monday, in one transaction.

    Like save_plan it claims `revision` first: of two resets (or week rollovers) at the same moment,
    only one goes through and the other raises ConcurrentChangeError. The revision keeps counting
    up, so an action that read the data before the reset cannot be saved after it.
    """
    with engine.begin() as conn:
        claim_revision(conn, revision)
        for table in (shifts_table, cleaners_table, sites_table, log_table):  # shifts first: foreign keys
            conn.execute(delete(table))
        state = update(app_state_table).where(app_state_table.c.id == 1)
        conn.execute(state.values(week_start=week_start(today)))
        insert_seed_rows(conn, week_start(today))
        conn.execute(insert(log_table).values(created_at=created_at, message=message))


def data_is_from_an_old_week(engine: Engine, today: date) -> bool:
    """True once a new week has started since the demo data was loaded."""
    return load_week_start(engine) != week_start(today)


def is_empty(engine: Engine) -> bool:
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(cleaners_table)) == 0


def insert_seed_data(engine: Engine, first_monday: date) -> None:
    with engine.begin() as conn:
        conn.execute(insert(app_state_table).values(id=1, revision=1, week_start=first_monday))
        insert_seed_rows(conn, first_monday)


def insert_seed_rows(conn: Connection, first_monday: date) -> None:
    conn.execute(insert(cleaners_table), [cleaner_to_row(c) for c in seed.make_cleaners()])
    conn.execute(insert(sites_table), [site_to_row(s) for s in seed.make_sites()])
    conn.execute(insert(shifts_table), [shift_to_row(s) for s in seed.make_shifts(first_monday)])


# --- row <-> dataclass conversion ---------------------------------------

def cleaner_to_row(c: Cleaner) -> dict:
    return {
        "id": c.id, "name": c.name, "area": c.area, "skills": sorted(c.skills),
        "max_weekly_hours": c.max_weekly_hours, "past_site_ids": sorted(c.past_site_ids),
        "sick_days": sorted(d.isoformat() for d in c.sick_days),
    }


def row_to_cleaner(r) -> Cleaner:
    return Cleaner(
        id=r.id, name=r.name, area=r.area, skills=set(r.skills),
        max_weekly_hours=r.max_weekly_hours, past_site_ids=set(r.past_site_ids),
        sick_days={date.fromisoformat(d) for d in r.sick_days},
    )


def site_to_row(s: Site) -> dict:
    return {
        "id": s.id, "name": s.name, "city": s.city, "area": s.area, "required_skill": s.required_skill,
        "contact_email": s.contact_email,
    }


def row_to_site(r) -> Site:
    return Site(
        id=r.id, name=r.name, city=r.city, area=r.area, required_skill=r.required_skill,
        contact_email=r.contact_email,
    )


def shift_to_row(s: Shift) -> dict:
    return {
        "id": s.id, "site_id": s.site_id, "cleaner_id": s.cleaner_id, "starts_at": s.start,
        "ends_at": s.end, "status": s.status, "checked_in_at": s.checked_in_at,
        "original_cleaner_id": s.original_cleaner_id, "original_starts_at": s.original_start,
        "original_ends_at": s.original_end, "declined_cleaner_ids": sorted(s.declined_cleaner_ids),
        "version": s.version,
    }


def row_to_shift(r) -> Shift:
    return Shift(
        id=r.id, site_id=r.site_id, cleaner_id=r.cleaner_id, start=r.starts_at,
        end=r.ends_at, status=r.status, checked_in_at=r.checked_in_at,
        original_cleaner_id=r.original_cleaner_id, original_start=r.original_starts_at,
        original_end=r.original_ends_at, declined_cleaner_ids=set(r.declined_cleaner_ids or []),
        version=r.version,
    )


# --- queries -------------------------------------------------------------

def load_cleaners(engine: Engine) -> list[Cleaner]:
    with engine.connect() as conn:
        rows = conn.execute(select(cleaners_table).order_by(cleaners_table.c.name))
        return [row_to_cleaner(r) for r in rows]


def load_sites(engine: Engine) -> list[Site]:
    with engine.connect() as conn:
        rows = conn.execute(select(sites_table).order_by(sites_table.c.id))
        return [row_to_site(r) for r in rows]


def load_shifts_between(engine: Engine, start: datetime, end: datetime) -> list[Shift]:
    """Shifts starting at or after `start` and before `end`."""
    query = (
        select(shifts_table)
        .where(shifts_table.c.starts_at >= start, shifts_table.c.starts_at < end)
        .order_by(shifts_table.c.starts_at, shifts_table.c.id)
    )
    with engine.connect() as conn:
        return [row_to_shift(r) for r in conn.execute(query)]


def load_shifts_for_day(engine: Engine, day: date) -> list[Shift]:
    return load_shifts_between(engine, *day_bounds(day, 1))


def load_shifts_for_week(engine: Engine, day: date) -> list[Shift]:
    """The whole week (Mon–Sun) of the day: weekly hours and the week view need all of it."""
    return load_shifts_between(engine, *day_bounds(week_start(day), 7))


def load_shifts_for_cleaner(engine: Engine, cleaner_id: int) -> list[Shift]:
    query = (
        select(shifts_table).where(shifts_table.c.cleaner_id == cleaner_id).order_by(shifts_table.c.starts_at)
    )
    with engine.connect() as conn:
        return [row_to_shift(r) for r in conn.execute(query)]


def load_week_start(engine: Engine) -> date | None:
    with engine.connect() as conn:
        return conn.scalar(select(app_state_table.c.week_start).where(app_state_table.c.id == 1))


def demo_range(first_monday: date) -> tuple[date, date]:
    """First and last day the demo data covers."""
    return first_monday, first_monday + timedelta(weeks=DEMO_WEEKS, days=-1)


def load_cleaner(engine: Engine, cleaner_id: int) -> Cleaner | None:
    with engine.connect() as conn:
        row = conn.execute(select(cleaners_table).where(cleaners_table.c.id == cleaner_id)).first()
        return row_to_cleaner(row) if row else None


def load_shift(engine: Engine, shift_id: int) -> Shift | None:
    with engine.connect() as conn:
        row = conn.execute(select(shifts_table).where(shifts_table.c.id == shift_id)).first()
        return row_to_shift(row) if row else None


def load_revision(engine: Engine) -> int:
    """Read this before loading the data an action decides on; pass it to save_plan."""
    with engine.connect() as conn:
        return conn.scalar(select(app_state_table.c.revision).where(app_state_table.c.id == 1)) or 0


def load_log(engine: Engine, limit: int) -> list[LogEntry]:
    query = select(log_table).order_by(log_table.c.id.desc()).limit(limit)
    with engine.connect() as conn:
        return [LogEntry(r.id, r.created_at, r.message) for r in conn.execute(query)]


# --- writes (each one is a single transaction) ---------------------------

def update_statuses(conn: Connection, status_by_shift: dict[int, str]) -> None:
    for shift_id, status in status_by_shift.items():
        conn.execute(update(shifts_table).where(shifts_table.c.id == shift_id).values(status=status))


def save_plan(engine: Engine, plan: Plan, created_at: datetime, revision: int) -> None:
    """Save everything a workflow step decided, all or nothing.

    `revision` is what load_revision returned before the data was read. If anything was
    saved since, nothing is written and ConcurrentChangeError is raised.
    """
    with engine.begin() as conn:
        claim_revision(conn, revision)
        if plan.sick_cleaner_id is not None and plan.sick_day is not None:
            add_sick_day(conn, plan.sick_cleaner_id, plan.sick_day)
        for shift in plan.updated_shifts:
            save_shift(conn, shift)
        update_statuses(conn, plan.statuses)
        bump_versions(conn, changed_shift_ids(plan))
        conn.execute(insert(log_table).values(created_at=created_at, message=plan.message))


def claim_revision(conn: Connection, expected: int) -> None:
    """Add 1 to the revision only if it is still `expected`. The UPDATE locks the row, so of
    two saves at the same moment the second one waits and then finds the revision changed."""
    result = conn.execute(
        update(app_state_table)
        .where(app_state_table.c.id == 1, app_state_table.c.revision == expected)
        .values(revision=app_state_table.c.revision + 1)
    )
    if result.rowcount != 1:
        raise ConcurrentChangeError


def add_sick_day(conn: Connection, cleaner_id: int, day: date) -> None:
    where = cleaners_table.c.id == cleaner_id
    days = set(conn.scalar(select(cleaners_table.c.sick_days).where(where)) or [])
    conn.execute(update(cleaners_table).where(where).values(sick_days=sorted(days | {day.isoformat()})))


def changed_shift_ids(plan: Plan) -> set[int]:
    return set(plan.statuses) | {s.id for s in plan.updated_shifts}


def bump_versions(conn: Connection, shift_ids: set[int]) -> None:
    if shift_ids:
        conn.execute(
            update(shifts_table)
            .where(shifts_table.c.id.in_(shift_ids))
            .values(version=shifts_table.c.version + 1)
        )


def save_shift(conn: Connection, shift: Shift) -> None:
    """Write a changed shift (cleaner, times, offer details). Its status comes from plan.statuses."""
    skip = ("id", "site_id", "status", "version")  # status from plan.statuses, version from bump_versions
    values = {k: v for k, v in shift_to_row(shift).items() if k not in skip}
    conn.execute(update(shifts_table).where(shifts_table.c.id == shift.id).values(**values))
