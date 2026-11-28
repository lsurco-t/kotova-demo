def test_today_view_lists_seeded_shifts(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Päivän siivousvuorot" in response.text
    assert "Tikkurilan logistiikkakeskus" in response.text
    assert "Matti Virtanen" in response.text


def test_static_css_is_served(client):
    assert client.get("/static/style.css").status_code == 200
