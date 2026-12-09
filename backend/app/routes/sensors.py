from datetime import datetime, timezone

from bson import ObjectId
from flask import Blueprint, current_app, g, jsonify, request
from pymongo.errors import PyMongoError

from app.auth import require_auth
from app.repositories.sensor_data import sensor_data as sensor_data_repository
from app.repositories.sensors import sensors as sensor_repository
from app.repositories.zones import zones as zone_repository
from app.sensor_health import sensor_health, summarize

sensors = Blueprint("sensors", __name__, url_prefix="/api/v1/sensors")


@sensors.get("")
def list_sensors():
    find = sensor_repository.find
    if request.args.get("include_removed") != "true":
        find = sensor_repository.find_in_service

    try:
        sensor_list = find(sort=[("name", 1)])
    except PyMongoError:
        current_app.logger.exception("Failed to load sensors")
        return jsonify({"error": "Unexpected server error"}), 500

    return jsonify({
        "sensors": sensor_list,
        "total": len(sensor_list),
    })


@sensors.get("/health")
def get_sensor_health():
    query = {}
    zone_id = request.args.get("zone_id")
    if zone_id is not None:
        if not ObjectId.is_valid(zone_id):
            return jsonify({"error": "Invalid zone_id"}), 400
        query["zone_id"] = ObjectId(zone_id)

    try:
        sensor_list = sensor_repository.find_in_service(query, sort=[("name", 1)])
        latest = sensor_data_repository.latest_by_sensor(
            [ObjectId(s["id"]) for s in sensor_list]
        )
    except PyMongoError:
        current_app.logger.exception("Failed to load sensor health")
        return jsonify({"error": "Unexpected server error"}), 500

    health = [sensor_health(s, latest.get(s["id"]), current_app.config) for s in sensor_list]

    return jsonify({
        "summary": summarize(health),
        "sensors": health,
        "total": len(health),
    })


@sensors.patch("/<sensor_id>")
@require_auth
def activate_sensor(sensor_id):
    if g.user.get("admin") is not True:
        return jsonify({"error": "Admin access required"}), 403

    if sensor_repository._to_object_id(sensor_id) is None:
        return jsonify({"error": "Invalid sensor id"}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON"}), 400

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "name is required"}), 400

    area_oid = zone_repository._to_object_id(data.get("area_id"))
    if area_oid is None:
        return jsonify({"error": "area_id is required"}), 400

    try:
        sensor = sensor_repository.get(sensor_id)
        if sensor is None:
            return jsonify({"error": "Sensor not found"}), 404

        zone = zone_repository.find_by_area_id(area_oid)
        if zone is None:
            return jsonify({"error": "area_id does not match any zone's area"}), 400

        updated = sensor_repository.update(sensor_id, {
            "name": name.strip(),
            "area_id": area_oid,
            "zone_id": zone_repository._to_object_id(zone["id"]),
            "status": "active",
            "updated_at": datetime.now(timezone.utc),
        })
    except PyMongoError:
        current_app.logger.exception("Failed to activate sensor")
        return jsonify({"error": "Unexpected server error"}), 500

    return jsonify({"sensor": updated})


@sensors.post("/<sensor_id>/remove")
@require_auth
def remove_sensor(sensor_id):
    error = _check_admin_and_id(sensor_id)
    if error:
        return error

    try:
        sensor = sensor_repository.get(sensor_id)
        if sensor is None:
            return jsonify({"error": "Sensor not found"}), 404
        if sensor.get("status") == "removed":
            return jsonify({"error": "Sensor is already removed"}), 409

        updated = sensor_repository.update(sensor_id, {
            "status": "removed",
            "updated_at": datetime.now(timezone.utc),
        })
    except PyMongoError:
        current_app.logger.exception("Failed to remove sensor")
        return jsonify({"error": "Unexpected server error"}), 500

    return jsonify({"sensor": updated})


@sensors.post("/<sensor_id>/restore")
@require_auth
def restore_sensor(sensor_id):
    error = _check_admin_and_id(sensor_id)
    if error:
        return error

    try:
        sensor = sensor_repository.get(sensor_id)
        if sensor is None:
            return jsonify({"error": "Sensor not found"}), 404
        if sensor.get("status") != "removed":
            return jsonify({"error": "Sensor is not removed"}), 409

        updated = sensor_repository.update(sensor_id, {
            "status": "active" if sensor.get("area_id") else "pending",
            "updated_at": datetime.now(timezone.utc),
        })
    except PyMongoError:
        current_app.logger.exception("Failed to restore sensor")
        return jsonify({"error": "Unexpected server error"}), 500

    return jsonify({"sensor": updated})


@sensors.post("/<sensor_id>/replace")
@require_auth
def replace_sensor_hardware(sensor_id):
    error = _check_admin_and_id(sensor_id)
    if error:
        return error

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON"}), 400

    pending_id = data.get("pending_sensor_id")
    if sensor_repository._to_object_id(pending_id) is None:
        return jsonify({"error": "pending_sensor_id is required"}), 400
    if pending_id == sensor_id:
        return jsonify({"error": "pending_sensor_id must be a different sensor"}), 400

    try:
        sensor = sensor_repository.get(sensor_id)
        if sensor is None:
            return jsonify({"error": "Sensor not found"}), 404
        if not sensor.get("area_id"):
            return jsonify({"error": "Only an activated sensor can get new hardware"}), 409

        pending = sensor_repository.get(pending_id)
        if pending is None or pending.get("status") != "pending":
            return jsonify({"error": "pending_sensor_id must be a pending sensor"}), 400

        moved = sensor_data_repository.move_readings(pending_id, sensor_id)
        sensor_repository.delete(pending_id)
        updated = sensor_repository.update(sensor_id, {
            "hardware_id": pending["hardware_id"],
            "status": "active",
            "updated_at": datetime.now(timezone.utc),
        })
    except PyMongoError:
        current_app.logger.exception("Failed to replace sensor hardware")
        return jsonify({"error": "Unexpected server error"}), 500

    return jsonify({"sensor": updated, "readings_moved": moved})


def _check_admin_and_id(sensor_id):
    if g.user.get("admin") is not True:
        return jsonify({"error": "Admin access required"}), 403
    if sensor_repository._to_object_id(sensor_id) is None:
        return jsonify({"error": "Invalid sensor id"}), 400
    return None
