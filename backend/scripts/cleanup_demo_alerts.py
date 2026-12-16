"""Removes every alert/reading created by create_demo_alert.py, in case ids
from individual runs got lost across a demo session.

Matches on the same synthetic signature create_demo_alert.py always uses: a
temperature alert whose value is exactly its area's target_conditions.max + 5,
created in the last 24 hours. That combination is specific enough not to
catch a real alert, which wouldn't coincidentally land on that exact offset.

Usage:
    python -m scripts.cleanup_demo_alerts            # dry run, lists matches
    python -m scripts.cleanup_demo_alerts --delete   # actually deletes them
"""
import sys
from datetime import datetime, timedelta, timezone

from app import create_app
from app.repositories.alerts import alerts as alert_repository
from app.repositories.sensor_data import sensor_data as sensor_data_repository
from app.repositories.sensors import sensors as sensor_repository
from app.repositories.zones import zones as zone_repository

LOOKBACK = timedelta(hours=24)
DEMO_OFFSET = 5


def _area_max_by_id(zones):
    return {
        area["id"]: area.get("target_conditions", {}).get("temperature", {}).get("max")
        for zone in zones for area in zone["areas"]
    }


def find_demo_alerts(app):
    with app.app_context():
        since = datetime.now(timezone.utc) - LOOKBACK
        zones = zone_repository.find()
        max_by_area = _area_max_by_id(zones)

        candidates = alert_repository.find(
            {"type": "temperature", "created_at": {"$gte": since}}
        )
        matches = []
        for alert in candidates:
            area_max = max_by_area.get(alert["area_id"])
            if area_max is not None and alert["value"] == area_max + DEMO_OFFSET:
                matches.append(alert)
        return matches


def cleanup(app, do_delete):
    matches = find_demo_alerts(app)
    if not matches:
        print("No demo alerts found.")
        return

    with app.app_context():
        for alert in matches:
            sensor_id_str = str(alert["sensor_id"])
            # A synthetic reading has exactly one value (temperature only) -
            # a real reading always carries temperature+humidity+battery
            # together, so this can't accidentally match real sensor history
            # (unlike matching on value alone, which also catches real
            # readings whose humidity/battery happens to equal the same number).
            readings = sensor_data_repository.find({
                "sensor_id": alert["sensor_id"],
                "values": [{"type": "temperature", "value": alert["value"]}],
            })
            print(f"Alert {alert['id']} (sensor {sensor_id_str}, value {alert['value']}, "
                  f"created {alert['created_at']}) - {len(readings)} matching reading(s)")

            if do_delete:
                alert_repository.delete(alert["id"])
                for reading in readings:
                    sensor_data_repository.delete(reading["id"])

        if do_delete:
            print(f"Deleted {len(matches)} demo alert(s) and their readings.")
        else:
            print(f"{len(matches)} demo alert(s) found. Re-run with --delete to remove them.")


if __name__ == "__main__":
    cleanup(create_app(), do_delete="--delete" in sys.argv)
