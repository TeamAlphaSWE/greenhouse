from app.sensor_placement import find_placement_candidates


def zone(name, *areas):
    return {"id": f"zone-{name}", "name": name, "areas": list(areas)}


def area(area_id, name):
    return {"id": area_id, "name": name, "target_conditions": {"temperature": {"min": 18, "max": 26}}}


def region(x, y, w, h, map_id="map-1"):
    return {"x": x, "y": y, "w": w, "h": h, "map_id": map_id}


def test_covered_area_is_not_a_candidate():
    zones = [zone("North", area("a1", "Tomatoes"))]

    candidates = find_placement_candidates(zones, {"a1"}, {"a1": region(0, 0, 0.1, 0.1)}, {})

    assert candidates == []


def test_gap_with_no_region_is_flagged_without_crashing():
    zones = [zone("North", area("a1", "Tomatoes"))]

    candidates = find_placement_candidates(zones, set(), {}, {})

    assert candidates == [{
        "area_id": "a1",
        "area_name": "Tomatoes",
        "zone_name": "North",
        "region_assigned": False,
        "neighbors": [],
    }]


def test_gap_with_region_but_no_covered_area_on_same_map_has_no_neighbors():
    zones = [zone("North", area("a1", "Tomatoes"))]

    candidates = find_placement_candidates(zones, set(), {"a1": region(0, 0, 0.1, 0.1)}, {})

    assert candidates[0]["region_assigned"] is True
    assert candidates[0]["neighbors"] == []


def test_gap_ranks_nearest_covered_neighbor_first():
    zones = [zone("North",
        area("gap", "Peppers"),
        area("near", "Tomatoes"),
        area("far", "Cucumbers"),
    )]
    regions = {
        "gap": region(0, 0, 0.1, 0.1),
        "near": region(0.1, 0, 0.1, 0.1),
        "far": region(0.9, 0.9, 0.1, 0.1),
    }
    readings = {
        "near": {"temperature": 22.0, "humidity": 50.0},
        "far": {"temperature": 30.0, "humidity": 40.0},
    }

    candidates = find_placement_candidates(zones, {"near", "far"}, regions, readings)

    [gap] = candidates
    assert [n["area_id"] for n in gap["neighbors"]] == ["near", "far"]
    assert gap["neighbors"][0]["current_reading"] == {"temperature": 22.0, "humidity": 50.0}
    assert gap["neighbors"][0]["target_conditions"] == {"temperature": {"min": 18, "max": 26}}
    assert gap["neighbors"][0]["distance"] < gap["neighbors"][1]["distance"]


def test_neighbors_on_a_different_map_are_ignored():
    zones = [zone("North", area("gap", "Peppers"), area("other_map", "Cucumbers"))]
    regions = {
        "gap": region(0, 0, 0.1, 0.1, map_id="map-1"),
        "other_map": region(0, 0, 0.1, 0.1, map_id="map-2"),
    }

    candidates = find_placement_candidates(zones, {"other_map"}, regions, {})

    assert candidates[0]["neighbors"] == []


def test_only_nearest_three_neighbors_are_returned():
    zones = [zone("North", area("gap", "Gap"), *[
        area(f"covered-{i}", f"Area {i}") for i in range(5)
    ])]
    regions = {"gap": region(0, 0, 0.01, 0.01)}
    regions.update({
        f"covered-{i}": region(0.1 * (i + 1), 0, 0.01, 0.01) for i in range(5)
    })
    covered_ids = {f"covered-{i}" for i in range(5)}

    candidates = find_placement_candidates(zones, covered_ids, regions, {})

    assert len(candidates[0]["neighbors"]) == 3
    assert [n["area_id"] for n in candidates[0]["neighbors"]] == ["covered-0", "covered-1", "covered-2"]
