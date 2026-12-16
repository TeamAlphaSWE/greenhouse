"""Greenhouse data retrieval for the Ask assistant, through existing
repositories/services - no LangChain or other AI-provider concerns here, so
this stays testable on its own. assistant_tools.py wraps each of these as a
tool the model can call on demand, instead of this data being pushed into
every prompt whether it's relevant or not.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.area_overview import build_overview, reading_values
from app.repositories.maps import maps as map_repository
from app.repositories.sensor_data import sensor_data as sensor_data_repository
from app.repositories.sensors import sensors as sensor_repository
from app.repositories.zones import zones as zone_repository
from app.sensor_health import sensor_health
from app.sensor_placement import find_placement_candidates

RECENT_HISTORY_HOURS = 24


def current_conditions(area_name=None, config=None):
    """Current temperature/humidity vs. target for every area, or one area by name."""
    zone_list = zone_repository.find(sort=[("name", 1)])
    sensor_list = sensor_repository.find_in_service()
    assigned = [s for s in sensor_list if s.get("area_id")]
    latest = sensor_data_repository.latest_by_sensor(
        [sensor_repository._to_object_id(s["id"]) for s in sensor_list]
    )
    latest_by_area = {s["area_id"]: latest.get(s["id"]) for s in assigned}

    now = datetime.now(timezone.utc)
    areas = [
        {"zone": zone.get("name"), **area}
        for zone in build_overview(zone_list, latest_by_area, config, now)
        for area in zone["areas"]
    ]
    if area_name:
        areas = [a for a in areas if (a.get("name") or "").lower() == area_name.lower()]
    return areas


def sensor_status(sensor_name=None, config=None):
    """Reporting state, battery, and last-seen time for sensors, or one by name."""
    sensor_list = sensor_repository.find_in_service(sort=[("name", 1)])
    if sensor_name:
        sensor_list = [s for s in sensor_list
                        if (s.get("name") or "").lower() == sensor_name.lower()]
    latest = sensor_data_repository.latest_by_sensor(
        [sensor_repository._to_object_id(s["id"]) for s in sensor_list]
    )
    return [sensor_health(s, latest.get(s["id"]), config) for s in sensor_list]


def sensor_history(sensor_name, hours=RECENT_HISTORY_HOURS, now=None, sensor=None):
    """Min/max/avg per measurement for one named sensor over a recent window.

    Returns None if no sensor has that name, or {} if it has no readings in
    the window. Pass `sensor` when the caller already has the sensor doc, to
    skip looking it up again by name.
    """
    if sensor is None:
        sensor = sensor_repository.find_one({"name": sensor_name})
    if sensor is None:
        return None

    since = (now or datetime.now(timezone.utc)) - timedelta(hours=hours)
    by_type: dict[str, list[float]] = {}
    for reading in sensor_data_repository.find_since(sensor["id"], since):
        for value in reading.get("values", []):
            by_type.setdefault(value["type"], []).append(value["value"])

    return {
        measurement: {
            "min": round(min(values), 2),
            "max": round(max(values), 2),
            "avg": round(sum(values) / len(values), 2),
        }
        for measurement, values in by_type.items()
    }


def _area_regions(zone_list, map_list):
    """{area_id: region dict (with "map_id" merged in)} for every area that's
    been drawn on a map. A region with no `id` is a filler shape and never
    linkable (see map_regions.py); a dangling region_id just drops the area
    from the result, the same as never having one."""
    region_by_id = {
        region["id"]: {**region, "map_id": map_doc["id"]}
        for map_doc in map_list
        for region in map_doc.get("regions", [])
        if region.get("id") is not None
    }
    return {
        area["id"]: region_by_id[area["region_id"]]
        for zone in zone_list
        for area in zone.get("areas", [])
        if area.get("region_id") in region_by_id
    }


def sensor_placement_candidates(config=None):
    """Areas with no active sensor, each with its nearest covered map-region
    neighbor(s) (see sensor_placement.py for the deterministic adjacency math)."""
    zone_list = zone_repository.find()
    sensor_list = sensor_repository.find()

    active_area_ids = {
        s["area_id"] for s in sensor_list
        if s.get("status") == "active" and s.get("area_id")
    }
    region_by_area_id = _area_regions(zone_list, map_repository.find())

    latest = sensor_data_repository.latest_by_sensor(
        [sensor_repository._to_object_id(s["id"]) for s in sensor_list]
    )
    reading_by_area_id = {
        s["area_id"]: reading_values(latest.get(s["id"]))
        for s in sensor_list
        if s.get("status") == "active" and s.get("area_id")
    }

    return find_placement_candidates(zone_list, active_area_ids, region_by_area_id, reading_by_area_id)
