from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parent.parent / "views" / "alert.py"

ZONES = [{"id": "z1", "name": "North Bench", "areas": []}]
ALERTS = [
    {"id": "a1", "type": "humidity", "zone_id": "z1", "area_id": None,
     "value": 50, "message": "humidity out of range", "created_at": None},
    {"id": "a2", "type": "temperature", "zone_id": "z1", "area_id": None,
     "value": 30, "message": "temperature out of range", "created_at": None},
]


class Response:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def fake_get(url, **kwargs):
    if url.endswith("/alerts"):
        return Response({"alerts": ALERTS})
    if url.endswith("/zones"):
        return Response({"zones": ZONES})
    raise AssertionError(f"unexpected GET {url}")


def test_no_alert_id_shows_no_warning():
    with patch("requests.get", side_effect=fake_get):
        app = AppTest.from_file(str(PAGE)).run()

    assert not app.exception
    assert len(app.warning) == 0


def test_linked_alert_id_shows_no_warning():
    with patch("requests.get", side_effect=fake_get):
        app = AppTest.from_file(str(PAGE))
        app.query_params["alert_id"] = "a2"
        app.run()

    assert not app.exception
    assert len(app.warning) == 0


def test_unknown_alert_id_shows_a_warning():
    with patch("requests.get", side_effect=fake_get):
        app = AppTest.from_file(str(PAGE))
        app.query_params["alert_id"] = "does-not-exist"
        app.run()

    assert not app.exception
    assert len(app.warning) == 1
    assert "no longer in the recent list" in app.warning[0].value
