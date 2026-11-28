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
