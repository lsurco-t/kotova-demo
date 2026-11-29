"""Odd input at the edge: every request must get a clear page (400/404/409), never a crash (500).

Each case is one row, so a new odd value is one more line. The fake clock is Tuesday 1.12.2026 05:30.
"""

from datetime import date

import pytest

from app import db
from app.seed import shift_id

TODAY = "2026-12-01"
MORNING = shift_id(date(2026, 12, 1), 1)  # Matti's 06:00 shift
MAX = db.MAX_INT


def mark_matti_sick(client) -> None:
    client.post("/cleaners/1/sick", data={"day": TODAY})


def version_of(client, shift: int) -> int:
    return db.load_shift(client.app.state.engine, shift).version


@pytest.mark.parametrize(
    "url, expected",
    [
        ("/?day=0001-01-01", 404),          # smallest date: no underflow in the week maths
        ("/?day=9999-12-31", 404),          # largest date: no overflow
        ("/?day=2026-02-30", 400),          # not a real date
        ("/?day=", 400),                    # empty
        ("/?day=1.12.2026", 400),           # Finnish format is not accepted in the URL
        ("/?shift=0", 400),                 # ids start from 1
        ("/?shift=-1", 400),
        (f"/?shift={MAX}", 200),            # largest allowed id: simply not found
        (f"/?shift={MAX + 1}", 400),        # one over the database limit
        ("/?shift=1.5", 400),
        ("/?cleaner=-5", 400),
        ("/?cleaner=abc", 400),
    ],
)
def test_odd_query_values(client, url: str, expected: int):
    assert client.get(url).status_code == expected


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/cleaners/0/sick", 400),
        ("/cleaners/-1/sick", 400),
        (f"/cleaners/{MAX}/sick", 404),     # largest allowed id: clear "not found"
        (f"/cleaners/{MAX + 1}/sick", 400),
        ("/cleaners/1.5/sick", 400),
    ],
)
def test_odd_cleaner_ids_in_path(client, path: str, expected: int):
    assert client.post(path, data={"day": TODAY}).status_code == expected


@pytest.mark.parametrize(
    "day, expected", [("", 400), ("tomorrow", 400), ("0001-01-01", 404), ("2026-11-30", 409)]
)
def test_odd_sick_days(client, day: str, expected: int):
    assert client.post("/cleaners/1/sick", data={"day": day}).status_code == expected


@pytest.mark.parametrize("version", ["0", "-1", str(MAX + 1), "", "1.5", "abc"])
def test_odd_versions_are_rejected_before_anything_is_read(client, version: str):
    mark_matti_sick(client)
    assert client.post(f"/shifts/{MORNING}/cancel", data={"version": version}).status_code == 400


def test_whole_number_written_as_decimal_is_read_as_that_number(client):
    # FastAPI reads "1.0" as 1 (lenient, harmless): here it is simply an outdated version.
    mark_matti_sick(client)
    assert client.post(f"/shifts/{MORNING}/cancel", data={"version": "1.0"}).status_code == 409


@pytest.mark.parametrize("version_delta", [-1, 1])
def test_version_one_off_is_an_outdated_page(client, version_delta: int):
    mark_matti_sick(client)
    version = version_of(client, MORNING) + version_delta
    assert client.post(f"/shifts/{MORNING}/cancel", data={"version": version}).status_code == 409


@pytest.mark.parametrize(
    "start, expected",
    [
        ("08:00", 303),       # a suggested time: accepted
        ("08:15", 409),       # not on the 30-minute grid
        ("06:00", 409),       # the original time is not a move
        ("04:30", 409),       # before the working day
        ("21:00", 409),       # would end after the working day
        ("24:00", 400),       # not a clock time
        ("-01:00", 400),
        ("8:00", 303),        # read leniently as 08:00 (harmless: same valid time)
        ("08:00:00", 400),
        ("", 400),
    ],
)
def test_odd_reschedule_times(client, start: str, expected: int):
    mark_matti_sick(client)
    form = {"version": version_of(client, MORNING), "start": start, "cleaner_id": 7}  # Pekka
    response = client.post(f"/shifts/{MORNING}/reschedule", data=form, follow_redirects=False)
    assert response.status_code == expected


@pytest.mark.parametrize("cleaner_id", ["0", "-3", str(MAX + 1), ""])
def test_odd_cleaner_ids_in_forms(client, cleaner_id: str):
    mark_matti_sick(client)
    form = {"version": version_of(client, MORNING), "cleaner_id": cleaner_id}
    assert client.post(f"/shifts/{MORNING}/assign", data=form).status_code == 400


def test_unknown_but_valid_cleaner_id_in_form_is_404(client):
    mark_matti_sick(client)
    form = {"version": version_of(client, MORNING), "cleaner_id": MAX}
    assert client.post(f"/shifts/{MORNING}/assign", data=form).status_code == 404
