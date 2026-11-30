from datetime import datetime, timezone
from unittest.mock import MagicMock

from bson import ObjectId

from app.db import get_collection
from scripts.explain_alerts import run


def seed_context(app, area_id, sensor_name="Sensor A"):
    with app.app_context():
        get_collection("zones").insert_one({
            "name": "North",
            "areas": [{
                "id": area_id,
                "name": "Tomatoes",
                "target_conditions": {"temperature": {"min": 18, "max": 26}},
            }],
        })
        return get_collection("sensors").insert_one({
            "name": sensor_name,
            "hardware_id": sensor_name.lower().replace(" ", "-"),
            "area_id": area_id,
        }).inserted_id


def _alert(sensor_id, area_id, created_at, value=30.0, explanation_status=None):
    doc = {
        "sensor_id": sensor_id,
        "zone_id": ObjectId(),
        "area_id": area_id,
        "type": "temperature",
        "value": value,
        "message": f"temperature out of range: {value}",
        "created_at": created_at,
    }
    if explanation_status is not None:
        doc["explanation_status"] = explanation_status
    return doc


def _mock_ai_service(app, monkeypatch, answer="- a possible cause", side_effect=None):
    mock_service = MagicMock()
    if side_effect is not None:
        mock_service.invoke.side_effect = side_effect
    else:
        mock_service.invoke.return_value = answer
    monkeypatch.setitem(app.extensions, "ai_service", mock_service)
    return mock_service


def test_nothing_pending_skips_ai_service(app, monkeypatch):
    mock_service = _mock_ai_service(app, monkeypatch)

    run(app)

    mock_service.invoke.assert_not_called()


def test_generates_explanation_and_marks_complete(app, monkeypatch):
    area_id = ObjectId()
    sensor_id = seed_context(app, area_id)
    with app.app_context():
        get_collection("alerts").insert_one(
            _alert(sensor_id, area_id, datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc))
        )
    mock_service = _mock_ai_service(
        app, monkeypatch, answer="- Heater may be stuck on\n- Direct sun exposure at midday"
    )

    run(app)

    mock_service.invoke.assert_called_once()
    with app.app_context():
        alert = get_collection("alerts").find_one({})
        assert alert["explanation_status"] == "complete"
        assert alert["explanation"] == "- Heater may be stuck on\n- Direct sun exposure at midday"


def test_repeated_alert_within_cooldown_is_skipped(app, monkeypatch):
    area_id = ObjectId()
    sensor_id = seed_context(app, area_id)
    app.config["ALERT_EXPLANATION_COOLDOWN_MINUTES"] = 60
    with app.app_context():
        get_collection("alerts").insert_many([
            _alert(sensor_id, area_id, datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc),
                   value=30.0, explanation_status="complete"),
            _alert(sensor_id, area_id, datetime(2026, 11, 1, 12, 10, tzinfo=timezone.utc), value=31.0),
        ])
    mock_service = _mock_ai_service(app, monkeypatch)

    run(app)

    mock_service.invoke.assert_not_called()
    with app.app_context():
        pending = get_collection("alerts").find_one({"value": 31.0})
        assert pending["explanation_status"] == "skipped"
        assert "explanation" not in pending


def test_repeated_alert_after_cooldown_generates_new_explanation(app, monkeypatch):
    area_id = ObjectId()
    sensor_id = seed_context(app, area_id)
    app.config["ALERT_EXPLANATION_COOLDOWN_MINUTES"] = 60
    with app.app_context():
        get_collection("alerts").insert_many([
            _alert(sensor_id, area_id, datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc),
                   value=30.0, explanation_status="complete"),
            _alert(sensor_id, area_id, datetime(2026, 11, 1, 14, 0, tzinfo=timezone.utc), value=31.0),
        ])
    mock_service = _mock_ai_service(app, monkeypatch)

    run(app)

    mock_service.invoke.assert_called_once()
    with app.app_context():
        alert = get_collection("alerts").find_one({"value": 31.0})
        assert alert["explanation_status"] == "complete"


def test_ai_failure_marks_failed_and_does_not_raise(app, monkeypatch):
    area_id = ObjectId()
    sensor_id = seed_context(app, area_id)
    with app.app_context():
        get_collection("alerts").insert_one(
            _alert(sensor_id, area_id, datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc))
        )
    _mock_ai_service(app, monkeypatch, side_effect=RuntimeError("LLM provider is unavailable"))

    run(app)

    with app.app_context():
        alert = get_collection("alerts").find_one({})
        assert alert["explanation_status"] == "failed"
        assert "explanation" not in alert


def test_missing_context_marks_failed_without_calling_ai_service(app, monkeypatch):
    with app.app_context():
        get_collection("alerts").insert_one(
            _alert(ObjectId(), ObjectId(), datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc))
        )
    mock_service = _mock_ai_service(app, monkeypatch)

    run(app)

    mock_service.invoke.assert_not_called()
    with app.app_context():
        alert = get_collection("alerts").find_one({})
        assert alert["explanation_status"] == "failed"


def test_ai_service_unconfigured_leaves_alerts_unexplained(app, monkeypatch):
    area_id = ObjectId()
    sensor_id = seed_context(app, area_id)
    with app.app_context():
        get_collection("alerts").insert_one(
            _alert(sensor_id, area_id, datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc))
        )
    monkeypatch.setitem(app.extensions, "ai_service", None)

    run(app)

    with app.app_context():
        alert = get_collection("alerts").find_one({})
        assert "explanation_status" not in alert
