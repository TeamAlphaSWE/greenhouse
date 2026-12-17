from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from flask import Blueprint, current_app, request, jsonify
from datetime import datetime
from app.repositories.sensor_data import sensor_data as sensor_data_repository
from app.repositories.alerts import alerts as alerts_repository
from app.repositories.sensors import sensors as sensor_repository
from app.repositories.zones import zones as zone_repository
from app.services.report_prompt import build_messages as build_summary_messages
from app.services.temperature import CELSIUS, VALID_UNITS, resolve_temperature_placeholders
import statistics

report = Blueprint("report", __name__, url_prefix="/api/v1/report")

_summary_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="report-summary")

NO_DATA_MESSAGE = "No data for this time range can be reported, please choose another time to report on."


def _reading_value(reading, type_name):
    return next(
        (v.get("value") for v in reading.get("values", []) if v.get("type") == type_name),
        None,
    )


def _parse_range(data):
    """Returns (start_iso, end_iso, start_dt, end_dt), or raises ValueError
    with a message that's safe to return to the client as-is."""
    start = data.get("start")
    end = data.get("end")
    if not isinstance(start, str) or not isinstance(end, str):
        raise ValueError("start and end are required")
    try:
        start_dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("start and end must be valid ISO 8601 timestamps")
    if start_dt > end_dt:
        raise ValueError("start must not be after end")
    return start, end, start_dt, end_dt


def _alert_details(alert_filter):
    return [
        {"type": a["type"], "value": a["value"], "message": a["message"], "created_at": a["created_at"]}
        for a in alerts_repository.find(alert_filter, sort=[("created_at", 1)])
    ]


def _summarize(report_filter, alert_filter):
    """Temperature/humidity min/max/avg plus alert detail for one filter pair."""
    readings = sensor_data_repository.find(report_filter)
    alert_details = _alert_details(alert_filter)

    if not readings:
        return {"report": {}, "alerts": len(alert_details), "message": NO_DATA_MESSAGE}, alert_details

    temperatures = [t for t in (_reading_value(r, "temperature") for r in readings) if t is not None]
    humidities = [h for h in (_reading_value(r, "humidity") for r in readings) if h is not None]

    result = {
        "report": {
            "temperature": {
                "min": round(min(temperatures), 2) if temperatures else None,
                "max": round(max(temperatures), 2) if temperatures else None,
                "avg": round(statistics.mean(temperatures), 2) if temperatures else None,
            },
            "humidity": {
                "min": round(min(humidities), 2) if humidities else None,
                "max": round(max(humidities), 2) if humidities else None,
                "avg": round(statistics.mean(humidities), 2) if humidities else None,
            },
        },
        "alerts": len(alert_details),
    }
    return result, alert_details


def _sensor_ids_in_zone(zone_oid):
    return [
        sensor_repository._to_object_id(s["id"])
        for s in sensor_repository.find({"zone_id": zone_oid})
    ]


def _generate_summary(context, alert_details, has_data, temperature_unit):
    """Fed the same data the response itself carries, plus the alert detail,
    so there's nothing extra to keep in sync. Returns None - never an error
    - when there's nothing to summarize or the provider fails: the report's
    own data must never depend on the AI service (see #260)."""
    if not has_data and not alert_details:
        return None

    ai_service = current_app.extensions.get("ai_service")
    if ai_service is None:
        return None

    deadline = current_app.config.get("REPORT_SUMMARY_DEADLINE_SECONDS", 8)
    messages = build_summary_messages({**context, "alert_details": alert_details})
    future = _summary_executor.submit(ai_service.invoke, messages)
    try:
        text = future.result(timeout=deadline)
    except FutureTimeoutError:
        future.cancel()
        current_app.logger.warning("Report summary missed its %ss deadline", deadline)
        return None
    except RuntimeError:
        current_app.logger.exception("Failed to generate report summary")
        return None
    return resolve_temperature_placeholders(text, temperature_unit)


@report.post("")
def generate_report():
    """Collect data once report_api from frontend sends it to backend"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON"}), 400

    try:
        start, end, start_dt, end_dt = _parse_range(data)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    temperature_unit = data.get("temperature_unit", CELSIUS)
    if temperature_unit not in VALID_UNITS:
        return jsonify({"error": "temperature_unit must be '°C' or '°F'"}), 400

    include_ai_summary = data.get("include_ai_summary", True)
    if not isinstance(include_ai_summary, bool):
        return jsonify({"error": "include_ai_summary must be a boolean"}), 400

    time_filter = {"$gte": start_dt, "$lte": end_dt}
    period = {"start": start, "end": end}

    zone_info = data.get('zone')
    sensor_info = data.get('sensor')
    zone_info = zone_info.get("id") if isinstance(zone_info, dict) else zone_info
    sensor_info = sensor_info.get("id") if isinstance(sensor_info, dict) else sensor_info
    zone_oid = zone_repository._to_object_id(zone_info) if zone_info and zone_info != "All" else None
    sensor_oid = sensor_repository._to_object_id(sensor_info) if sensor_info and sensor_info != "All" else None

    try:
        """A specific sensor is the most precise filter there is."""
        if sensor_oid is not None:
            area = {"zone": zone_info, "sensor": sensor_info}
            result, alert_details = _summarize(
                {"timestamp": time_filter, "sensor_id": sensor_oid},
                {"created_at": time_filter, "sensor_id": sensor_oid},
            )
            ai_summary = _generate_summary(
                {"period": period, "area": area, **result}, alert_details, bool(result["report"]), temperature_unit
            ) if include_ai_summary else None
            return jsonify({
                "period": period,
                "area": area,
                **result,
                "ai_summary": ai_summary,
            }), 200

        if sensor_info == "All" and zone_oid is None:
            breakdown = []
            all_alert_details = []
            has_data = False
            for sensor in sensor_repository.find({"status": "active"}, sort=[("name", 1)]):
                this_sensor_oid = sensor_repository._to_object_id(sensor["id"])
                result, alert_details = _summarize(
                    {"timestamp": time_filter, "sensor_id": this_sensor_oid},
                    {"created_at": time_filter, "sensor_id": this_sensor_oid},
                )
                breakdown.append({"sensor": sensor["id"], "sensor_name": sensor.get("name"), **result})
                has_data = has_data or bool(result["report"])
                all_alert_details.extend(
                    {**detail, "sensor_name": sensor.get("name")} for detail in alert_details
                )

            ai_summary = _generate_summary(
                {"period": period, "sensors": breakdown}, all_alert_details, has_data, temperature_unit
            ) if include_ai_summary else None
            return jsonify({"period": period, "sensors": breakdown, "ai_summary": ai_summary}), 200

        """A specific zone: sensor_data has no zone_id of its own, so go
        through the sensors assigned to that zone instead."""
        if zone_oid is not None:
            area = {"zone": zone_info, "sensor": sensor_info}
            result, alert_details = _summarize(
                {"timestamp": time_filter, "sensor_id": {"$in": _sensor_ids_in_zone(zone_oid)}},
                {"created_at": time_filter, "zone_id": zone_oid},
            )
            ai_summary = _generate_summary(
                {"period": period, "area": area, **result}, alert_details, bool(result["report"]), temperature_unit
            ) if include_ai_summary else None
            return jsonify({
                "period": period,
                "area": area,
                **result,
                "ai_summary": ai_summary,
            }), 200

        """Neither picked ("All"): pooling every sensor in the greenhouse into
        one number hides which zone actually has a problem, so report one
        summary per zone instead."""
        breakdown = []
        all_alert_details = []
        has_data = False
        for zone in zone_repository.find():
            this_zone_oid = zone_repository._to_object_id(zone["id"])
            result, alert_details = _summarize(
                {"timestamp": time_filter, "sensor_id": {"$in": _sensor_ids_in_zone(this_zone_oid)}},
                {"created_at": time_filter, "zone_id": this_zone_oid},
            )
            breakdown.append({"zone": zone["id"], "zone_name": zone.get("name"), **result})
            has_data = has_data or bool(result["report"])
            all_alert_details.extend(
                {**detail, "zone_name": zone.get("name")} for detail in alert_details
            )

        ai_summary = _generate_summary(
            {"period": period, "zones": breakdown}, all_alert_details, has_data, temperature_unit
        ) if include_ai_summary else None
        return jsonify({
            "period": period,
            "zones": breakdown,
            "ai_summary": ai_summary,
        }), 200
    except Exception as e:
        return jsonify({"error": f"Server error: {str(e)}"}), 500
