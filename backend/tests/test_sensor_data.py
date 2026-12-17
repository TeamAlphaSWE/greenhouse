from datetime import datetime, timezone
from unittest.mock import MagicMock

from bson import ObjectId
from pymongo.errors import PyMongoError
import pytest

from app.auth import issue_token
from app.db import get_collection
from app.services.ai_service import AITimeoutError
from app.repositories.sensor_data import sensor_data
from app.repositories.sensors import sensors
from app.repositories.users import users
from app.repositories.zones import zones

GATEWAY_HEADERS = {"Authorization": "Bearer test-gateway-token"}


def test_list_sensor_data_empty(client):
    response = client.get(f"/api/v1/sensor_data/{ObjectId()}")

    assert response.status_code == 200
    assert response.get_json() == {"sensor_data": [], "total": 0}


def test_list_sensor_data_filters_by_sensor_id(app, client):
    sensor_id = ObjectId()
    other_sensor_id = ObjectId()

    with app.app_context():
        get_collection("sensor_data").insert_many([
            {
                "sensor_id": sensor_id,
                "timestamp": "2026-10-09T12:05:00Z",
                "values": [{"type": "temperature", "value": 23.6}],
            },
            {
                "sensor_id": sensor_id,
                "timestamp": "2026-10-09T12:00:00Z",
                "values": [{"type": "temperature", "value": 23.4}],
            },
            {
                "sensor_id": other_sensor_id,
                "timestamp": "2026-10-09T12:00:00Z",
                "values": [{"type": "temperature", "value": 19.0}],
            },
        ])

    response = client.get(f"/api/v1/sensor_data/{sensor_id}")
    body = response.get_json()

    assert response.status_code == 200
    assert body["total"] == 2
    assert [r["sensor_id"] for r in body["sensor_data"]] == [str(sensor_id), str(sensor_id)]
    assert [r["timestamp"] for r in body["sensor_data"]] == [
        "2026-10-09T12:00:00Z", "2026-10-09T12:05:00Z",
    ]
    assert all(isinstance(r["id"], str) for r in body["sensor_data"])


def test_list_sensor_data_invalid_sensor_id_returns_400(client):
    response = client.get("/api/v1/sensor_data/not-an-id")

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid sensor_id"}


def test_list_sensor_data_database_error_returns_500(client, monkeypatch):
    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(sensor_data, "find", fail)

    response = client.get(f"/api/v1/sensor_data/{ObjectId()}")

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}
    
def valid_reading(**overrides):
    body = {
        "hardware_id": "shellyhtg3-e4b3233085e8",
        "values": [
            {"type": "temperature", "value": 23.4},
            {"type": "humidity", "value": 50},
            {"type": "battery", "value": 82},
        ],
    }
    body.update(overrides)
    return body


def test_create_sensor_data_creates_pending_sensor_for_unknown_hardware_id(app, client):
    body = valid_reading()

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201
    reading_id = response.get_json()["sensor_data"]["id"]

    with app.app_context():
        reading = get_collection("sensor_data").find_one({"_id": ObjectId(reading_id)})
        sensor = get_collection("sensors").find_one({"hardware_id": body["hardware_id"]})

    assert sensor is not None
    assert sensor["status"] == "pending"
    assert "zone_id" not in sensor
    assert "area_id" not in sensor
    assert reading["sensor_id"] == sensor["_id"]
    assert reading["values"] == body["values"]
    assert "timestamp" in reading


def test_create_sensor_data_reuses_existing_sensor_for_known_hardware_id(app, client):
    body = valid_reading()

    with app.app_context():
        sensor_id = sensors.create({
            "hardware_id": body["hardware_id"],
            "status": "active",
            "zone_id": ObjectId(),
            "area_id": ObjectId(),
        })["id"]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201
    reading_id = response.get_json()["sensor_data"]["id"]

    with app.app_context():
        reading = get_collection("sensor_data").find_one({"_id": ObjectId(reading_id)})
        sensor_count = get_collection("sensors").count_documents({"hardware_id": body["hardware_id"]})

    assert sensor_count == 1
    assert str(reading["sensor_id"]) == sensor_id


def test_create_sensor_data_saves_only_expected_fields(app, client):
    body = valid_reading(extra="ignored")
    body["values"][0]["unit"] = "C"

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)
    reading_id = response.get_json()["sensor_data"]["id"]

    with app.app_context():
        doc = get_collection("sensor_data").find_one({"_id": ObjectId(reading_id)})

    assert set(doc) == {"_id", "sensor_id", "timestamp", "values"}
    assert doc["values"][0] == {"type": "temperature", "value": 23.4}


def test_create_sensor_data_invalid_json_returns_400(client):
    response = client.post(
        "/api/v1/sensor_data", headers=GATEWAY_HEADERS, data="not json", content_type="application/json"
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid JSON"}


@pytest.mark.parametrize("body", [
    valid_reading(hardware_id=None),
    valid_reading(hardware_id=""),
    valid_reading(values=None),
    valid_reading(values=[]),
    valid_reading(values=["temperature"]),
    valid_reading(values=[{"value": 23.4}]),
    valid_reading(values=[{"type": "temperature"}]),
    valid_reading(values=[{"type": "temperature", "value": "hot"}]),
    valid_reading(values=[{"type": "temperature", "value": True}]),
])
def test_create_sensor_data_validation_returns_400(client, body):
    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 400
    assert "error" in response.get_json()


def test_create_sensor_data_database_error_returns_500(client, monkeypatch):
    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(sensor_data, "create", fail)

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=valid_reading())

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}

def test_latest_sensor_data_returns_newest_reading(app, client):
    sensor_id = ObjectId()

    with app.app_context():
        get_collection("sensor_data").insert_many([
            {
                "sensor_id": sensor_id,
                "timestamp": "2026-10-09T12:05:00Z",
                "values": [
                    {"type": "temperature", "value": 23.6},
                    {"type": "humidity", "value": 51},
                    {"type": "battery", "value": 87},
                ],
            },
            {
                "sensor_id": sensor_id,
                "timestamp": "2026-10-09T12:00:00Z",
                "values": [{"type": "temperature", "value": 23.4}],
            },
            {
                "sensor_id": ObjectId(),
                "timestamp": "2026-10-09T13:00:00Z",
                "values": [{"type": "temperature", "value": 19.0}],
            },
        ])

    response = client.get(f"/api/v1/sensor_data/{sensor_id}/latest")
    reading = response.get_json()["sensor_data"]

    assert response.status_code == 200
    assert reading["sensor_id"] == str(sensor_id)
    assert reading["timestamp"] == "2026-10-09T12:05:00Z"
    assert [v["type"] for v in reading["values"]] == ["temperature", "humidity", "battery"]
    assert isinstance(reading["id"], str)


def test_latest_sensor_data_no_readings_returns_404(client):
    response = client.get(f"/api/v1/sensor_data/{ObjectId()}/latest")

    assert response.status_code == 404
    assert response.get_json() == {"error": "No readings for this sensor"}


def test_latest_sensor_data_invalid_sensor_id_returns_400(client):
    response = client.get("/api/v1/sensor_data/not-an-id/latest")

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid sensor_id"}


def test_latest_sensor_data_database_error_returns_500(client, monkeypatch):
    def fail(*args, **kwargs):
        raise PyMongoError("database unavailable")

    monkeypatch.setattr(sensor_data, "find_latest_by_sensor_id", fail)

    response = client.get(f"/api/v1/sensor_data/{ObjectId()}/latest")

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}

def _active_sensor_in_area(app, hardware_id):
    area_id = ObjectId()

    with app.app_context():
        get_collection("zones").insert_one({
            "name": "Zone 1",
            "description": "Test zone",
            "status": "active",
            "areas": [{
                "id": area_id,
                "name": "Area 1",
                "status": "active",
                "target_conditions": {
                    "humidity": {"min": 40, "max": 60},
                    "temperature": {"min": 18, "max": 26},
                },
            }],
        })
        sensor_id = sensors.create({
            "hardware_id": hardware_id,
            "status": "active",
            "area_id": area_id,
            "zone_id": ObjectId(),
        })["id"]

    return sensor_id, area_id


def test_create_sensor_data_creates_alert_for_out_of_range_value(app, client):
    body = valid_reading()
    sensor_id, area_id = _active_sensor_in_area(app, body["hardware_id"])
    body["values"] = [{"type": "temperature", "value": 32.0}]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201

    with app.app_context():
        alert = get_collection("alerts").find_one({"sensor_id": ObjectId(sensor_id)})

    assert alert is not None
    assert alert["type"] == "temperature"
    assert alert["value"] == 32.0
    assert alert["area_id"] == area_id
    assert "zone_id" in alert
    assert "message" in alert
    assert "created_at" in alert


def test_create_sensor_data_generates_alert_explanation(app, client, monkeypatch):
    body = valid_reading()
    sensor_id, _ = _active_sensor_in_area(app, body["hardware_id"])
    body["values"] = [{"type": "temperature", "value": 32.0}]
    ai_service = MagicMock()
    ai_service.invoke.return_value = "The temperature may be high due to direct sun."
    monkeypatch.setitem(app.extensions, "ai_service", ai_service)

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201
    with app.app_context():
        alert = get_collection("alerts").find_one({"sensor_id": ObjectId(sensor_id)})
    assert alert["explanation"] == "The temperature may be high due to direct sun."
    assert alert["explanation_status"] == "complete"
    ai_service.invoke.assert_called_once()


def test_create_sensor_data_explanation_timeout_leaves_alert_pending(
    app, client, monkeypatch
):
    body = valid_reading()
    sensor_id, _ = _active_sensor_in_area(app, body["hardware_id"])
    body["values"] = [{"type": "temperature", "value": 32.0}]
    ai_service = MagicMock()
    ai_service.invoke.side_effect = AITimeoutError("LLM request timed out")
    monkeypatch.setitem(app.extensions, "ai_service", ai_service)

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201
    with app.app_context():
        alert = get_collection("alerts").find_one({"sensor_id": ObjectId(sensor_id)})
    assert "explanation" not in alert
    assert "explanation_status" not in alert


def test_create_sensor_data_no_alert_for_in_range_value(app, client):
    body = valid_reading()
    sensor_id, _ = _active_sensor_in_area(app, body["hardware_id"])
    body["values"] = [{"type": "temperature", "value": 22.0}]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201

    with app.app_context():
        alert_count = get_collection("alerts").count_documents({"sensor_id": ObjectId(sensor_id)})

    assert alert_count == 0


def test_create_sensor_data_no_alert_for_type_without_target_conditions(app, client):
    body = valid_reading()
    sensor_id, _ = _active_sensor_in_area(app, body["hardware_id"])
    body["values"] = [{"type": "battery", "value": 1.0}]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201

    with app.app_context():
        alert_count = get_collection("alerts").count_documents({"sensor_id": ObjectId(sensor_id)})

    assert alert_count == 0


def test_create_sensor_data_no_alert_for_pending_sensor(app, client):
    body = valid_reading()
    body["values"] = [{"type": "temperature", "value": 99.0}]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201

    with app.app_context():
        alert_count = get_collection("alerts").count_documents({})

    assert alert_count == 0


def test_create_sensor_data_no_alert_for_incomplete_thresholds(app, client):
    body = valid_reading()
    area_id = ObjectId()

    with app.app_context():
        get_collection("zones").insert_one({
            "name": "Zone 1",
            "description": "Test zone",
            "status": "active",
            "areas": [{
                "id": area_id,
                "name": "Area 1",
                "status": "active",
                "target_conditions": {
                    "temperature": {"min": 18},
                },
            }],
        })
        sensor_id = sensors.create({
            "hardware_id": body["hardware_id"],
            "status": "active",
            "area_id": area_id,
            "zone_id": ObjectId(),
        })["id"]

    body["values"] = [{"type": "temperature", "value": 99.0}]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201

    with app.app_context():
        alert_count = get_collection("alerts").count_documents({"sensor_id": ObjectId(sensor_id)})

    assert alert_count == 0


def test_create_sensor_data_saves_reading_when_alert_check_fails(app, client, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(zones, "find_by_area_id", fail)

    body = valid_reading()
    _active_sensor_in_area(app, body["hardware_id"])

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201
    assert "id" in response.get_json()["sensor_data"]


def test_create_sensor_data_no_alert_for_dangling_area_id(app, client):
    body = valid_reading()
    body["values"] = [{"type": "temperature", "value": 99.0}]

    with app.app_context():
        sensors.create({
            "hardware_id": body["hardware_id"],
            "status": "active",
            "area_id": ObjectId(),
            "zone_id": ObjectId(),
        })

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201

    with app.app_context():
        alert_count = get_collection("alerts").count_documents({})

    assert alert_count == 0


def test_create_sensor_data_without_timestamp_uses_server_time(app, client):
    before = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=valid_reading())
    reading_id = response.get_json()["sensor_data"]["id"]

    with app.app_context():
        reading = get_collection("sensor_data").find_one({"_id": ObjectId(reading_id)})

    after = datetime.now(timezone.utc).replace(tzinfo=None)
    assert response.status_code == 201
    assert before <= reading["timestamp"].replace(tzinfo=None) <= after


def test_create_sensor_data_with_timestamp_stores_it(app, client):
    body = valid_reading(timestamp="2026-11-02T14:05:00Z")

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)
    reading_id = response.get_json()["sensor_data"]["id"]

    with app.app_context():
        reading = get_collection("sensor_data").find_one({"_id": ObjectId(reading_id)})

    assert response.status_code == 201
    assert reading["timestamp"].replace(tzinfo=None) == datetime(2026, 11, 2, 14, 5)


@pytest.mark.parametrize("timestamp", [
    "not-a-date",
    "2026-11-02T14:05:00",
    "2026-11-02T09:05:00-05:00",
    1762092300,
    None,
])
def test_create_sensor_data_invalid_timestamp_returns_400(client, timestamp):
    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=valid_reading(timestamp=timestamp))

    assert response.status_code == 400
    assert response.get_json() == {"error": "timestamp must be a UTC ISO 8601 string"}


def _add_user(app, username, settings=None):
    doc = {"username": username, "password_hash": "x", "admin": False}
    if settings is not None:
        doc["settings"] = settings
    with app.app_context():
        get_collection("users").insert_one(doc)


def _post_out_of_range_reading(app, client):
    body = valid_reading()
    sensor_id, _ = _active_sensor_in_area(app, body["hardware_id"])
    body["values"] = [{"type": "temperature", "value": 32.0}]
    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)
    with app.app_context():
        alert_count = get_collection("alerts").count_documents({"sensor_id": ObjectId(sensor_id)})
    return response, alert_count


def test_create_sensor_data_no_alert_when_every_user_disabled_alerts(app, client):
    _add_user(app, "alice", {"alerts_enabled": False})
    _add_user(app, "bob", {"alerts_enabled": False})

    response, alert_count = _post_out_of_range_reading(app, client)

    assert response.status_code == 201
    assert alert_count == 0


def test_create_sensor_data_alert_when_any_user_has_alerts_enabled(app, client):
    _add_user(app, "alice", {"alerts_enabled": False})
    _add_user(app, "bob", {"alerts_enabled": True})

    _, alert_count = _post_out_of_range_reading(app, client)

    assert alert_count == 1


def test_create_sensor_data_alert_when_a_user_has_no_settings(app, client):
    _add_user(app, "alice", {"alerts_enabled": False})
    _add_user(app, "bob")

    _, alert_count = _post_out_of_range_reading(app, client)

    assert alert_count == 1


def test_create_sensor_data_alert_when_no_users_exist(app, client):
    _, alert_count = _post_out_of_range_reading(app, client)

    assert alert_count == 1


def test_create_sensor_data_saves_reading_when_preference_check_fails(app, client, monkeypatch):
    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(users, "all_alerts_disabled", fail)

    response, alert_count = _post_out_of_range_reading(app, client)

    assert response.status_code == 201
    assert alert_count == 0


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer wrong-token"},
    {"Authorization": "Bearer "},
    {"Authorization": "test-gateway-token"},
    {"Authorization": "Token test-gateway-token"},
])
def test_create_sensor_data_without_valid_service_token_returns_401(app, client, headers):
    response = client.post("/api/v1/sensor_data", headers=headers, json=valid_reading())

    assert response.status_code == 401
    assert response.get_json() == {"error": "Missing or invalid Authorization header"}
    with app.app_context():
        assert get_collection("sensor_data").count_documents({}) == 0
        assert get_collection("sensors").count_documents({}) == 0


def test_create_sensor_data_rejects_a_user_login_token(app, client):
    with app.app_context():
        user = users.create({"username": "alice", "password_hash": "x"})
        token = issue_token(app, user["id"])

    response = client.post("/api/v1/sensor_data", headers={"Authorization": f"Bearer {token}"}, json=valid_reading())

    assert response.status_code == 401


def test_create_sensor_data_returns_401_when_no_token_is_configured(client, app):
    app.config["GATEWAY_API_TOKEN"] = None

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=valid_reading())

    assert response.status_code == 401


def test_get_sensor_data_does_not_need_the_service_token(client):
    response = client.get(f"/api/v1/sensor_data/{ObjectId()}")

    assert response.status_code == 200


def test_create_sensor_data_still_records_readings_for_removed_sensor(app, client):
    body = valid_reading()

    with app.app_context():
        sensor_id = sensors.create({
            "hardware_id": body["hardware_id"],
            "status": "removed",
            "zone_id": ObjectId(),
            "area_id": ObjectId(),
        })["id"]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201

    with app.app_context():
        assert get_collection("sensor_data").count_documents({"sensor_id": ObjectId(sensor_id)}) == 1
        assert get_collection("sensors").find_one({"_id": ObjectId(sensor_id)})["status"] == "removed"


def test_create_sensor_data_no_alert_for_removed_sensor(app, client):
    body = valid_reading()
    sensor_id, _ = _active_sensor_in_area(app, body["hardware_id"])
    with app.app_context():
        sensors.update(sensor_id, {"status": "removed"})
    body["values"] = [{"type": "temperature", "value": 32.0}]

    response = client.post("/api/v1/sensor_data", headers=GATEWAY_HEADERS, json=body)

    assert response.status_code == 201
    with app.app_context():
        alert_count = get_collection("alerts").count_documents({"sensor_id": ObjectId(sensor_id)})
    assert alert_count == 0
