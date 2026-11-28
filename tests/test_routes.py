"""End-to-end flow through the web routes, using the seed data.

Seed: Matti (id 1) has shift 1 (06:00, no candidates) and shift 10 (15:00, Aino is best).
"""

MATTI, AINO = 1, 2


def mark_matti_sick(client) -> None:
    response = client.post(f"/cleaners/{MATTI}/sick", follow_redirects=False)
    assert response.status_code == 303


def test_today_view_lists_seeded_shifts(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Päivän siivousvuorot" in response.text
    assert "Tikkurilan logistiikkakeskus" in response.text
    assert "Sijaista tarvitaan" not in response.text


def test_static_css_is_served(client):
    assert client.get("/static/style.css").status_code == 200


def test_marking_sick_lists_affected_shifts_and_logs_it(client):
    mark_matti_sick(client)
    page = client.get("/").text
    assert "Sijaista tarvitaan" in page
    assert 'class="row-no_candidates"' in page       # 06:00 flagged red
    assert 'class="row-needs_replacement"' in page   # 15:00 waiting for a pick
    assert "2 vuoroa tarvitsee sijaisen. 1 vuorolle ei löydy sijaista." in page


def test_no_candidates_partial_shows_red_message_and_reasons(client):
    mark_matti_sick(client)
    html = client.get("/shifts/1/candidates").text
    assert "Ei sopivia sijaisia" in html
    assert "Valitse" not in html
    assert "Pois suljetut (10)" in html


def test_assigning_excluded_cleaner_is_rejected_on_server(client):
    mark_matti_sick(client)
    response = client.post("/shifts/10/assign", data={"cleaner_id": 5})  # Mikko, over weekly hours
    assert response.status_code == 409
    assert "Mikko Hämäläinen ei voi ottaa vuoroa: viikkotunnit ylittyisivät" in response.text


def test_sick_cleaner_hours_drop_after_marking_sick(client):
    assert "Vantaa · 29 / 37.5 h" in client.get("/").text  # Matti: 22 + 4 + 3
    mark_matti_sick(client)
    assert "Vantaa · 22 / 37.5 h" in client.get("/").text


def test_marking_sick_twice_is_rejected(client):
    mark_matti_sick(client)
    response = client.post(f"/cleaners/{MATTI}/sick")
    assert response.status_code == 409
    assert "on jo merkitty sairaaksi" in response.text


def test_candidates_partial_ranks_aino_first(client):
    mark_matti_sick(client)
    html = client.get("/shifts/10/candidates").text
    assert html.index("Aino Korhonen") < html.index("Pekka Heikkinen")
    assert "Paras ehdotus" in html
    assert "viikkotunnit ylittyisivät" in html


def test_assigning_replacement_updates_shift_and_log(client):
    mark_matti_sick(client)
    response = client.post("/shifts/10/assign", data={"cleaner_id": AINO}, follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/").text
    assert "Sijainen valittu" in page
    assert "Aviapoliksen hotelli 15:00–18:00: Matti Virtanen → Aino Korhonen." in page


def test_assigning_shift_that_needs_no_replacement_is_rejected(client):
    response = client.post("/shifts/10/assign", data={"cleaner_id": AINO})
    assert response.status_code == 409
    assert "Vuoro ei tarvitse sijaista." in response.text


def test_unknown_cleaner_returns_clear_404(client):
    response = client.post("/cleaners/999/sick")
    assert response.status_code == 404
    assert "Siivoojaa ei löytynyt." in response.text


def test_unknown_shift_returns_clear_404(client):
    assert client.get("/shifts/999/candidates").status_code == 404


def test_non_numeric_cleaner_id_returns_clear_400(client):
    mark_matti_sick(client)
    response = client.post("/shifts/10/assign", data={"cleaner_id": "abc"})
    assert response.status_code == 400
    assert "Virheellinen syöte" in response.text


def test_reset_demo_restores_seed_data(client):
    mark_matti_sick(client)
    client.post("/demo/reset")
    page = client.get("/").text
    assert "Sijaista tarvitaan" not in page
    assert "Demo nollattu" in page


# --- UI help ------------------------------------------------------------------

def test_front_page_shows_demo_hint_steps_and_scoring_help(client):
    page = client.get("/").text
    assert "Kokeile:" in page and "Merkitse Matti sairaaksi" in page
    assert "Valitse sijainen, siirrä tai peru vuoro" in page
    assert "Miten sijaiset valitaan?" in page


def test_demo_hint_disappears_after_marking_sick_and_sick_tag_shows(client):
    mark_matti_sick(client)
    page = client.get("/").text
    assert "Kokeile:" not in page
    assert "(sairas)" in page


# --- no candidates: move or cancel -------------------------------------------------

def test_no_candidates_partial_offers_other_times_and_messages(client):
    mark_matti_sick(client)
    html = client.get("/shifts/1/candidates").text
    assert "klo 08:00–12:00" in html and "Pekka Heikkinen" in html
    assert "Siirrä ja valitse" in html
    assert "Ehdotamme uudeksi ajaksi klo 08:00–12:00" in html
    assert "joudumme valitettavasti perumaan" in html


def test_rescheduling_moves_shift_to_new_time_and_cleaner(client):
    mark_matti_sick(client)
    pekka = 7
    form = {"start": "08:00", "cleaner_id": pekka}
    response = client.post("/shifts/1/reschedule", data=form, follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/").text
    assert "08:00–12:00" in page and "Siirretty" in page
    assert "Siirretty klo 08:00–12:00, asiakkaalle ilmoitettu." in page


def test_rescheduling_to_a_time_when_cleaner_is_busy_is_rejected(client):
    mark_matti_sick(client)
    response = client.post("/shifts/1/reschedule", data={"start": "06:00", "cleaner_id": 7})
    assert response.status_code == 409  # 06:00 is the original time and not a suggestion


def test_rescheduling_with_bad_time_returns_400(client):
    mark_matti_sick(client)
    response = client.post("/shifts/1/reschedule", data={"start": "kahdeksan", "cleaner_id": 7})
    assert response.status_code == 400
    assert "Virheellinen kellonaika." in response.text


def test_cancelling_open_shift_marks_it_cancelled(client):
    mark_matti_sick(client)
    assert client.post("/shifts/1/cancel", follow_redirects=False).status_code == 303
    page = client.get("/").text
    assert "Peruttu" in page
    assert "Tikkurilan logistiikkakeskus 06:00–10:00 peruttu, asiakkaalle ilmoitettu." in page


def test_cancelling_covered_shift_is_rejected(client):
    assert client.post("/shifts/1/cancel").status_code == 409
