"""Helpers for reading sensors and their history from the backend API."""
import pandas as pd
import requests

from api_client import BACKEND_URL, TIMEOUT_SECONDS, auth_headers


def _get(path, params=None):
    response = requests.get(f"{BACKEND_URL}{path}", params=params, headers=auth_headers(), timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def get_sensors(include_removed=False):
    params = {"include_removed": "true"} if include_removed else None
    return _get("/api/v1/sensors", params).get("sensors", [])


def get_zones():
    return _get("/api/v1/zones").get("zones", [])

def get_alerts():
    return _get("/api/v1/alerts").get("alerts", [])

def get_sensor_health():
    return _get("/api/v1/sensors/health").get("sensors", [])


def get_sensor_data(sensor_id):
    return _get(f"/api/v1/sensor_data/{sensor_id}").get("sensor_data", [])


def get_latest_sensor_data(sensor_id):
    response = requests.get(
        f"{BACKEND_URL}/api/v1/sensor_data/{sensor_id}/latest",
        headers=auth_headers(),
        timeout=TIMEOUT_SECONDS,
    )
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response.json().get("sensor_data")


def activate_sensor(sensor_id, name, area_id):
    response = requests.patch(
        f"{BACKEND_URL}/api/v1/sensors/{sensor_id}",
        json={"name": name, "area_id": area_id},
        headers=auth_headers(),
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json().get("sensor")


def _post(path, body=None):
    response = requests.post(f"{BACKEND_URL}{path}", json=body or {}, headers=auth_headers(), timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json().get("sensor")


def remove_sensor(sensor_id):
    return _post(f"/api/v1/sensors/{sensor_id}/remove")


def restore_sensor(sensor_id):
    return _post(f"/api/v1/sensors/{sensor_id}/restore")


def replace_sensor_hardware(sensor_id, pending_sensor_id):
    return _post(f"/api/v1/sensors/{sensor_id}/replace", {"pending_sensor_id": pending_sensor_id})


def readings_to_frame(readings):
    """Turn sensor_data records into one row per reading, one column per value type.

    [{"timestamp": "...", "values": [{"type": "temperature", "value": 23.4}, ...]}]
    -> DataFrame with columns Date, temperature, humidity, battery (sorted by Date)
    """
    rows = []
    for reading in readings:
        row = {"Date": reading.get("timestamp")}
        for value in reading.get("values", []):
            row[value["type"]] = value["value"]
        rows.append(row)

    frame = pd.DataFrame(rows, columns=["Date", "temperature", "humidity", "battery"])
    if frame.empty:
        return frame
    frame["Date"] = pd.to_datetime(frame["Date"], utc=True, format="ISO8601")
    return frame.sort_values("Date").reset_index(drop=True)