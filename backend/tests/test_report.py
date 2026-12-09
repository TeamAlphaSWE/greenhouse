from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from bson import ObjectId

from app.db import get_collection

START = "2026-11-01T00:00:00Z"
END = "2026-11-02T00:00:00Z"
WITHIN = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


def mock_ai_service(app, monkeypatch, answer="Conditions stayed within range."):
    service = MagicMock()
    service.invoke.return_value = answer
    monkeypatch.setitem(app.extensions, "ai_service", service)
    return service


def make_zone(app, name="North"):
    zone_id = ObjectId()
    with app.app_context():
        get_collection("zones").insert_one({"_id": zone_id, "name": name, "areas": []})
    return zone_id


def make_sensor(app, zone_id):
    sensor_id = ObjectId()
    with app.app_context():
        get_collection("sensors").insert_one({
            "_id": sensor_id,
            "zone_id": zone_id,
            "status": "active",
            "hardware_id": f"hw-{sensor_id}",
            "created_at": WITHIN,
            "updated_at": WITHIN,
        })
    return sensor_id


def make_reading(app, sensor_id, temperature=22.0, humidity=50.0, timestamp=WITHIN):
    with app.app_context():
        get_collection("sensor_data").insert_one({
            "sensor_id": sensor_id,
            "timestamp": timestamp,
            "values": [
                {"type": "temperature", "value": temperature},
                {"type": "humidity", "value": humidity},
            ],
        })


def make_alert(app, sensor_id, zone_id, alert_type="temperature", value=30.0,
               message="temperature out of range: 30.0 (expected 18-26)", timestamp=WITHIN):
    with app.app_context():
        get_collection("alerts").insert_one({
            "sensor_id": sensor_id,
            "zone_id": zone_id,
            "area_id": ObjectId(),
            "type": alert_type,
            "value": value,
            "message": message,
            "created_at": timestamp,
        })


def test_missing_dates_returns_400(client):
    response = client.post("/api/v1/report", json={})

    assert response.status_code == 400
    assert response.get_json() == {"error": "start and end are required"}


def test_malformed_date_returns_400(client):
    response = client.post("/api/v1/report", json={"start": "not-a-date", "end": END})

    assert response.status_code == 400
    assert response.get_json() == {"error": "start and end must be valid ISO 8601 timestamps"}


def test_start_after_end_returns_400(client):
    response = client.post("/api/v1/report", json={"start": END, "end": START})

    assert response.status_code == 400
    assert response.get_json() == {"error": "start must not be after end"}


def test_invalid_json_returns_400(client):
    response = client.post("/api/v1/report", data="not json", content_type="application/json")

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid JSON"}


def test_sensor_report_includes_stats_and_alert_count(app, client):
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=20.0, humidity=40.0)
    make_reading(app, sensor_id, temperature=30.0, humidity=60.0)
    make_alert(app, sensor_id, zone_id)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "sensor": str(sensor_id),
    })
    body = response.get_json()

    assert response.status_code == 200
    assert body["report"]["temperature"] == {"min": 20.0, "max": 30.0, "avg": 25.0}
    assert body["alerts"] == 1
    assert body["ai_summary"] is None


def test_no_data_returns_message_and_skips_ai_call(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    sensor_id = ObjectId()

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "sensor": str(sensor_id),
    })
    body = response.get_json()

    assert response.status_code == 200
    assert body["report"] == {}
    assert body["message"] == "No data for this time range can be reported, please choose another time to report on."
    assert body["ai_summary"] is None
    service.invoke.assert_not_called()


def test_sensor_report_summary_includes_report_and_alert_detail(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch, answer="It got as warm as {{temp:30.0}}, with one alert.")
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=30.0)
    make_alert(app, sensor_id, zone_id, message="temperature out of range: 30.0 (expected 18-26)")

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "sensor": str(sensor_id),
    })
    body = response.get_json()

    assert response.status_code == 200
    assert body["ai_summary"] == "It got as warm as 30°C, with one alert."
    service.invoke.assert_called_once()
    [context] = service.invoke.call_args.args
    sent = context[-1].content
    assert str(sensor_id) in sent
    assert "temperature out of range: 30.0 (expected 18-26)" in sent


def test_ai_summary_placeholder_resolves_to_requested_fahrenheit(app, client, monkeypatch):
    mock_ai_service(app, monkeypatch, answer="It reached {{temp:30.0}} today.")
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=30.0)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "sensor": str(sensor_id), "temperature_unit": "°F",
    })
    body = response.get_json()

    assert response.status_code == 200
    assert body["ai_summary"] == "It reached 86°F today."


def test_invalid_temperature_unit_returns_400(client):
    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "temperature_unit": "K",
    })

    assert response.status_code == 400
    assert response.get_json() == {"error": "temperature_unit must be '°C' or '°F'"}


def test_zone_report_generates_summary(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=22.0)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "zone": str(zone_id),
    })

    assert response.status_code == 200
    service.invoke.assert_called_once()


def test_all_zones_breakdown_generates_one_overall_summary(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch, answer="Both zones stayed in range.")
    zone_a = make_zone(app, name="North")
    zone_b = make_zone(app, name="South")
    sensor_a = make_sensor(app, zone_a)
    sensor_b = make_sensor(app, zone_b)
    make_reading(app, sensor_a, temperature=21.0)
    make_reading(app, sensor_b, temperature=23.0)
    make_alert(app, sensor_b, zone_b)

    response = client.post("/api/v1/report", json={"start": START, "end": END})
    body = response.get_json()

    assert response.status_code == 200
    assert len(body["zones"]) == 2
    assert body["ai_summary"] == "Both zones stayed in range."
    service.invoke.assert_called_once()


def test_all_zones_breakdown_skips_ai_call_when_nothing_to_report(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    make_zone(app)

    response = client.post("/api/v1/report", json={"start": START, "end": END})
    body = response.get_json()

    assert response.status_code == 200
    assert body["ai_summary"] is None
    service.invoke.assert_not_called()


def test_ai_provider_failure_still_returns_report_with_no_summary(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    service.invoke.side_effect = RuntimeError("LLM request timed out")
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=22.0)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "sensor": str(sensor_id),
    })
    body = response.get_json()

    assert response.status_code == 200
    assert body["report"]["temperature"]["avg"] == 22.0
    assert body["ai_summary"] is None


def test_include_ai_summary_must_be_boolean(client):
    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "include_ai_summary": "yes",
    })

    assert response.status_code == 400
    assert response.get_json() == {"error": "include_ai_summary must be a boolean"}


def test_include_ai_summary_false_skips_ai_call_for_sensor(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=30.0)
    make_alert(app, sensor_id, zone_id)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "sensor": str(sensor_id), "include_ai_summary": False,
    })
    body = response.get_json()

    assert response.status_code == 200
    assert body["report"]["temperature"]["avg"] == 30.0
    assert body["alerts"] == 1
    assert body["ai_summary"] is None
    service.invoke.assert_not_called()


def test_include_ai_summary_false_skips_ai_call_for_zone(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=22.0)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "zone": str(zone_id), "include_ai_summary": False,
    })

    assert response.status_code == 200
    service.invoke.assert_not_called()


def test_include_ai_summary_false_skips_ai_call_for_all_zones_breakdown(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=22.0)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "include_ai_summary": False,
    })
    body = response.get_json()

    assert response.status_code == 200
    assert body["ai_summary"] is None
    service.invoke.assert_not_called()


def name_sensor(app, sensor_id, name, status="active"):
    with app.app_context():
        get_collection("sensors").update_one({"_id": sensor_id}, {"$set": {"name": name, "status": status}})


def test_all_sensors_breakdown_returns_stats_per_active_sensor(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch, answer="Both sensors stayed in range.")
    zone_id = make_zone(app)
    sensor_a = make_sensor(app, zone_id)
    sensor_b = make_sensor(app, zone_id)
    name_sensor(app, sensor_a, "Sensor A")
    name_sensor(app, sensor_b, "Sensor B")
    make_reading(app, sensor_a, temperature=20.0, humidity=40.0)
    make_reading(app, sensor_a, temperature=24.0, humidity=60.0)
    make_reading(app, sensor_b, temperature=30.0)
    make_alert(app, sensor_b, zone_id)

    response = client.post("/api/v1/report", json={"start": START, "end": END, "sensor": "All"})
    body = response.get_json()

    assert response.status_code == 200
    assert "zones" not in body
    by_name = {s["sensor_name"]: s for s in body["sensors"]}
    assert set(by_name) == {"Sensor A", "Sensor B"}
    assert by_name["Sensor A"]["sensor"] == str(sensor_a)
    assert by_name["Sensor A"]["report"]["temperature"] == {"min": 20.0, "max": 24.0, "avg": 22.0}
    assert by_name["Sensor A"]["report"]["humidity"] == {"min": 40.0, "max": 60.0, "avg": 50.0}
    assert by_name["Sensor A"]["alerts"] == 0
    assert by_name["Sensor B"]["alerts"] == 1
    assert body["ai_summary"] == "Both sensors stayed in range."
    service.invoke.assert_called_once()


def test_all_sensors_breakdown_excludes_pending_sensors(app, client):
    zone_id = make_zone(app)
    active = make_sensor(app, zone_id)
    pending = make_sensor(app, zone_id)
    name_sensor(app, active, "Active")
    name_sensor(app, pending, "Pending", status="pending")
    make_reading(app, active)
    make_reading(app, pending)

    response = client.post("/api/v1/report", json={"start": START, "end": END, "sensor": "All"})

    assert [s["sensor_name"] for s in response.get_json()["sensors"]] == ["Active"]


def test_all_sensors_breakdown_with_no_active_sensors(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    zone_id = make_zone(app)
    pending = make_sensor(app, zone_id)
    name_sensor(app, pending, "Pending", status="pending")

    response = client.post("/api/v1/report", json={"start": START, "end": END, "sensor": "All"})
    body = response.get_json()

    assert response.status_code == 200
    assert body["sensors"] == []
    assert body["ai_summary"] is None
    service.invoke.assert_not_called()


def test_all_sensors_breakdown_flags_sensor_with_no_readings(app, client):
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    name_sensor(app, sensor_id, "Quiet")

    response = client.post("/api/v1/report", json={"start": START, "end": END, "sensor": "All"})
    entry = response.get_json()["sensors"][0]

    assert entry["report"] == {}
    assert "No data" in entry["message"]


def test_sensor_all_with_a_zone_still_returns_that_zone(app, client):
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=22.0)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "zone": str(zone_id), "sensor": "All",
    })
    body = response.get_json()

    assert "sensors" not in body
    assert body["report"]["temperature"]["avg"] == 22.0


def test_all_sensors_breakdown_skips_ai_when_turned_off(app, client, monkeypatch):
    service = mock_ai_service(app, monkeypatch)
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id)

    response = client.post("/api/v1/report", json={
        "start": START, "end": END, "sensor": "All", "include_ai_summary": False,
    })

    assert response.get_json()["ai_summary"] is None
    service.invoke.assert_not_called()


def test_slow_ai_summary_misses_deadline_and_report_still_returns(app, client, monkeypatch):
    import threading
    import time

    release = threading.Event()
    service = MagicMock()
    service.invoke.side_effect = lambda messages: release.wait(5) and "too late"
    monkeypatch.setitem(app.extensions, "ai_service", service)
    app.config["REPORT_SUMMARY_DEADLINE_SECONDS"] = 0.2
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id, temperature=22.0)
    make_alert(app, sensor_id, zone_id)

    started = time.monotonic()
    try:
        response = client.post("/api/v1/report", json={
            "start": START, "end": END, "sensor": str(sensor_id),
        })
    finally:
        release.set()
    elapsed = time.monotonic() - started
    body = response.get_json()

    assert response.status_code == 200
    assert elapsed < 2
    assert body["report"]["temperature"]["avg"] == 22.0
    assert body["alerts"] == 1
    assert body["ai_summary"] is None
    service.invoke.assert_called_once()


def test_ai_summary_inside_deadline_is_returned(app, client, monkeypatch):
    mock_ai_service(app, monkeypatch, answer="Stable all day.")
    app.config["REPORT_SUMMARY_DEADLINE_SECONDS"] = 5
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id)

    response = client.post("/api/v1/report", json={"start": START, "end": END, "zone": str(zone_id)})

    assert response.get_json()["ai_summary"] == "Stable all day."


def test_slow_ai_summary_on_all_zones_breakdown_returns_none(app, client, monkeypatch):
    import threading

    release = threading.Event()
    service = MagicMock()
    service.invoke.side_effect = lambda messages: release.wait(5) and "too late"
    monkeypatch.setitem(app.extensions, "ai_service", service)
    app.config["REPORT_SUMMARY_DEADLINE_SECONDS"] = 0.2
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    make_reading(app, sensor_id)

    try:
        response = client.post("/api/v1/report", json={"start": START, "end": END})
    finally:
        release.set()
    body = response.get_json()

    assert len(body["zones"]) == 1
    assert body["zones"][0]["report"]["temperature"]["avg"] == 22.0
    assert body["ai_summary"] is None


def test_slow_ai_summary_on_all_sensors_breakdown_returns_none(app, client, monkeypatch):
    import threading

    release = threading.Event()
    service = MagicMock()
    service.invoke.side_effect = lambda messages: release.wait(5) and "too late"
    monkeypatch.setitem(app.extensions, "ai_service", service)
    app.config["REPORT_SUMMARY_DEADLINE_SECONDS"] = 0.2
    zone_id = make_zone(app)
    sensor_id = make_sensor(app, zone_id)
    name_sensor(app, sensor_id, "Sensor A")
    make_reading(app, sensor_id)

    try:
        response = client.post("/api/v1/report", json={"start": START, "end": END, "sensor": "All"})
    finally:
        release.set()
    body = response.get_json()

    assert len(body["sensors"]) == 1
    assert body["sensors"][0]["report"]["temperature"]["avg"] == 22.0
    assert body["ai_summary"] is None
