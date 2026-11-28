"""End-to-end flow through the web routes, using the seed data.

Seed: Matti (id 1) has shift 1 (06:00, no candidates) and shift 10 (15:00, Aino is best).
Pekka (id 7) is free at 08:00, Mikko (id 5) is near his weekly limit.
"""

MATTI, AINO, MIKKO, PEKKA = 1, 2, 5, 7
MORNING, AFTERNOON = 1, 10


def mark_matti_sick(client) -> None:
    response = client.post(f"/cleaners/{MATTI}/sick", follow_redirects=False)
    assert response.status_code == 303


# --- front page ---------------------------------------------------------------

def test_front_page_shows_timeline_without_drawer(client):
    page = client.get("/").text
    assert 'class="timeline"' in page
    assert "Tikkurilan logistiikkakeskus" in page
    assert '<a class="bar' not in page  # nothing to resolve yet
    assert 'class="drawer"' not in page


def test_front_page_shows_guide_and_quick_demo_button(client):
    page = client.get("/").text
    assert "Kokeile: Matti Virtanen soitti aamulla sairaaksi." in page
    assert "Merkitse Matti sairaaksi" in page
    assert "Ei muutoksia vielä." in page


def test_static_css_is_served(client):
    assert client.get("/static/style.css").status_code == 200


def test_clicking_a_cleaner_opens_drawer_with_mark_sick_button(client):
    page = client.get(f"/?cleaner={AINO}").text
    assert 'class="drawer"' in page
    assert "Merkitse Aino Korhonen sairaaksi" in page
    assert "Kampin toimistotalo" in page


def test_unknown_cleaner_in_url_shows_no_drawer(client):
    assert 'class="drawer"' not in client.get("/?cleaner=999").text


# --- marking sick ---------------------------------------------------------------

def test_marking_sick_flags_shifts_in_place_and_logs_it(client):
    mark_matti_sick(client)
    page = client.get("/").text
    matti_row = page[page.index("Matti Virtanen</strong>"):page.index("Mikko Hämäläinen</strong>")]
    assert "tl-sick" in page
    assert '<a class="bar bar-no_candidates' in matti_row     # 06:00, red
    assert '<a class="bar bar-needs_replacement' in matti_row  # 15:00, orange
    assert "2 vuoroa tarvitsee sijaisen. 1 vuorolle ei löydy sijaista." in page  # latest log line
    assert "Kokeile:" not in page


def test_after_marking_sick_guide_links_to_first_open_shift(client):
    mark_matti_sick(client)
    page = client.get("/").text
    assert 'class="drawer"' not in page
    assert f'href="/?shift={MORNING}">Ratkaise seuraava' in page


def test_marking_sick_twice_is_rejected(client):
    mark_matti_sick(client)
    response = client.post(f"/cleaners/{MATTI}/sick")
    assert response.status_code == 409
    assert "on jo merkitty sairaaksi" in response.text


def test_sick_cleaner_hours_drop_after_marking_sick(client):
    assert "29 / 37.5 h" in client.get(f"/?cleaner={MATTI}").text  # Matti: 22 + 4 + 3
    mark_matti_sick(client)
    assert "22 / 37.5 h" in client.get(f"/?cleaner={MATTI}").text


# --- selecting and resolving a shift ---------------------------------------------

def test_open_shift_drawer_recommends_aino_with_reason_tags(client):
    mark_matti_sick(client)
    page = client.get(f"/?shift={AFTERNOON}").text
    drawer = page[page.index('class="drawer"'):]  # names also appear in the timeline
    assert "Suositeltu sijainen" in drawer
    assert "Valitse Aino Korhonen" in drawer
    assert drawer.index("Aino Korhonen") < drawer.index("Pekka Heikkinen")
    assert "kohde tuttu +3" in drawer
    assert "viikkotunnit ylittyisivät" in page  # Mikko and Elina in "Pois suljetut"


def test_covered_shift_does_not_open_a_drawer(client):
    assert 'class="drawer"' not in client.get("/?shift=2").text


def test_unknown_selected_shift_falls_back_to_default_view(client):
    assert client.get("/?shift=999").status_code == 200


def test_assigning_replacement_updates_shift_and_log(client):
    mark_matti_sick(client)
    response = client.post(f"/shifts/{AFTERNOON}/assign", data={"cleaner_id": AINO}, follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/").text
    assert "Sijainen valittu" in page
    assert "Aviapoliksen hotelli 15:00–18:00: Matti Virtanen → Aino Korhonen." in page


def test_assigning_excluded_cleaner_is_rejected_on_server(client):
    mark_matti_sick(client)
    response = client.post(f"/shifts/{AFTERNOON}/assign", data={"cleaner_id": MIKKO})
    assert response.status_code == 409
    assert "Mikko Hämäläinen ei voi ottaa vuoroa: viikkotunnit ylittyisivät" in response.text


def test_assigning_shift_that_needs_no_replacement_is_rejected(client):
    response = client.post(f"/shifts/{AFTERNOON}/assign", data={"cleaner_id": AINO})
    assert response.status_code == 409
    assert "Vuoro ei tarvitse sijaista." in response.text


# --- no candidates: move or cancel -------------------------------------------------

def test_no_candidates_detail_offers_other_times_messages_and_reasons(client):
    mark_matti_sick(client)
    page = client.get(f"/?shift={MORNING}").text
    assert "Suositeltu: siirrä vuoro" in page and "klo 08:00–12:00" in page
    assert "Siirrä ja valitse Pekka Heikkinen" in page
    assert "Ehdotamme uudeksi ajaksi klo 08:00–12:00" in page
    assert "joudumme valitettavasti perumaan" in page
    assert "Pois suljetut (10)" in page


def test_rescheduling_moves_shift_to_new_time_and_cleaner(client):
    mark_matti_sick(client)
    form = {"start": "08:00", "cleaner_id": PEKKA}
    response = client.post(f"/shifts/{MORNING}/reschedule", data=form, follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/").text
    assert "08:00–12:00" in page and "Siirretty" in page
    assert "Siirretty klo 08:00–12:00, asiakkaalle ilmoitettu." in page


def test_rescheduling_to_original_time_is_rejected(client):
    mark_matti_sick(client)
    response = client.post(f"/shifts/{MORNING}/reschedule", data={"start": "06:00", "cleaner_id": PEKKA})
    assert response.status_code == 409


def test_rescheduling_with_bad_time_returns_400(client):
    mark_matti_sick(client)
    response = client.post(f"/shifts/{MORNING}/reschedule", data={"start": "kahdeksan", "cleaner_id": PEKKA})
    assert response.status_code == 400
    assert "Virheellinen kellonaika." in response.text


def test_cancelling_open_shift_marks_it_cancelled(client):
    mark_matti_sick(client)
    assert client.post(f"/shifts/{MORNING}/cancel", follow_redirects=False).status_code == 303
    page = client.get("/").text
    assert 'class="bar bar-ghost"' in page  # stays in Matti's row as a grey ghost
    assert "Tikkurilan logistiikkakeskus 06:00–10:00 peruttu, asiakkaalle ilmoitettu." in page


def test_cancelling_covered_shift_is_rejected(client):
    assert client.post(f"/shifts/{MORNING}/cancel").status_code == 409


def test_guide_reaches_step_three_when_all_shifts_are_handled(client):
    mark_matti_sick(client)
    client.post(f"/shifts/{AFTERNOON}/assign", data={"cleaner_id": AINO})
    client.post(f"/shifts/{MORNING}/cancel")
    assert "Kaikki vuorot hoidettu." in client.get("/").text


# --- errors and reset ----------------------------------------------------------------

def test_unknown_cleaner_returns_clear_404(client):
    response = client.post("/cleaners/999/sick")
    assert response.status_code == 404
    assert "Siivoojaa ei löytynyt." in response.text


def test_unknown_shift_returns_clear_404(client):
    assert client.post("/shifts/999/cancel").status_code == 404


def test_non_numeric_cleaner_id_returns_clear_400(client):
    mark_matti_sick(client)
    response = client.post(f"/shifts/{AFTERNOON}/assign", data={"cleaner_id": "abc"})
    assert response.status_code == 400
    assert "Virheellinen syöte" in response.text


def test_reset_demo_restores_seed_data(client):
    mark_matti_sick(client)
    client.post("/demo/reset")
    page = client.get("/").text
    assert '<a class="bar' not in page
    assert "Demo nollattu" in page


def test_browser_tab_title_names_the_app(client):
    assert "<title>Siivousvuorot · demo</title>" in client.get("/").text
    assert "<title>Virhe · Siivousvuorot</title>" in client.post("/cleaners/999/sick").text
