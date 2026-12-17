"""Turn alert records from the backend into the text shown on the Alert page."""
from datetime import datetime, timedelta, timezone

UNITS = {"temperature": "°C", "humidity": "%"}
DETAIL_UNITS = {"temperature": "°C", "humidity": " percentage points"}


def alert_zone_context(alert, zones, sensors=None):
    """Return the alert's zone name and configured limits."""
    def same_id(left, right):
        """Compare non-null IDs consistently even when their types differ."""
        return left is not None and right is not None and str(left) == str(right)

    zone = next((z for z in zones if same_id(z.get("id"), alert.get("zone_id"))), None)
    area = None

    # Look up the area within the alert's zone when that zone is available.
    if zone:
        area = next((a for a in zone.get("areas", []) if same_id(a.get("id"), alert.get("area_id"))), None)

    # Search all zones when the alert's area is not found under its referenced zone.
    if area is None and alert.get("area_id") is not None:
        for candidate in zones:
            area = next(
                (a for a in candidate.get("areas", []) if same_id(a.get("id"), alert.get("area_id"))),
                None,
            )
            if area is not None:
                zone = candidate
                break

    # Use sensor metadata to recover missing zone or area context.
    if sensors and (zone is None or not zone.get("name") or area is None):
        sensor = next((s for s in sensors if same_id(s.get("id"), alert.get("sensor_id"))), None)
        # A matching sensor can provide an alternate zone and area reference.
        if sensor:
            sensor_zone = next(
                (z for z in zones if same_id(z.get("id"), sensor.get("zone_id"))),
                None,
            )
            sensor_area_id = sensor.get("area_id")

            # Search across zones if the sensor identifies an area not yet resolved.
            if area is None and sensor_area_id is not None:
                for candidate in zones:
                    area = next(
                        (a for a in candidate.get("areas", []) if same_id(a.get("id"), sensor_area_id)),
                        None,
                    )
                    if area is not None:
                        zone = candidate
                        break
            # Prefer the sensor's zone when the alert's zone is missing or unnamed.
            if sensor_zone and (zone is None or not zone.get("name")):
                zone = sensor_zone
            # If the area was not found globally, try the resolved zone.
            if area is None and zone:
                area = next(
                    (a for a in zone.get("areas", []) if same_id(a.get("id"), sensor_area_id)),
                    None,
                )

    zone_name = (
        (zone.get("name") if zone else None)
        or alert.get("zone_name")
        or "Unknown zone"
    )
    limits = (area or {}).get("target_conditions", {}).get(alert.get("type", ""), {})
    return zone_name, limits


def alert_status(alert, now=None):
    """Return Old after 48 hours; otherwise return Active."""
    created_at = alert.get("created_at")

    # Parse ISO-formatted timestamps while treating malformed values as unavailable.
    if isinstance(created_at, str):
        try:
            created_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError:
            created_at = None
    # Age-based status is only possible when the alert has a valid datetime.
    if isinstance(created_at, datetime):
        # Treat timestamps without timezone information as UTC.
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        now = now or datetime.now(timezone.utc)

        # Normalize a supplied comparison time to UTC as well.
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        # Mark the alert old once at least 48 hours have elapsed.
        if now - created_at.astimezone(timezone.utc) >= timedelta(days=2):
            return "Old"
    return "Active"


def describe_alert(alert, zones):
    """Return the text for one alert card.

    {"title", "message", "detail", "direction", "value", "difference"}
    direction is "above", "below", or None when the limit can't be found.

    zones is the list from GET /api/v1/zones. The limit comes from the area's
    target_conditions. If the area or its limits can't be found, detail falls
    back to the message the backend saved with the alert.
    """
    alert_type = alert.get("type", "")
    label = alert_type.capitalize()
    unit = UNITS.get(alert_type, "")
    detail_unit = DETAIL_UNITS.get(alert_type, "")

    zone = next((z for z in zones if z.get("id") == alert.get("zone_id")), None)
    zone_name = zone.get("name", "Unknown zone") if zone else "Unknown zone"

    area = None
    if zone:
        area = next((a for a in zone.get("areas", []) if a.get("id") == alert.get("area_id")), None)
    limits = (area or {}).get("target_conditions", {}).get(alert_type, {})

    value = alert.get("value")
    low, high = limits.get("min"), limits.get("max")

    if high is not None and value > high:
        direction = "above"
        difference = f"+{value - high:g}{unit}"
        message = f"{label} is too high"
        detail = f"{label} was {value - high:g}{detail_unit} above the limit"
    elif low is not None and value < low:
        direction = "below"
        difference = f"-{low - value:g}{unit}"
        message = f"{label} is too low"
        detail = f"{label} was {low - value:g}{detail_unit} below the limit"
    else:
        direction = None
        difference = None
        message = f"{label} was out of range"
        detail = alert.get("message", "")

    return {
        "title": f"{zone_name} - {label} Alert",
        "message": message,
        "detail": detail,
        "direction": direction,
        "value": f"{value:g}{unit}",
        "difference": difference,
    }
