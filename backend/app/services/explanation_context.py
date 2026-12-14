"""Gathers the data an alert explanation is grounded in: the triggering
reading, the threshold it broke, the zone/area it's in, and recent history
for that sensor and measurement - reusing the Ask assistant's own
sensor_history() rather than re-deriving stats.
"""
from __future__ import annotations

from app.repositories.sensors import sensors as sensor_repository
from app.repositories.zones import zones as zone_repository
from app.services.assistant_context import sensor_history

RECENT_HISTORY_HOURS = 24


def build_context(alert, now=None):
    """Returns None if the alert's sensor, zone, or area can no longer be found."""
    sensor = sensor_repository.get(str(alert["sensor_id"]))
    if sensor is None:
        return None

    zone = zone_repository.find_by_area_id(alert["area_id"])
    if zone is None:
        return None
    area = next((a for a in zone["areas"] if a.get("id") == alert["area_id"]), None)
    if area is None:
        return None

    history = sensor_history(
        sensor.get("name"),
        hours=RECENT_HISTORY_HOURS,
        now=now,
        sensor=sensor,
    ) or {}

    return {
        "zone_name": zone.get("name"),
        "area_name": area.get("name"),
        "sensor_name": sensor.get("name") or sensor.get("hardware_id"),
        "measurement": alert["type"],
        "triggering_value": alert["value"],
        "threshold": area.get("target_conditions", {}).get(alert["type"]),
        "recent_history": history.get(alert["type"]),
    }
