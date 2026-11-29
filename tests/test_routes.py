"""End-to-end flow through the web routes, using the seed data.

The clock is Tuesday 1.12.2026 05:30 (see conftest). Seed shift ids come from the date and the
pattern number: that Tuesday, Matti has pattern 1 (06:00, no candidates) and 10 (15:00, Aino is best).
Pekka (id 7) is free at 08:00, Mikko (id 5) is near his weekly limit.
"""

from datetime import date, datetime

from app import db
from app.seed import shift_id

MATTI, AINO, MIKKO, PEKKA = 1, 2, 5, 7
MORNING, AFTERNOON = shift_id(date(2026, 12, 1), 1), shift_id(date(2026, 12, 1), 10)
TODAY = "2026-12-01"


def shift_action(client, shift_id: int, action: str, data: dict | None = None, **kwargs):
    """POST a shift form the way the page does: with the shift's current version."""
    version = db.load_shift(client.app.state.engine, shift_id).version
    return client.post(f"/shifts/{shift_id}/{action}", data={"version": version, **(data or {})}, **kwargs)


def mark_matti_sick(client) -> None:
    response = client.post(f"/cleaners/{MATTI}/sick", data={"day": TODAY}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == f"/?day={TODAY}"


# --- front page ---------------------------------------------------------------

def test_front_page_shows_timeline_without_drawer(client):
    page = client.get("/").text
    assert 'class="timeline"' in page
    assert "Tikkurilan logistiikkakeskus" in page
    assert '<a class="bar' not in page  # nothing to resolve yet
    assert 'class="drawer"' not in page


def test_timeline_bars_show_time_and_area_under_the_site(client):
    page = client.get("/").text
    assert '<span class="bar-site">Tikkurilan logistiikkakeskus</span>' in page
    assert '<span class="bar-meta">06:00–10:00 · Vantaa</span>' in page


def test_front_page_shows_guide_and_quick_demo_button(client):
    page = client.get("/").text
    assert "Kokeile: Matti Virtanen ilmoitti olevansa sairaana tänään." in page
    assert "Merkitse Matti sairaaksi (ti 1.12.)" in page
    assert f'name="day" value="{TODAY}"' in page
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
    assert f'href="/?day={TODAY}&shift={MORNING}">Ratkaise seuraava' in page


def test_after_marking_sick_guide_turns_into_red_alert_naming_the_sick_cleaner(client):
    assert "guide-alert" not in client.get("/").text
    mark_matti_sick(client)
    page = client.get("/").text
    assert "guide-alert" in page
    assert "Poikkeustilanne: 2 vuoroa vaatii toimia." in page
    assert "Matti Virtanen on sairaana." in page


def test_timeline_shows_now_line_at_demo_clock(client):
    page = client.get("/").text
    assert 'class="tl-now"' in page
    assert '<span class="tl-now-label" style="left: 2.94%">05:30</span>' in page  # 0.5 h of 17 h


def test_marking_sick_twice_is_rejected(client):
    mark_matti_sick(client)
    response = client.post(f"/cleaners/{MATTI}/sick", data={"day": TODAY})
    assert response.status_code == 409
    assert "on jo merkitty sairaaksi" in response.text


def test_sick_cleaner_hours_drop_after_marking_sick(client):
    assert "35 / 37.5 h" in client.get(f"/?cleaner={MATTI}").text  # Matti: 5 days × 7 h
    mark_matti_sick(client)
    assert "28 / 37.5 h" in client.get(f"/?cleaner={MATTI}").text  # Tuesday's 7 h are open now


# --- selecting and resolving a shift ---------------------------------------------

def test_open_shift_drawer_recommends_aino_with_reason_tags(client):
    mark_matti_sick(client)
    page = client.get(f"/?shift={AFTERNOON}").text
    drawer = page[page.index('class="drawer"'):]  # names also appear in the timeline
    assert "Suositeltu sijainen" in drawer
    assert "Tarjoa vuoro: Aino Korhonen" in drawer
    assert drawer.index("Aino Korhonen") < drawer.index("Pekka Heikkinen")
    assert "kohde tuttu +3" in drawer
    assert "viikkotunnit ylittyisivät" in page  # Mikko and Elina in "Pois suljetut"


def test_covered_shift_does_not_open_a_drawer(client):
    assert 'class="drawer"' not in client.get("/?shift=2").text


def test_unknown_selected_shift_falls_back_to_default_view(client):
    assert client.get("/?shift=999").status_code == 200


def test_offering_a_shift_waits_for_the_cleaner(client):
    mark_matti_sick(client)
    response = shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == f"/?day={TODAY}&shift={AFTERNOON}"  # drawer stays open
    page = client.get(response.headers["location"]).text
    assert "Odottaa siivoojaa" in page
    assert "voisitko ottaa vuoron ti 1.12.: Aviapoliksen hotelli" in page  # message to Aino
    assert "Tekstiviesti: Aino Korhonen" in page and 'href="sms:?&amp;body=Hei%20Aino' in page
    assert "Aviapoliksen hotelli ti 1.12. 15:00–18:00: tarjottu – Aino Korhonen." in page


def test_cleaner_yes_confirms_replacement(client):
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    assert shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "yes"}).status_code == 200
    page = client.get("/").text
    log_line = "Aviapoliksen hotelli ti 1.12. 15:00–18:00: Aino Korhonen hyväksyi. "
    log_line += "Matti Virtanen → Aino Korhonen."
    assert log_line in page


def test_cleaner_no_reopens_shift_and_excludes_them(client):
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "no"})
    drawer = client.get(f"/?shift={AFTERNOON}").text
    assert "Aino Korhonen kieltäytyi. Vuoro on taas avoin." in drawer
    assert "kieltäytyi tästä vuorosta" in drawer  # Aino is now in "Pois suljetut"
    assert "Tarjoa vuoro: Pekka Heikkinen" in drawer  # next best after Aino


def test_invalid_answer_returns_clear_400(client):
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    response = shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "maybe"})
    assert response.status_code == 400


def test_answer_for_shift_not_waiting_is_rejected(client):
    response = shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "yes"})
    assert response.status_code == 409
    assert "Vuoro ei odota tätä vastausta." in response.text


def test_assigning_excluded_cleaner_is_rejected_on_server(client):
    mark_matti_sick(client)
    response = shift_action(client, AFTERNOON, "assign", {"cleaner_id": MIKKO})
    assert response.status_code == 409
    assert "Mikko Hämäläinen ei voi ottaa vuoroa: viikkotunnit ylittyisivät" in response.text


def test_assigning_shift_that_needs_no_replacement_is_rejected(client):
    response = shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    assert response.status_code == 409
    assert "Vuoro ei tarvitse sijaista." in response.text


# --- no candidates: move or cancel -------------------------------------------------

def test_no_candidates_detail_offers_other_times_messages_and_reasons(client):
    mark_matti_sick(client)
    page = client.get(f"/?shift={MORNING}").text
    assert "Suositeltu: siirrä vuoro" in page and "klo 08:00–12:00" in page
    assert "Tarjoa siirto: Pekka Heikkinen" in page
    assert "joudumme valitettavasti perumaan" in page
    assert "Sähköposti asiakkaalle: tikkurila.logist@example.com" in page
    assert "Pois suljetut (10)" in page


def offer_move_to_pekka_and_accept(client) -> None:
    mark_matti_sick(client)
    form = {"start": "08:00", "cleaner_id": PEKKA}
    assert shift_action(client, MORNING, "reschedule", form, follow_redirects=False).status_code == 303
    shift_action(client, MORNING, "cleaner-answer", {"answer": "yes"})


def test_moved_shift_waits_for_the_client_after_the_cleaner_says_yes(client):
    offer_move_to_pekka_and_accept(client)
    drawer = client.get(f"/?shift={MORNING}").text
    assert "Odottaa asiakasta" in drawer
    assert "Ehdotamme uudeksi ajaksi klo 08:00–12:00" in drawer  # message to the client
    assert 'href="mailto:tikkurila.logist@example.com?subject=' in drawer


def test_client_accepts_moved_shift(client):
    offer_move_to_pekka_and_accept(client)
    shift_action(client, MORNING, "client-answer", {"answer": "accept"})
    page = client.get("/").text
    assert "Tikkurilan logistiikkakeskus ti 1.12.: asiakas hyväksyi uuden ajan klo 08:00–12:00." in page
    assert "bar-rescheduled" in page


def test_client_does_not_want_the_service_cancels_shift(client):
    offer_move_to_pekka_and_accept(client)
    shift_action(client, MORNING, "client-answer", {"answer": "cancel"})
    page = client.get("/").text
    assert "asiakas ei halua uutta aikaa, vuoro peruttu." in page
    assert "12.5 / 20 h" in page  # Pekka's reserved hours are freed again


def test_client_wants_original_time_reopens_shift(client):
    offer_move_to_pekka_and_accept(client)
    shift_action(client, MORNING, "client-answer", {"answer": "restore"})
    page = client.get(f"/?shift={MORNING}").text
    assert "Vuoro palautettu klo 06:00–10:00." in page
    assert "Kukaan ei voi ottaa vuoroa klo 06:00–10:00." in page  # open again at the original time


def test_rescheduling_to_original_time_is_rejected(client):
    mark_matti_sick(client)
    response = shift_action(client, MORNING, "reschedule", {"start": "06:00", "cleaner_id": PEKKA})
    assert response.status_code == 409


def test_rescheduling_with_bad_time_returns_400(client):
    mark_matti_sick(client)
    response = shift_action(client, MORNING, "reschedule", {"start": "kahdeksan", "cleaner_id": PEKKA})
    assert response.status_code == 400
    assert "Virheellinen kellonaika." in response.text


def test_cancelling_open_shift_marks_it_cancelled(client):
    mark_matti_sick(client)
    assert shift_action(client, MORNING, "cancel", follow_redirects=False).status_code == 303
    page = client.get("/").text
    assert 'class="bar bar-ghost"' in page  # stays in Matti's row as a grey ghost
    assert "Tikkurilan logistiikkakeskus ti 1.12. 06:00–10:00 peruttu, asiakkaalle ilmoitettu." in page


def test_cancelling_covered_shift_is_rejected(client):
    assert shift_action(client, MORNING, "cancel").status_code == 409


def test_guide_reaches_step_three_when_all_shifts_are_handled(client):
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "yes"})
    shift_action(client, MORNING, "cancel")
    assert "Kaikki vuorot hoidettu." in client.get("/").text


# --- errors and reset ----------------------------------------------------------------

def test_unknown_cleaner_returns_clear_404(client):
    response = client.post("/cleaners/999/sick", data={"day": TODAY})
    assert response.status_code == 404
    assert "Siivoojaa ei löytynyt." in response.text


def test_unknown_shift_returns_clear_404(client):
    assert client.post("/shifts/999/cancel", data={"version": 1}).status_code == 404


def test_non_numeric_cleaner_id_returns_clear_400(client):
    mark_matti_sick(client)
    response = shift_action(client, AFTERNOON, "assign", {"cleaner_id": "abc"})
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


# --- outdated pages -------------------------------------------------------------

def test_drawer_forms_send_the_current_shift_version(client):
    mark_matti_sick(client)
    version = db.load_shift(client.app.state.engine, AFTERNOON).version
    page = client.get(f"/?shift={AFTERNOON}").text
    assert f'name="version" value="{version}"' in page


def test_shift_form_without_version_is_rejected(client):
    mark_matti_sick(client)
    response = client.post(f"/shifts/{AFTERNOON}/assign", data={"cleaner_id": AINO})
    assert response.status_code == 400


def test_answer_from_outdated_page_is_not_given_to_the_next_offer(client):
    # Tab 1 shows Aino's offer. Meanwhile, in tab 2, Aino says no and the shift goes to Hanna.
    # Tab 1's "Aino hyväksyi" must not be saved as Hanna's yes.
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    old_version = db.load_shift(client.app.state.engine, AFTERNOON).version
    shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "no"})
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": 8})  # Hanna
    response = client.post(
        f"/shifts/{AFTERNOON}/cleaner-answer", data={"version": old_version, "answer": "yes"}
    )
    assert response.status_code == 409
    assert "Vuoroa on muutettu" in response.text
    assert f'href="/?day={TODAY}&amp;shift={AFTERNOON}"' in response.text  # back to the shift
    assert "Odottaa siivoojaa" in client.get(f"/?shift={AFTERNOON}").text  # still waiting for Hanna


def test_double_submit_of_the_same_offer_is_rejected(client):
    mark_matti_sick(client)
    version = db.load_shift(client.app.state.engine, AFTERNOON).version
    form = {"version": version, "cleaner_id": AINO}
    assert client.post(f"/shifts/{AFTERNOON}/assign", data=form, follow_redirects=False).status_code == 303
    assert client.post(f"/shifts/{AFTERNOON}/assign", data=form).status_code == 409


def test_save_is_rejected_if_someone_saves_while_the_action_is_deciding(client, monkeypatch):
    # Two supervisors offer two overlapping shifts to the same cleaner at the same moment:
    # both checks pass on the same data. Simulated by saving another change in the middle.
    from app.models import Plan

    engine = client.app.state.engine
    mark_matti_sick(client)
    real_load = db.load_shifts_for_week

    def load_then_someone_else_saves(engine_, day):
        shifts = real_load(engine_, day)
        db.save_plan(engine_, Plan(statuses={}, message="toinen esihenkilö"), shifts[0].start,
                     db.load_revision(engine_))
        return shifts

    monkeypatch.setattr(db, "load_shifts_for_week", load_then_someone_else_saves)
    response = shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    monkeypatch.undo()
    assert response.status_code == 409
    assert "Joku muu tallensi muutoksen samalla hetkellä" in response.text
    assert db.load_shift(engine, AFTERNOON).cleaner_id == MATTI  # the offer was not saved


# --- week view and the real clock ---------------------------------------------------

def test_week_tabs_mark_today_and_link_to_next_week(client):
    page = client.get("/").text
    assert 'href="/?day=2026-12-02"' in page and "ke 2.12." in page
    assert '<span class="day-tab-today">tänään</span>' in page
    assert 'href="/?day=2026-12-07" title="Seuraava viikko"' in page


def test_other_day_shows_its_own_shifts(client):
    page = client.get("/?day=2026-12-03").text
    assert "Torstai 3.12.2026" in page
    assert "Tikkurilan logistiikkakeskus" in page


def test_weekend_day_shows_empty_message(client):
    assert '<span class="muted small">· ei vuoroja</span>' in client.get("/?day=2026-12-05").text


def test_invalid_day_in_url_returns_clear_400(client):
    response = client.get("/?day=huomenna")
    assert response.status_code == 400
    assert "Virheellinen syöte" in response.text


def test_sickness_on_another_day_leaves_today_untouched(client):
    response = client.post(f"/cleaners/{MATTI}/sick", data={"day": "2026-12-02"}, follow_redirects=False)
    assert response.headers["location"] == "/?day=2026-12-02"
    assert '<a class="bar bar-no_candidates' in client.get("/?day=2026-12-02").text
    assert '<a class="bar bar-no_candidates' not in client.get(f"/?day={TODAY}").text


def test_past_day_is_read_only(client):
    page = client.get("/?day=2026-11-30").text
    assert "Mennyt päivä: vuoroja ei voi enää muuttaa." in page
    assert '<span class="bar bar-done"' in page  # the legend also names the class
    assert 'action="/cleaners/' not in client.get("/?day=2026-11-30&cleaner=1").text  # no sick button
    response = client.post(f"/cleaners/{MATTI}/sick", data={"day": "2026-11-30"})
    assert response.status_code == 409
    assert "Mennyttä päivää ei voi muuttaa." in response.text


def test_open_shift_that_started_can_still_be_moved_or_cancelled(client, fake_clock):
    mark_matti_sick(client)
    fake_clock.now = datetime(2026, 12, 1, 6, 15)  # Matti's open 06:00 shift has started
    page = client.get("/").text
    assert '<span class="bar bar-in_progress"' in page  # worked shifts, e.g. Aino's 06:00–09:00
    assert f'href="/?day={TODAY}&shift={MORNING}"' in page  # still needs a decision
    drawer = client.get(f"/?day={TODAY}&shift={MORNING}").text
    assert "Vuoro alkoi klo 06:00 ilman tekijää" in drawer and "Tarjoa siirto" in drawer
    response = shift_action(client, MORNING, "assign", {"cleaner_id": PEKKA})
    assert response.status_code == 409
    assert "Vuoro on jo alkanut: siirrä se myöhemmäksi tai peru se." in response.text
    assert shift_action(client, MORNING, "cancel", follow_redirects=False).status_code == 303


def test_open_shift_is_locked_once_its_time_is_over(client, fake_clock):
    mark_matti_sick(client)
    fake_clock.now = datetime(2026, 12, 1, 10, 30)  # Matti's 06:00–10:00 is over
    assert '<span class="bar bar-missed"' in client.get("/").text
    response = shift_action(client, MORNING, "cancel")
    assert response.status_code == 409
    assert "Vuoron aika on jo ohi" in response.text


def test_offer_without_answer_is_flagged_overdue_and_can_still_be_answered(client, fake_clock):
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    fake_clock.now = datetime(2026, 12, 1, 15, 20)  # 15:00 shift, no answer after 15 min
    page = client.get(f"/?day={TODAY}&shift={AFTERNOON}").text
    assert '<a class="bar bar-overdue' in page
    assert "Vastaus puuttuu – vuoro alkoi klo 15:00." in page
    assert shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "yes"}).status_code == 200


def test_moved_offer_has_a_ready_not_needed_message(client):
    offer_move_to_pekka_and_accept(client)
    drawer = client.get(f"/?day={TODAY}&shift={MORNING}").text
    assert "vuoroa ei tarvita" in drawer  # ready SMS for Pekka if the client says no
    assert "(Tikkurilan logistiikkakeskus ti 1.12. klo 08:00–12:00)" in drawer


def test_demo_hint_offers_tomorrow_once_todays_shifts_have_started(client, fake_clock):
    fake_clock.now = datetime(2026, 12, 1, 12, 0)
    page = client.get("/").text
    assert "Kokeile: Matti Virtanen ilmoitti olevansa sairaana huomenna." in page
    assert 'name="day" value="2026-12-02"' in page


def test_new_week_reloads_the_demo_data(client, fake_clock):
    mark_matti_sick(client)
    fake_clock.now = datetime(2026, 12, 14, 7, 0)  # Monday two weeks later
    page = client.get("/").text
    assert "Uusi viikko alkoi: demon vuorot ladattu uudelleen." in page
    assert "Maanantai 14.12.2026" in page and "Tikkurilan logistiikkakeskus" in page



# --- edge cases ---------------------------------------------------------------------

def test_day_outside_the_demo_data_gives_clear_404(client):
    for day in ("2026-11-29", "2026-12-14", "9999-12-31"):  # before, after, and far off
        response = client.get(f"/?day={day}")
        assert response.status_code == 404
        assert "Demossa on vuorot vain päiville ma 30.11.–su 13.12." in response.text
    assert client.post(f"/cleaners/{MATTI}/sick", data={"day": "9999-12-31"}).status_code == 404


def test_action_after_a_new_week_started_runs_on_the_new_data(client, fake_clock):
    fake_clock.now = datetime(2026, 12, 7, 5, 0)  # Monday: nobody has opened the page yet
    response = client.post(f"/cleaners/{MATTI}/sick", data={"day": "2026-12-07"})
    assert response.status_code == 200
    page = client.get("/").text
    assert "Uusi viikko alkoi" in page and "Matti Virtanen merkitty sairaaksi ma 7.12." in page


def test_form_from_last_weeks_page_finds_no_shift(client, fake_clock):
    mark_matti_sick(client)
    fake_clock.now = datetime(2026, 12, 7, 5, 0)
    client.get("/")  # the new week starts; last week's shifts are gone
    response = shift_action_with_version(client, AFTERNOON, "cancel", version=2)
    assert response.status_code == 404


def shift_action_with_version(client, shift_id: int, action: str, version: int):
    """POST from an old page: the version it showed, whatever the database has now."""
    return client.post(f"/shifts/{shift_id}/{action}", data={"version": version})


def test_sick_replacement_gives_the_offered_shift_back(client):
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    client.post(f"/cleaners/{AINO}/sick", data={"day": TODAY})
    shift = db.load_shift(client.app.state.engine, AFTERNOON)
    assert (shift.cleaner_id, shift.status) == (MATTI, "needs_replacement")


def test_original_time_cannot_be_restored_after_it_passed(client, fake_clock):
    offer_move_to_pekka_and_accept(client)  # 06:00 moved to 08:00, Pekka said yes
    fake_clock.now = datetime(2026, 12, 1, 6, 30)
    drawer = client.get(f"/?day={TODAY}&shift={MORNING}").text
    assert "Asiakas haluaa alkuperäisen ajan" not in drawer
    response = shift_action(client, MORNING, "client-answer", {"answer": "restore"})
    assert response.status_code == 409
    assert "Alkuperäinen aika on jo mennyt" in response.text


def test_log_shows_the_day_for_entries_from_earlier_days(client, fake_clock):
    mark_matti_sick(client)
    fake_clock.now = datetime(2026, 12, 2, 9, 0)
    assert '<span class="log-time">ti 1.12. ' in client.get("/").text



def test_id_too_big_for_the_database_gives_400_not_a_crash(client):
    huge = 10**20
    assert client.post(f"/cleaners/{huge}/sick", data={"day": TODAY}).status_code == 400
    assert client.post(f"/shifts/{huge}/cancel", data={"version": 1}).status_code == 400
    assert client.post(f"/shifts/{MORNING}/cancel", data={"version": huge}).status_code == 400
    assert client.get(f"/?shift={huge}").status_code == 400


def test_sick_replacement_cannot_confirm_an_overdue_offer(client, fake_clock):
    mark_matti_sick(client)
    shift_action(client, AFTERNOON, "assign", {"cleaner_id": AINO})
    fake_clock.now = datetime(2026, 12, 1, 15, 20)  # offer overdue, Aino calls in sick
    client.post(f"/cleaners/{AINO}/sick", data={"day": TODAY})
    shift = db.load_shift(client.app.state.engine, AFTERNOON)
    assert (shift.cleaner_id, shift.status) == (MATTI, "needs_replacement")  # back to open, not Aino's
    assert shift_action(client, AFTERNOON, "cleaner-answer", {"answer": "yes"}).status_code == 409
