import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import timedelta

from flask import current_app

from app.repositories.alerts import alerts as alert_repository
from app.services.explanation_context import build_context
from app.services.explanation_prompt import build_messages
from frontend.views import alert

logger = logging.getLogger(__name__)

_explanation_executor = ThreadPoolExecutor(
    max_workers=4,
    thread_name_prefix="alert-explanation",
)


def generate_for_alert(alert, ai_service=None):
    """Generate and store a grounded AI explanation for an alert when eligible."""
    # Use the app-configured AI service when the caller did not provide one.
    if ai_service is None:
        ai_service = current_app.extensions.get("ai_service")
    # Leave the alert pending so a later worker can retry when AI is unavailable.
    if ai_service is None:
        logger.warning("AI service is not configured; alert %s remains pending", alert["id"])
        return "pending"

    cooldown = timedelta(
        minutes=current_app.config["ALERT_EXPLANATION_COOLDOWN_MINUTES"]
    )
    previous = alert_repository.find(
        {
            "sensor_id": alert["sensor_id"],
            "type": alert["type"],
            "explanation_status": "complete",
        },
        sort=[("created_at", -1)],
        limit=1,
    )
    # Avoid generating near-duplicate explanations for recent alerts from the same sensor.
    if previous and alert["created_at"] - previous[0]["created_at"] < cooldown:
        alert_repository.update(alert["id"], {"explanation_status": "skipped"})
        return "skipped"

    if previous and alert["created_at"] - previous[0]["created_at"] < cooldown:
        alert_repository.update(alert["id"], {"explanation_status": "skipped"})
        return "skipped"
    
    alert_repository.update(alert["id"], {"explanation_status": "in_progress"})

    context = build_context(alert)
    # Fail explicitly when the alert lacks the sensor, zone, or area data needed for grounding.
    if context is None:
        logger.warning("Alert %s has no sensor/zone/area context", alert["id"])
        alert_repository.update(alert["id"], {"explanation_status": "failed"})
        return "failed"

    deadline = current_app.config.get("REPORT_SUMMARY_DEADLINE_SECONDS", 8)

    try:
        explanation = ai_service.invoke(build_messages(context), timeout=deadline)

    except RuntimeError:
        logger.exception("Failed to generate explanation for alert %s", alert["id"])
        alert_repository.update(alert["id"], {"explanation_status": "failed"})
        return "failed"

    alert_repository.update(
        alert["id"],
        {
            "explanation": explanation,
            "explanation_status": "complete",
        },
    )
    return "complete"
