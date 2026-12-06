"""Deterministic sensor-coverage gap detection and map-region adjacency, for
recommending where to add the next sensor. Which gap matters most is left to
the model (assistant_context.py exposes this to Sprout); adjacency itself
never is - it's always computed here from each region's map x/y/w/h, the
same coordinates map_regions.py joins for the dashboard's floor plan view.
"""
from __future__ import annotations

NEAREST_NEIGHBORS = 3


def _center(region):
    return (region["x"] + region["w"] / 2, region["y"] + region["h"] / 2)


def _distance(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def find_placement_candidates(zones, active_area_ids, region_by_area_id, reading_by_area_id):
    """zones: GET /api/v1/zones shape. active_area_ids: ids of areas with an
    active sensor. region_by_area_id: {area_id: region dict, with "map_id"
    merged in} for areas drawn on a map. reading_by_area_id: {area_id:
    {"temperature":, "humidity":}}, covered areas only.

    One entry per area with no active sensor: {"area_id", "area_name",
    "zone_name", "region_assigned", "neighbors"}. region_assigned is False
    when the area hasn't been drawn on any map yet, so adjacency can't be
    computed (neighbors is then always empty). Otherwise neighbors holds the
    nearest covered area(s) that share its map, nearest first - empty if
    nothing covered shares that map - each carrying that neighbor's
    target_conditions and current_reading.
    """
    covered = [
        {
            "area_id": area["id"],
            "area_name": area.get("name"),
            "zone_name": zone.get("name"),
            "target_conditions": area.get("target_conditions", {}),
            "current_reading": reading_by_area_id.get(area["id"], {}),
            "region": region_by_area_id[area["id"]],
        }
        for zone in zones
        for area in zone.get("areas", [])
        if area["id"] in active_area_ids and area["id"] in region_by_area_id
    ]

    candidates = []
    for zone in zones:
        for area in zone.get("areas", []):
            if area["id"] in active_area_ids:
                continue

            region = region_by_area_id.get(area["id"])
            entry = {
                "area_id": area["id"],
                "area_name": area.get("name"),
                "zone_name": zone.get("name"),
                "region_assigned": region is not None,
                "neighbors": [],
            }
            if region is not None:
                center = _center(region)
                ranked = sorted(
                    (c for c in covered if c["region"]["map_id"] == region["map_id"]),
                    key=lambda c: _distance(center, _center(c["region"])),
                )[:NEAREST_NEIGHBORS]
                entry["neighbors"] = [
                    {
                        "area_id": n["area_id"],
                        "area_name": n["area_name"],
                        "zone_name": n["zone_name"],
                        "distance": round(_distance(center, _center(n["region"])), 4),
                        "target_conditions": n["target_conditions"],
                        "current_reading": n["current_reading"],
                    }
                    for n in ranked
                ]
            candidates.append(entry)

    return candidates
