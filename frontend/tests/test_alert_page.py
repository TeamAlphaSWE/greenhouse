from pathlib import Path
from unittest.mock import patch

import pytest
import requests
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
        """Store the payload returned by the mocked API response."""
        self._payload = payload

    def raise_for_status(self):
        """Mirror a successful HTTP status check for the test response."""
        pass

    def json(self):
        """Return the response payload as decoded JSON."""
        return self._payload


def fake_get(url, **kwargs):
    """Return fixture responses for the alerts and zones API endpoints."""
    if url.endswith("/alerts"):
        return Response({"alerts": ALERTS})
    if url.endswith("/zones"):
        return Response({"zones": ZONES})
    raise AssertionError(f"unexpected GET {url}")


def fake_get_for_alerts(alerts, zones=ZONES, sensors=None):
    """Create a mock GET handler backed by the supplied alert, zone, and sensor fixtures."""
    def get(url, **kwargs):
        """Return the fixture response matching the requested API endpoint."""
        if url.endswith("/alerts"):
            return Response({"alerts": alerts})
        if url.endswith("/zones"):
            return Response({"zones": zones})
        if url.endswith("/areas/overview"):
            return Response({"zones": []})
        if url.endswith("/sensors"):
            return Response({"sensors": sensors or []})
        raise AssertionError(f"unexpected GET {url}")

    return get


def test_no_alert_id_shows_no_warning():
    """Verify the page shows no warning when no alert is linked in the URL."""
    with patch("requests.get", side_effect=fake_get):
        app = AppTest.from_file(str(PAGE)).run()

    assert not app.exception
    assert len(app.warning) == 0


def test_linked_alert_id_shows_no_warning():
    """Verify a URL linked to a recent alert does not show a warning."""
    with patch("requests.get", side_effect=fake_get):
        app = AppTest.from_file(str(PAGE))
        app.query_params["alert_id"] = "a2"
        app.run()

    assert not app.exception
    assert len(app.warning) == 0


def test_unknown_alert_id_shows_a_warning():
    """Verify a URL linked to an unavailable alert displays a warning."""
    with patch("requests.get", side_effect=fake_get):
        app = AppTest.from_file(str(PAGE))
        app.query_params["alert_id"] = "does-not-exist"
        app.run()

    assert not app.exception
    assert len(app.warning) == 1
    assert "no longer in the recent list" in app.warning[0].value


def test_ai_explanation_is_displayed():
    """Verify an available AI explanation is rendered on the alert page."""
    alerts = [
        {
            **ALERTS[0],
            "explanation": "The humidity sensor detected elevated moisture.",
        }
    ]
    with patch("requests.get", side_effect=fake_get_for_alerts(alerts)):
        app = AppTest.from_file(str(PAGE)).run()

    assert not app.exception
    assert any(
        "The humidity sensor detected elevated moisture." in item.value
        for item in app.markdown
    )


def test_alert_remains_visible_when_ai_explanation_is_unavailable():
    """Verify the alert and fallback explanation remain visible while AI is pending."""
    with patch("requests.get", side_effect=fake_get_for_alerts([ALERTS[0]])):
        app = AppTest.from_file(str(PAGE)).run()

    markdown = [item.value for item in app.markdown]
    assert not app.exception
    assert any("Humidity Alert — North Bench" in item for item in markdown)
    assert any("AI explanation is pending." in item for item in markdown)
    assert any("The alert was recorded as out of range" in item for item in markdown)


@pytest.mark.parametrize(
    ("status", "status_message"),
    [
        ("skipped", "AI explanation was skipped"),
        ("unavailable", "AI explanation is unavailable."),
        ("failed", "AI explanation could not be generated."),
        ("complete", "AI explanation is unavailable."),
    ],
)
def test_explanation_status_is_hidden_when_generation_is_not_pending(
    status,
    status_message,
):
    """Verify final explanation statuses are hidden while the alert fallback remains."""
    alert = {**ALERTS[0], "explanation_status": status}
    with patch("requests.get", side_effect=fake_get_for_alerts([alert])):
        app = AppTest.from_file(str(PAGE)).run()

    markdown = [item.value for item in app.markdown]
    assert not app.exception
    assert any("Humidity Alert — North Bench" in item for item in markdown)
    assert not any("AI explanation is pending." in item for item in markdown)
    assert not any(status_message in item for item in markdown)
    assert any("The alert was recorded as out of range" in item for item in markdown)


def test_below_minimum_alert_shows_minimum_threshold():
    """Verify a below-minimum temperature alert displays its minimum threshold."""
    area = {
        "id": "area-1",
        "name": "Tomatoes",
        "target_conditions": {"temperature": {"min": 18, "max": 26}},
    }
    zones = [{"id": "z1", "name": "North Bench", "areas": [area]}]
    alert = {**ALERTS[1], "area_id": "area-1", "value": 15}
    with patch("requests.get", side_effect=fake_get_for_alerts([alert], zones=zones)):
        app = AppTest.from_file(str(PAGE)).run()

    assert not app.exception
    minimum_metrics = [
        metric for metric in app.metric if metric.label == "Minimum threshold"
    ]
    assert len(minimum_metrics) == 1
    assert "18" in minimum_metrics[0].value


def test_unknown_zone_uses_sensor_name_when_available():
    """Verify an alert without a known zone uses the unknown-zone title fallback."""
    alert = {
        **ALERTS[1],
        "zone_id": "missing-zone",
        "sensor_id": "sensor-1",
    }
    sensors = [
        {"id": "sensor-1", "name": "North Bench Sensor", "zone_id": "missing-zone"}
    ]
    with patch(
        "requests.get",
        side_effect=fake_get_for_alerts([alert], sensors=sensors),
    ):
        app = AppTest.from_file(str(PAGE)).run()

    assert not app.exception
    assert any(
        "Temperature Alert — Unknown zone" in item.value
        for item in app.markdown
    )


def test_alert_api_error_is_displayed():
    """Verify a backend connection failure is reported on the page."""
    with patch("requests.get", side_effect=requests.ConnectionError):
        app = AppTest.from_file(str(PAGE)).run()

    assert len(app.error) == 1
    assert "Could not load alerts from the backend" in app.error[0].value
