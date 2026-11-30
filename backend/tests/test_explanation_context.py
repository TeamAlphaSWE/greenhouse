from datetime import datetime, timedelta, timezone

from bson import ObjectId

from app.db import get_collection
from app.services.explanation_context import build_context

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)


def seed_zone_with_area(app, area_id, temperature_min=18, temperature_max=26):
    with app.app_context():
        get_collection("zones").insert_one({
            "name": "North",
            "areas": [{
                "id": area_id,
                "name": "Tomatoes",
                "target_conditions": {"temperature": {"min": temperature_min, "max": temperature_max}},
            }],
        })


def seed_sensor(app, area_id=None, name="Sensor A"):
    with app.app_context():
        return get_collection("sensors").insert_one({
            "name": name,
            "hardware_id": name.lower().replace(" ", "-"),
            "area_id": area_id,
        }).inserted_id


def seed_reading(app, sensor_id, at, temperature=22.0):
    with app.app_context():
        get_collection("sensor_data").insert_one({
            "sensor_id": sensor_id,
            "timestamp": at,
            "values": [{"type": "temperature", "value": temperature}],
        })


def _alert(sensor_id, area_id, value=30.0, alert_type="temperature"):
    return {
        "sensor_id": sensor_id,
        "zone_id": ObjectId(),
        "area_id": area_id,
        "type": alert_type,
        "value": value,
        "message": f"{alert_type} out of range: {value}",
        "created_at": NOW,
    }


def test_build_context_includes_zone_area_threshold_and_history(app):
    area_id = ObjectId()
    seed_zone_with_area(app, area_id)
    sensor_id = seed_sensor(app, area_id=area_id)
    seed_reading(app, sensor_id, NOW - timedelta(hours=2), temperature=24.0)

    with app.app_context():
        context = build_context(_alert(sensor_id, area_id, value=30.0), now=NOW)

    assert context["zone_name"] == "North"
    assert context["area_name"] == "Tomatoes"
    assert context["sensor_name"] == "Sensor A"
    assert context["measurement"] == "temperature"
    assert context["triggering_value"] == 30.0
    assert context["threshold"] == {"min": 18, "max": 26}
    assert context["recent_history"] == {"min": 24.0, "max": 24.0, "avg": 24.0}


def test_build_context_missing_sensor_returns_none(app):
    area_id = ObjectId()
    seed_zone_with_area(app, area_id)

    with app.app_context():
        context = build_context(_alert(ObjectId(), area_id))

    assert context is None


def test_build_context_missing_area_returns_none(app):
    sensor_id = seed_sensor(app)

    with app.app_context():
        context = build_context(_alert(sensor_id, ObjectId()))

    assert context is None


def test_build_context_handles_measurement_with_no_threshold(app):
    area_id = ObjectId()
    seed_zone_with_area(app, area_id)
    sensor_id = seed_sensor(app, area_id=area_id)

    with app.app_context():
        context = build_context(_alert(sensor_id, area_id, alert_type="humidity"), now=NOW)

    assert context["threshold"] is None
    assert context["recent_history"] is None
