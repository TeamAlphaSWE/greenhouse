"""Report takes key values for parameters to generate reports later"""
import os
import requests
from api_client import BACKEND_URL, auth_headers
from units import temperature_unit

REPORT_TIMEOUT_SECONDS = 120

"""Takes date (start & end range) and zone/sensor as input and grab data using respective filter options"""
def print_report(start = None, end = None, zone = None, sensor = None, include_ai_summary = True):
    data = {
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
        "temperature_unit": temperature_unit(),
        "include_ai_summary": include_ai_summary,
    }

    """select depending on what user selected in zone/sensor filter"""
    if zone:
        data['zone'] = zone
    if sensor:
        data['sensor'] = sensor

    response = requests.post(f"{BACKEND_URL}/api/v1/report", json=data, headers=auth_headers(), timeout=REPORT_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()