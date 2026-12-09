from datetime import datetime, timezone

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError
from werkzeug.security import generate_password_hash

from app.auth import issue_token
from app.db import get_collection
from app.repositories.sensors import sensors
from app.repositories.users import users


def test_list_sensors_empty(client):
    response = client.get("/api/v1/sensors")

    assert response.status_code == 200
    assert response.get_json() == {"sensors": [], "total": 0}


def test_list_sensors(app, client):
    with app.app_context():
        get_collection("sensors").insert_many([
            {"name": "Sensor_1"},
            {"name": "Sensor_2"},
            {"name": "Sensor_3"},
            {"name": "Sensor_4"},
        ])

    response = client.get("/api/v1/sensors")
    body = response.get_json()


    assert response.status_code == 200
    assert body["total"] == 4
    assert [s["name"] for s in body["sensors"]] == [
        "Sensor_1", "Sensor_2", "Sensor_3", "Sensor_4",
    ]
    assert all(isinstance(s["id"], str) for s in body["sensors"])


def test_list_sensors_database_error_returns_500(client, monkeypatch):
    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(sensors, "find", fail)

    response = client.get("/api/v1/sensors")

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}


def _insert_pending_sensor(app):
    with app.app_context():
        return get_collection("sensors").insert_one({
            "hardware_id": "shellyhtg3-e4b3233085e8",
            "status": "pending",
            "created_at": datetime(2026, 10, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 10, 1, tzinfo=timezone.utc),
        }).inserted_id


def _insert_zone_with_area(app, area_id):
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


def _user_headers(app, username, admin):
    with app.app_context():
        user = users.create({
            "username": username,
            "password_hash": generate_password_hash("pw", method="pbkdf2:sha256"),
            "admin": admin,
        })
        return {"Authorization": f"Bearer {issue_token(app, user['id'])}"}


@pytest.fixture
def admin_headers(app):
    return _user_headers(app, "admin", True)


def test_activate_sensor(app, client, admin_headers):
    area_id = ObjectId()
    sensor_id = _insert_pending_sensor(app)
    _insert_zone_with_area(app, area_id)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"name": "Flower Bed 1", "area_id": str(area_id)},
        headers=admin_headers,
    )
    body = response.get_json()

    assert response.status_code == 200
    assert body["sensor"]["status"] == "active"
    assert body["sensor"]["name"] == "Flower Bed 1"
    assert body["sensor"]["area_id"] == str(area_id)
    assert isinstance(body["sensor"]["zone_id"], str)

    with app.app_context():
        doc = get_collection("sensors").find_one({"_id": sensor_id})

    assert doc["status"] == "active"
    assert doc["area_id"] == area_id
    assert isinstance(doc["zone_id"], ObjectId)
    assert doc["updated_at"] > datetime(2026, 10, 1)


def test_activate_sensor_missing_name_returns_400(app, client, admin_headers):
    area_id = ObjectId()
    sensor_id = _insert_pending_sensor(app)
    _insert_zone_with_area(app, area_id)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"area_id": str(area_id)},
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_activate_sensor_empty_name_returns_400(app, client, admin_headers):
    area_id = ObjectId()
    sensor_id = _insert_pending_sensor(app)
    _insert_zone_with_area(app, area_id)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"name": "   ", "area_id": str(area_id)},
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_activate_sensor_malformed_area_id_returns_400(app, client, admin_headers):
    sensor_id = _insert_pending_sensor(app)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"name": "Flower Bed 1", "area_id": "not-an-id"},
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_activate_sensor_unowned_area_id_returns_400(app, client, admin_headers):
    sensor_id = _insert_pending_sensor(app)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"name": "Flower Bed 1", "area_id": str(ObjectId())},
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_activate_sensor_malformed_sensor_id_returns_400(client, admin_headers):
    response = client.patch(
        "/api/v1/sensors/not-an-id",
        json={"name": "Flower Bed 1", "area_id": str(ObjectId())},
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_activate_sensor_unknown_sensor_id_returns_404(app, client, admin_headers):
    area_id = ObjectId()
    _insert_zone_with_area(app, area_id)

    response = client.patch(
        f"/api/v1/sensors/{ObjectId()}",
        json={"name": "Flower Bed 1", "area_id": str(area_id)},
        headers=admin_headers,
    )

    assert response.status_code == 404


def test_activate_sensor_invalid_json_returns_400(app, client, admin_headers):
    sensor_id = _insert_pending_sensor(app)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        data="not json",
        content_type="application/json",
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_activate_sensor_database_error_returns_500(app, client, monkeypatch, admin_headers):
    area_id = ObjectId()
    sensor_id = _insert_pending_sensor(app)
    _insert_zone_with_area(app, area_id)

    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(sensors, "update", fail)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"name": "Flower Bed 1", "area_id": str(area_id)},
        headers=admin_headers,
    )

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}


def test_activate_sensor_without_token_returns_401(app, client):
    area_id = ObjectId()
    sensor_id = _insert_pending_sensor(app)
    _insert_zone_with_area(app, area_id)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"name": "Flower Bed 1", "area_id": str(area_id)},
    )

    assert response.status_code == 401
    with app.app_context():
        assert get_collection("sensors").find_one({"_id": sensor_id})["status"] == "pending"


def test_activate_sensor_non_admin_returns_403(app, client):
    area_id = ObjectId()
    sensor_id = _insert_pending_sensor(app)
    _insert_zone_with_area(app, area_id)

    response = client.patch(
        f"/api/v1/sensors/{sensor_id}",
        json={"name": "Flower Bed 1", "area_id": str(area_id)},
        headers=_user_headers(app, "bob", False),
    )

    assert response.status_code == 403
    assert response.get_json() == {"error": "Admin access required"}
    with app.app_context():
        assert get_collection("sensors").find_one({"_id": sensor_id})["status"] == "pending"


def _insert_active_sensor(app, hardware_id="shellyhtg3-old", name="Flower Bed 1"):
    with app.app_context():
        return get_collection("sensors").insert_one({
            "hardware_id": hardware_id,
            "name": name,
            "status": "active",
            "area_id": ObjectId(),
            "zone_id": ObjectId(),
            "created_at": datetime(2026, 10, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 10, 1, tzinfo=timezone.utc),
        }).inserted_id


def _insert_removed_sensor(app, name="Old Bed"):
    with app.app_context():
        return get_collection("sensors").insert_one({
            "hardware_id": "shellyhtg3-gone",
            "name": name,
            "status": "removed",
            "area_id": ObjectId(),
            "zone_id": ObjectId(),
        }).inserted_id


def test_list_sensors_hides_removed(app, client):
    _insert_active_sensor(app)
    _insert_removed_sensor(app)

    body = client.get("/api/v1/sensors").get_json()

    assert [s["name"] for s in body["sensors"]] == ["Flower Bed 1"]
    assert body["total"] == 1


def test_list_sensors_include_removed(app, client):
    _insert_active_sensor(app)
    _insert_removed_sensor(app)

    body = client.get("/api/v1/sensors?include_removed=true").get_json()

    assert [s["name"] for s in body["sensors"]] == ["Flower Bed 1", "Old Bed"]


def test_sensor_health_hides_removed(app, client):
    _insert_active_sensor(app)
    _insert_removed_sensor(app)

    body = client.get("/api/v1/sensors/health").get_json()

    assert [s["name"] for s in body["sensors"]] == ["Flower Bed 1"]


def test_remove_sensor(app, client, admin_headers):
    sensor_id = _insert_active_sensor(app)

    response = client.post(f"/api/v1/sensors/{sensor_id}/remove", headers=admin_headers)

    assert response.status_code == 200
    assert response.get_json()["sensor"]["status"] == "removed"
    with app.app_context():
        doc = get_collection("sensors").find_one({"_id": sensor_id})
    assert doc["status"] == "removed"
    assert doc["name"] == "Flower Bed 1"
    assert "area_id" in doc and "zone_id" in doc


def test_remove_sensor_already_removed_returns_409(app, client, admin_headers):
    sensor_id = _insert_removed_sensor(app)

    response = client.post(f"/api/v1/sensors/{sensor_id}/remove", headers=admin_headers)

    assert response.status_code == 409


def test_remove_sensor_unknown_returns_404(client, admin_headers):
    response = client.post(f"/api/v1/sensors/{ObjectId()}/remove", headers=admin_headers)

    assert response.status_code == 404


def test_remove_sensor_invalid_id_returns_400(client, admin_headers):
    response = client.post("/api/v1/sensors/not-an-id/remove", headers=admin_headers)

    assert response.status_code == 400


@pytest.mark.parametrize("action", ["remove", "restore", "replace"])
def test_sensor_admin_actions_non_admin_returns_403(app, client, action):
    sensor_id = _insert_active_sensor(app)

    response = client.post(
        f"/api/v1/sensors/{sensor_id}/{action}",
        json={},
        headers=_user_headers(app, "bob", False),
    )

    assert response.status_code == 403


@pytest.mark.parametrize("action", ["remove", "restore", "replace"])
def test_sensor_admin_actions_without_token_returns_401(app, client, action):
    sensor_id = _insert_active_sensor(app)

    response = client.post(f"/api/v1/sensors/{sensor_id}/{action}", json={})

    assert response.status_code == 401


def test_restore_sensor(app, client, admin_headers):
    sensor_id = _insert_removed_sensor(app)

    response = client.post(f"/api/v1/sensors/{sensor_id}/restore", headers=admin_headers)

    assert response.status_code == 200
    assert response.get_json()["sensor"]["status"] == "active"


def test_restore_sensor_without_area_goes_back_to_pending(app, client, admin_headers):
    with app.app_context():
        sensor_id = get_collection("sensors").insert_one({
            "hardware_id": "shellyhtg3-x", "status": "removed",
        }).inserted_id

    response = client.post(f"/api/v1/sensors/{sensor_id}/restore", headers=admin_headers)

    assert response.get_json()["sensor"]["status"] == "pending"


def test_restore_sensor_not_removed_returns_409(app, client, admin_headers):
    sensor_id = _insert_active_sensor(app)

    response = client.post(f"/api/v1/sensors/{sensor_id}/restore", headers=admin_headers)

    assert response.status_code == 409


def test_replace_sensor_hardware(app, client, admin_headers):
    old_id = _insert_active_sensor(app)
    pending_id = _insert_pending_sensor(app)
    with app.app_context():
        get_collection("sensor_data").insert_many([
            {"sensor_id": old_id, "timestamp": datetime(2026, 10, 2, tzinfo=timezone.utc), "values": []},
            {"sensor_id": pending_id, "timestamp": datetime(2026, 10, 5, tzinfo=timezone.utc), "values": []},
            {"sensor_id": pending_id, "timestamp": datetime(2026, 10, 6, tzinfo=timezone.utc), "values": []},
        ])

    response = client.post(
        f"/api/v1/sensors/{old_id}/replace",
        json={"pending_sensor_id": str(pending_id)},
        headers=admin_headers,
    )
    body = response.get_json()

    assert response.status_code == 200
    assert body["readings_moved"] == 2
    assert body["sensor"]["hardware_id"] == "shellyhtg3-e4b3233085e8"
    assert body["sensor"]["name"] == "Flower Bed 1"
    with app.app_context():
        assert get_collection("sensors").find_one({"_id": pending_id}) is None
        assert get_collection("sensor_data").count_documents({"sensor_id": old_id}) == 3


def test_replace_sensor_hardware_then_reading_goes_to_old_sensor(app, client, admin_headers):
    old_id = _insert_active_sensor(app)
    pending_id = _insert_pending_sensor(app)
    client.post(
        f"/api/v1/sensors/{old_id}/replace",
        json={"pending_sensor_id": str(pending_id)},
        headers=admin_headers,
    )

    response = client.post(
        "/api/v1/sensor_data",
        json={"hardware_id": "shellyhtg3-e4b3233085e8", "values": [{"type": "temperature", "value": 21}]},
        headers={"Authorization": "Bearer test-gateway-token"},
    )

    assert response.status_code == 201
    with app.app_context():
        assert get_collection("sensors").count_documents({}) == 1
        assert get_collection("sensor_data").count_documents({"sensor_id": old_id}) == 1


def test_replace_sensor_hardware_restores_removed_sensor(app, client, admin_headers):
    old_id = _insert_removed_sensor(app)
    pending_id = _insert_pending_sensor(app)

    response = client.post(
        f"/api/v1/sensors/{old_id}/replace",
        json={"pending_sensor_id": str(pending_id)},
        headers=admin_headers,
    )

    assert response.status_code == 200
    assert response.get_json()["sensor"]["status"] == "active"


def test_replace_sensor_hardware_target_pending_returns_409(app, client, admin_headers):
    target_id = _insert_pending_sensor(app)
    with app.app_context():
        other_id = get_collection("sensors").insert_one({"hardware_id": "x", "status": "pending"}).inserted_id

    response = client.post(
        f"/api/v1/sensors/{target_id}/replace",
        json={"pending_sensor_id": str(other_id)},
        headers=admin_headers,
    )

    assert response.status_code == 409


@pytest.mark.parametrize("body", [{}, {"pending_sensor_id": "nope"}, {"pending_sensor_id": None}])
def test_replace_sensor_hardware_bad_pending_id_returns_400(app, client, admin_headers, body):
    old_id = _insert_active_sensor(app)

    response = client.post(f"/api/v1/sensors/{old_id}/replace", json=body, headers=admin_headers)

    assert response.status_code == 400


def test_replace_sensor_hardware_same_id_returns_400(app, client, admin_headers):
    old_id = _insert_active_sensor(app)

    response = client.post(
        f"/api/v1/sensors/{old_id}/replace",
        json={"pending_sensor_id": str(old_id)},
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_replace_sensor_hardware_with_active_sensor_returns_400(app, client, admin_headers):
    old_id = _insert_active_sensor(app)
    other_id = _insert_active_sensor(app, hardware_id="shellyhtg3-other", name="Bed 2")

    response = client.post(
        f"/api/v1/sensors/{old_id}/replace",
        json={"pending_sensor_id": str(other_id)},
        headers=admin_headers,
    )

    assert response.status_code == 400
    with app.app_context():
        assert get_collection("sensors").count_documents({}) == 2


def test_replace_sensor_hardware_unknown_sensor_returns_404(app, client, admin_headers):
    pending_id = _insert_pending_sensor(app)

    response = client.post(
        f"/api/v1/sensors/{ObjectId()}/replace",
        json={"pending_sensor_id": str(pending_id)},
        headers=admin_headers,
    )

    assert response.status_code == 404


def test_replace_sensor_hardware_invalid_json_returns_400(app, client, admin_headers):
    old_id = _insert_active_sensor(app)

    response = client.post(
        f"/api/v1/sensors/{old_id}/replace",
        data="nope", content_type="application/json",
        headers=admin_headers,
    )

    assert response.status_code == 400


def test_replace_sensor_hardware_database_error_returns_500(app, client, monkeypatch, admin_headers):
    old_id = _insert_active_sensor(app)
    pending_id = _insert_pending_sensor(app)

    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(sensors, "get", fail)

    response = client.post(
        f"/api/v1/sensors/{old_id}/replace",
        json={"pending_sensor_id": str(pending_id)},
        headers=admin_headers,
    )

    assert response.status_code == 500
