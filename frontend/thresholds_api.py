"""API that connects to area's target_conditions to update them after frontend button press"""
import requests

from api_client import BACKEND_URL, auth_headers
REPORT_TIMEOUT_SECONDS = 120

def update_thresholds(area_id, new_thresholds):
    data = {
        "Area_id" : area_id,
        "new_thresholds" : new_thresholds
    }

    response = requests.patch(f"{BACKEND_URL}/api/v1/areas/<id>/target_conditions", json=data, headers=auth_headers(), timeout=REPORT_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()