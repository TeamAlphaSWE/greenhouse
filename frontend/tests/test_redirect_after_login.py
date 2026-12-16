from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
SETTINGS = {"temperature_unit": "°C", "alerts_enabled": True,
            "email_alerts_enabled": False, "notification_email": None}
ALERT = {"id": "42", "type": "temperature", "sensor_id": "s1", "zone_id": "z1",
         "area_id": "a1", "created_at": "2026-01-01T00:00:00+00:00", "value": 99}


def response(status=200, payload=None):
    result = MagicMock()
    result.status_code = status
    result.json.return_value = payload or {}
    return result


def backend(alerts=None):
    def get(url, **kwargs):
        if url.endswith("/me"):
            return response(payload={"user": {"id": "u1", "username": "alice", "admin": False}})
        if url.endswith("/settings"):
            return response(payload={"settings": SETTINGS})
        if url.endswith("/alerts"):
            return response(payload={"alerts": alerts or []})
        if url.endswith("/zones"):
            return response(payload={"zones": []})
        return response(payload={})

    return get


def test_cold_unauthenticated_request_captures_destination():
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.query_params["alert_id"] = "99"
    with patch("streamlit.context") as context, \
            patch("auth_cookie.read_token", return_value=None):
        context.url = "http://localhost:8501/alert?alert_id=99"
        context.cookies = {}
        app.run()

    assert app.session_state["logged_in"] is False
    assert app.session_state["redirect_to"] == {"path": "alert", "query": {"alert_id": "99"}}
    assert app.text_input[0].label == "Email"
    assert not app.exception


def test_login_redirects_to_captured_destination_with_query_params():
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.session_state["logged_in"] = True
    app.session_state["token"] = "abc"
    app.session_state["redirect_to"] = {"path": "alert", "query": {"alert_id": "42"}}

    with patch("requests.get", side_effect=backend(alerts=[ALERT])):
        app.run()

    assert not app.exception
    assert "Recent Alerts" in [s.value for s in app.subheader]
    assert app.warning == []
    assert "redirect_to" not in app.session_state


def test_unknown_destination_falls_back_to_home():
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.session_state["logged_in"] = True
    app.session_state["token"] = "abc"
    app.session_state["redirect_to"] = {"path": "nonexistent-page", "query": {}}

    with patch("requests.get", side_effect=backend()):
        app.run()

    assert not app.exception
    assert "redirect_to" not in app.session_state


def test_plain_login_lands_on_home():
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.session_state["logged_in"] = True
    app.session_state["token"] = "abc"

    with patch("requests.get", side_effect=backend()):
        app.run()

    assert not app.exception
    assert "redirect_to" not in app.session_state
