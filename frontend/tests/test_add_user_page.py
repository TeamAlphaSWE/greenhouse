from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parent.parent / "views" / "add_user.py"
CREATED = {"id": "u1", "username": "jdoe", "admin": False}


def fake_response(status, body):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = body
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
    return response


def load(admin=True):
    app = AppTest.from_file(str(PAGE), default_timeout=10)
    app.session_state["token"] = "abc"
    app.session_state["admin"] = admin
    return app.run()


def submit(app, username="jdoe", password="Tr0wel-Sprout-42", grant_admin=False):
    app.text_input[0].input(username)
    app.text_input[1].input(password)
    app.checkbox[0].set_value(grant_admin)
    [b for b in app.button if b.label == "Create User"][0].click().run()


def markdown_text(app):
    return " ".join(m.value for m in app.markdown)


def test_non_admin_sees_error_and_no_form():
    app = load(admin=False)

    assert not app.exception
    assert app.error[0].value == "Only admins can add users."
    assert len(app.text_input) == 0
    assert not [b for b in app.button if b.label == "Create User"]


def test_page_has_back_to_settings_button():
    app = load()

    assert [b for b in app.button if "Back to Settings" in b.label]


def test_successful_create_posts_and_shows_password_once():
    app = load()
    with patch("requests.post", return_value=fake_response(201, {"user": CREATED})) as post:
        submit(app, grant_admin=True)

    assert post.call_args.kwargs["json"] == {
        "username": "jdoe", "password": "Tr0wel-Sprout-42", "admin": True,
    }
    assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer abc"}
    assert "User jdoe created." in markdown_text(app)
    assert app.code[0].value == "Tr0wel-Sprout-42"
    assert not app.error

    app.run()
    assert len(app.code) == 0


def test_duplicate_username_shows_backend_error():
    app = load()
    with patch("requests.post", return_value=fake_response(409, {"error": "Username already exists"})):
        submit(app)

    assert app.error[0].value == "Username already exists"
    assert len(app.code) == 0


def test_backend_403_shows_admin_error():
    app = load()
    with patch("requests.post", return_value=fake_response(403, {"error": "Admin access required"})):
        submit(app)

    assert app.error[0].value == "Only admins can add users."


def test_missing_fields_do_not_call_backend():
    app = load()
    with patch("requests.post") as post:
        submit(app, username="   ", password="")

    post.assert_not_called()
    assert app.error[0].value == "Enter a username and a temporary password."


def test_server_unreachable_shows_error():
    app = load()
    with patch("requests.post", side_effect=requests.ConnectionError()):
        submit(app)

    assert app.error[0].value == "Couldn't reach the server. Please try again."
