from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parent.parent / "views" / "report.py"

ZONES = [{"id": "z1", "name": "North Bench", "status": "active"}]
SENSORS = [{"id": "s1", "name": "Sensor 1", "hardware_id": "h1", "status": "active"}]


def fake_response(body, status=200):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = body
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
    return response


def fake_get(url, **kwargs):
    if url.endswith("/zones"):
        return fake_response({"zones": ZONES})
    if url.endswith("/sensors"):
        return fake_response({"sensors": SENSORS})
    return fake_response({})


def load():
    app = AppTest.from_file(str(PAGE), default_timeout=10)
    app.session_state["token"] = "abc"
    with patch("requests.get", side_effect=fake_get):
        app.run()
    return app


def generate(app, post):
    with patch("requests.get", side_effect=fake_get), patch("requests.post", side_effect=post):
        [b for b in app.button if b.label == "Generate Report"][0].click().run()
    return app


def markdown_text(app):
    return " ".join(m.value for m in app.markdown)


def test_ai_summary_checkbox_is_checked_by_default():
    app = load()

    assert not app.exception
    assert app.checkbox(key="report_include_ai_summary").value is True


def test_generating_a_report_sends_include_ai_summary_true_by_default():
    post = MagicMock(return_value=fake_response({"report": {}, "alerts": 0, "ai_summary": "All good."}))
    app = generate(load(), post)

    assert post.call_args.kwargs["json"]["include_ai_summary"] is True
    assert "All good." in markdown_text(app)


def test_unchecking_ai_summary_skips_it_in_the_request_and_shows_no_fallback():
    post = MagicMock(return_value=fake_response({"report": {}, "alerts": 0, "ai_summary": None}))
    app = load()
    app.checkbox(key="report_include_ai_summary").set_value(False)
    app = generate(app, post)

    assert post.call_args.kwargs["json"]["include_ai_summary"] is False
    assert "AI summary could not be generated." not in markdown_text(app)


def test_failed_ai_summary_shows_fallback_text():
    post = MagicMock(return_value=fake_response({"report": {}, "alerts": 0, "ai_summary": None}))
    app = generate(load(), post)

    assert "AI summary could not be generated." in markdown_text(app)
