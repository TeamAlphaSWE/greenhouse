"""Creates a synthetic out-of-range temperature reading on a real active
sensor, for demos. Goes through the same path a real sensor would
(sensor_data.py's _check_alerts), so it lights up both the dashboard map
(area_overview.py colors areas from the latest sensor_data reading, not the
alerts collection) and the Alerts page, AI explanation included.

Usage:
    python -m scripts.create_demo_alert                          # create one
    python -m scripts.create_demo_alert --delete <reading_id> <alert_id>  # remove it
"""
import logging
import sys

from app import create_app
from app.repositories.alerts import alerts as alert_repository
from app.repositories.sensor_data import sensor_data as sensor_data_repository
from app.repositories.sensors import sensors as sensor_repository
from app.repositories.zones import zones as zone_repository
from app.routes.sensor_data import _check_alerts

logger = logging.getLogger(__name__)


def _pick_target():
    sensor = sensor_repository.find_one({"status": "active", "area_id": {"$ne": None}})
    if sensor is None:
        return None

    zone = zone_repository.find_by_area_id(sensor["area_id"])
    if zone is None:
        return None

    area = next((a for a in zone["areas"] if a.get("id") == sensor["area_id"]), None)
    if area is None:
        return None

    thresholds = area.get("target_conditions", {}).get("temperature", {})
    if thresholds.get("min") is None or thresholds.get("max") is None:
        return None

    return sensor, zone, area, thresholds["max"] + 5


def create_demo_alert(app):
    with app.app_context():
        target = _pick_target()
        if target is None:
            print("No active sensor with a zone/area and a temperature max configured.")
            return

        sensor, zone, area, value = target
        values = [{"type": "temperature", "value": value}]
        reading = sensor_data_repository.create_reading(sensor["id"], values)

        try:
            _check_alerts(sensor, values)
        except Exception:
            logger.exception("Failed to check/create demo alert")
            return

        alerts_for_sensor = alert_repository.find(
            {"sensor_id": sensor_repository._to_object_id(sensor["id"]), "type": "temperature"},
            sort=[("created_at", -1)], limit=1,
        )
        alert = alerts_for_sensor[0] if alerts_for_sensor else None

        print(
            f"Posted temperature={value} for sensor '{sensor.get('name') or sensor['hardware_id']}' "
            f"on zone '{zone['name']}', area '{area['name']}' (reading {reading['id']})."
        )
        if alert:
            print(f"Alert created: {alert['id']}")
        else:
            print("No alert was created - alerts may be disabled in Settings. Check manually.")
        print("To remove it after the demo, run:")
        print(f"    python -m scripts.create_demo_alert --delete {reading['id']} {alert['id'] if alert else '<none>'}")


def delete_demo_alert(app, reading_id, alert_id):
    with app.app_context():
        if sensor_data_repository.delete(reading_id):
            print(f"Deleted reading {reading_id}.")
        else:
            print(f"No reading found with id {reading_id}.")

        if alert_id and alert_id != "<none>":
            if alert_repository.delete(alert_id):
                print(f"Deleted alert {alert_id}.")
            else:
                print(f"No alert found with id {alert_id}.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) == 4 and sys.argv[1] == "--delete":
        delete_demo_alert(create_app(), sys.argv[2], sys.argv[3])
    else:
        create_demo_alert(create_app())
