"""API that connects to area's target_conditions in backend to update them after frontend button press"""
import requests

from api_client import BACKEND_URL, auth_headers
REPORT_TIMEOUT_SECONDS = 120

def update_thresholds(area_id, new_thresholds):
    response = requests.patch(f"{BACKEND_URL}/api/v1/areas/{area_id}/target_conditions", json=new_thresholds, headers=auth_headers(), timeout=REPORT_TIMEOUT_SECONDS)
    response.raise_for_status()
    """Return whether response went through"""
    return response.ok 