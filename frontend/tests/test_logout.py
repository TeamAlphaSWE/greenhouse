from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
SETTINGS = {"temperature_unit": "°F", "alerts_enabled": True,
            "email_alerts_enabled": False, "notification_email": None}


def response(payload):
    result = MagicMock()
    result.status_code = 200
    result.json.return_value = payload
    return result


def fake_get(url, **kwargs):
    if url.endswith("/me"):
        return response({"user": {"username": "alice", "admin": True}})
    if url.endswith("/settings"):
        return response({"settings": SETTINGS})
    return response({})


def logged_in_app():
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.session_state["logged_in"] = True
    app.session_state["username"] = "alice"
    app.session_state["token"] = "abc"
    with patch("requests.get", side_effect=fake_get):
        app.run()
    return app


def test_logout_button_shown_when_logged_in():
    app = logged_in_app()
    assert app.sidebar.button(key="logout").label == "Log out"


def test_logout_button_hidden_when_logged_out():
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.run()
    assert not [b for b in app.button if b.key == "logout"]


def test_logout_clears_session_and_returns_to_login():
    app = logged_in_app()
    assert app.session_state["temperature_unit"] == "°F"
    assert app.session_state["admin"] is True

    with patch("requests.get", side_effect=fake_get):
        app.sidebar.button(key="logout").click().run()

    assert app.session_state["logged_in"] is False
    for key in ("token", "username", "settings", "temperature_unit", "admin"):
        assert key not in app.session_state

    app.run()
    assert not [b for b in app.button if b.key == "logout"]
    assert app.text_input[0].label == "Email"
