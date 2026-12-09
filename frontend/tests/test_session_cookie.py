from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
SETTINGS = {"temperature_unit": "°C", "alerts_enabled": True,
            "email_alerts_enabled": False, "notification_email": None}


def response(status=200, payload=None):
    result = MagicMock()
    result.status_code = status
    result.json.return_value = payload or {}
    if status >= 400:
        result.raise_for_status.side_effect = requests.HTTPError(response=result)
    return result


def backend(me):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs.get("headers")))
        if url.endswith("/me"):
            if isinstance(me, Exception):
                raise me
            return me
        if url.endswith("/settings"):
            return response(payload={"settings": SETTINGS})
        return response(payload={})

    return get, calls


def run_app(cookie, me=None, session=None):
    get, calls = backend(me)
    app = AppTest.from_file(str(APP), default_timeout=10)
    for key, value in (session or {}).items():
        app.session_state[key] = value
    with patch("auth_cookie.read_token", return_value=cookie), \
            patch("auth_cookie.save_token") as save, \
            patch("auth_cookie.clear_token") as clear, \
            patch("requests.get", side_effect=get):
        app.run()
    return app, calls, save, clear


def me_calls(calls):
    return [c for c in calls if c[0].endswith("/api/v1/me")]


def test_valid_cookie_restores_session():
    me = response(payload={"user": {"id": "u1", "username": "alice", "admin": True}})

    app, calls, save, clear = run_app("abc", me)

    assert app.session_state["logged_in"] is True
    assert app.session_state["token"] == "abc"
    assert app.session_state["username"] == "alice"
    assert app.session_state["admin"] is True
    assert me_calls(calls)[0][1] == {"Authorization": "Bearer abc"}
    assert app.sidebar.button(key="logout").label == "Log out"
    save.assert_not_called()
    clear.assert_not_called()


def test_expired_cookie_is_cleared_and_shows_login():
    app, _, save, clear = run_app("old", response(status=401))

    assert app.session_state["logged_in"] is False
    assert "token" not in app.session_state
    clear.assert_called_once()
    save.assert_not_called()
    assert app.text_input[0].label == "Email"
    assert not app.exception


def test_no_cookie_shows_login_without_calling_backend():
    app, calls, _, clear = run_app(None)

    assert me_calls(calls) == []
    assert app.session_state["logged_in"] is False
    assert app.text_input[0].label == "Email"
    clear.assert_not_called()


def test_backend_unreachable_shows_login_and_keeps_cookie():
    app, _, _, clear = run_app("abc", requests.ConnectionError())

    assert app.session_state["logged_in"] is False
    assert "token" not in app.session_state
    clear.assert_not_called()
    assert not app.exception


def test_login_saves_token_cookie_once():
    get, _ = backend(response(payload={"user": {"id": "u1", "username": "alice", "admin": False}}))
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.session_state["logged_in"] = True
    app.session_state["token"] = "abc"
    with patch("auth_cookie.read_token", return_value=None), \
            patch("auth_cookie.save_token") as save, \
            patch("requests.get", side_effect=get):
        app.run()
        app.run()

    save.assert_called_once_with("abc")


def test_logout_clears_cookie_and_does_not_restore_it():
    me = response(payload={"user": {"id": "u1", "username": "alice", "admin": False}})
    get, calls = backend(me)
    app = AppTest.from_file(str(APP), default_timeout=10)
    with patch("auth_cookie.read_token", return_value="abc"), \
            patch("auth_cookie.save_token"), \
            patch("auth_cookie.clear_token") as clear, \
            patch("requests.get", side_effect=get):
        app.run()
        assert app.session_state["logged_in"] is True
        app.sidebar.button(key="logout").click().run()

    clear.assert_called_once()
    assert app.session_state["logged_in"] is False
    assert "token" not in app.session_state
    assert len(me_calls(calls)) == 1


def written_cookie(url):
    import auth_cookie

    with patch("auth_cookie.st.context") as context, patch("auth_cookie.components.html") as html:
        context.url = url
        auth_cookie.save_token("abc")
    return html.call_args.args[0]


def test_cookie_is_secure_over_https():
    assert "; Secure" in written_cookie("https://greenhouse.kentcs.org/")


def test_cookie_is_not_secure_over_http():
    script = written_cookie("http://localhost:8501/")
    assert "greenhouse_token=abc" in script
    assert "Secure" not in script
