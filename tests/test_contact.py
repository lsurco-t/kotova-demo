from app.contact import EMAIL, SMS, email_draft, mailto_link, sms_draft, sms_link


def test_sms_link_has_no_number_and_encodes_the_text():
    link = sms_link("Hei Aino,\nvoisitko ottaa vuoron klo 15:00–18:00?")
    assert link.startswith("sms:?&body=")
    assert "%0A" in link and " " not in link  # newline and spaces are encoded
    assert "%E2%80%93" in link  # the en dash survives as UTF-8


def test_mailto_link_has_address_subject_and_body():
    link = mailto_link("kamppi@example.com", "Siivous peruttu", "Hei & kiitos")
    assert link == "mailto:kamppi@example.com?subject=Siivous%20peruttu&body=Hei%20%26%20kiitos"


def test_body_is_the_last_link_parameter_so_edited_text_can_replace_it():
    # base.html swaps everything after "body=" for the text the supervisor edited.
    assert email_draft("a@example.com", "S", "x").link.endswith("body=x")
    assert sms_draft("Aino Korhonen", "x").link.endswith("body=x")


def test_sms_draft_names_the_cleaner():
    draft = sms_draft("Aino Korhonen", "Hei")
    assert draft.channel == SMS
    assert draft.label == "Tekstiviesti: Aino Korhonen"
    assert draft.link_label == "Avaa tekstiviesti"


def test_email_draft_shows_the_client_address():
    draft = email_draft("kamppi@example.com", "Aihe", "Hei")
    assert draft.channel == EMAIL
    assert draft.label == "Sähköposti asiakkaalle: kamppi@example.com"


def test_email_draft_without_address_still_works():
    draft = email_draft("", "Aihe", "Hei")
    assert draft.label == "Sähköposti asiakkaalle"
    assert draft.link.startswith("mailto:?subject=")
