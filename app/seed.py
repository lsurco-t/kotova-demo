"""Fake demo data. All names and sites are invented.

Two calendar weeks (this week and next), the same shift pattern every weekday, no weekend
shifts. Built so the demo shows every case when Matti is marked sick on any weekday:
- 06:00–10:00 Tikkurila: everyone is busy or over hours -> "no candidates".
- 15:00–18:00 Aviapolis: several candidates; Mikko and Elina excluded by
  weekly hours, Ville and Leena by overlapping shifts.
Weekly hours come from the week's shifts, e.g. Matti 5 × 7 h = 35 h of 37.5 h.
"""

from datetime import date, datetime, time, timedelta

from app.config import DEFAULT_MAX_WEEKLY_HOURS as FULL_TIME
from app.config import DEMO_WEEKS
from app.models import Cleaner, Shift, Site

# The cleaner the demo hint suggests marking sick.
DEMO_CLEANER_ID = 1

# Shift ids come from the calendar date: days since ID_EPOCH * 100 + pattern number. The same id
# always means the same day, also after a reset or when a new week starts, so a form from an old
# page can never act on another day's shift.
ID_EPOCH = date(2000, 1, 1)
SHIFT_ID_DAY_FACTOR = 100
WORKDAYS_PER_WEEK = 5

H_CENTER = "Helsinki-keskusta"
H_EAST = "Itä-Helsinki"
H_NORTH = "Pohjois-Helsinki"
ESPOO = "Espoo"
VANTAA = "Vantaa"


def make_cleaners() -> list[Cleaner]:
    # (id, name, home area, skills, max weekly hours, sites worked at before)
    return [
        Cleaner(1, "Matti Virtanen", VANTAA, {"window"}, FULL_TIME, {11, 13}),
        Cleaner(2, "Aino Korhonen", H_CENTER, {"window"}, FULL_TIME, {1, 13, 15}),
        Cleaner(3, "Juha Mäkinen", ESPOO, set(), FULL_TIME, {7, 10}),
        Cleaner(4, "Leena Nieminen", H_EAST, {"floor_care"}, 30, {3, 4}),
        Cleaner(5, "Mikko Hämäläinen", VANTAA, {"window", "floor_care"}, FULL_TIME, {11, 12, 13}),
        Cleaner(6, "Sari Laine", H_CENTER, set(), FULL_TIME, {2, 15}),
        Cleaner(7, "Pekka Heikkinen", ESPOO, {"window"}, 20, {7, 8}),
        Cleaner(8, "Hanna Koskinen", H_NORTH, set(), FULL_TIME, {5, 6, 13}),
        Cleaner(9, "Ville Järvinen", H_EAST, {"floor_care"}, FULL_TIME, {3, 9}),
        Cleaner(10, "Elina Lehtonen", VANTAA, set(), 16, {12, 14}),
    ]


def mail(name: str) -> str:
    """Fake client address. example.com is reserved, so a sent draft never reaches anyone."""
    return f"{name}@example.com"


def make_sites() -> list[Site]:
    return [
        Site(1, "Kampin toimistotalo", "Helsinki", H_CENTER, "window", contact_email=mail("kamppi")),
        Site(2, "Kallion päiväkoti", "Helsinki", H_CENTER, contact_email=mail("kallio.paivakoti")),
        Site(3, "Itäkeskuksen liiketila", "Helsinki", H_EAST, "floor_care", contact_email=mail("itakeskus")),
        Site(4, "Herttoniemen varasto", "Helsinki", H_EAST, contact_email=mail("herttoniemi")),
        Site(5, "Oulunkylän koulu", "Helsinki", H_NORTH, contact_email=mail("oulunkyla.koulu")),
        Site(6, "Malmin terveysasema", "Helsinki", H_NORTH, contact_email=mail("malmi.terveysasema")),
        Site(7, "Tapiolan toimisto", "Espoo", ESPOO, "window", contact_email=mail("tapiola")),
        Site(8, "Leppävaaran kuntosali", "Espoo", ESPOO, contact_email=mail("leppavaara.kuntosali")),
        Site(9, "Otaniemen laboratorio", "Espoo", ESPOO, "floor_care", contact_email=mail("otaniemi.labra")),
        Site(10, "Matinkylän kirjasto", "Espoo", ESPOO, contact_email=mail("matinkyla.kirjasto")),
        Site(11, "Tikkurilan logistiikkakeskus", "Vantaa", VANTAA, contact_email=mail("tikkurila.logist")),
        Site(12, "Myyrmäen kauppa", "Vantaa", VANTAA, contact_email=mail("myyrmaki.kauppa")),
        Site(13, "Aviapoliksen hotelli", "Vantaa", VANTAA, "window", contact_email=mail("aviapolis.hotelli")),
        Site(14, "Korson päiväkoti", "Vantaa", VANTAA, contact_email=mail("korso.paivakoti")),
        Site(15, "Punavuoren ravintola", "Helsinki", H_CENTER, contact_email=mail("punavuori.ravintola")),
    ]


# One weekday: (pattern number, site, cleaner, start, end).
DAY_PATTERN = [
    (1, 11, 1, "06:00", "10:00"),   # Matti, morning: nobody can cover
    (2, 1, 2, "06:00", "09:00"),
    (3, 7, 3, "07:00", "10:00"),
    (4, 3, 4, "06:30", "09:30"),
    (5, 2, 6, "07:00", "11:00"),
    (6, 8, 7, "05:30", "08:00"),    # Pekka is free from 08:00: the "move the shift" suggestion
    (7, 5, 8, "08:00", "11:00"),
    (8, 4, 9, "06:00", "08:30"),
    (9, 14, 10, "09:00", "12:00"),
    (10, 13, 1, "15:00", "18:00"),  # Matti, afternoon: good candidates
    (11, 9, 9, "14:00", "17:00"),
    (12, 10, 3, "12:00", "15:00"),  # ends exactly when Matti's starts
    (13, 6, 4, "13:00", "16:00"),
    (14, 12, 6, "12:00", "14:00"),
    (15, 15, 8, "18:00", "21:00"),
    (16, 11, 5, "10:30", "14:30"),  # Mikko: free at both of Matti's times, but near his weekly limit
    (17, 13, 5, "18:00", "21:00"),
]


def demo_days(first_monday: date) -> list[date]:
    """The weekdays with shifts: Monday to Friday of each demo week."""
    weeks = range(DEMO_WEEKS)
    return [first_monday + timedelta(weeks=w, days=d) for w in weeks for d in range(WORKDAYS_PER_WEEK)]


def shift_id(day: date, pattern_number: int) -> int:
    """E.g. Tuesday 1.12.2026, pattern 10 -> 983110."""
    return (day - ID_EPOCH).days * SHIFT_ID_DAY_FACTOR + pattern_number


def make_day_shifts(day: date) -> list[Shift]:
    def at(hhmm: str) -> datetime:
        return datetime.combine(day, time.fromisoformat(hhmm))

    return [Shift(shift_id(day, n), site, cleaner, at(s), at(e)) for n, site, cleaner, s, e in DAY_PATTERN]


def make_shifts(first_monday: date) -> list[Shift]:
    """Every demo weekday's shifts."""
    return [shift for day in demo_days(first_monday) for shift in make_day_shifts(day)]
