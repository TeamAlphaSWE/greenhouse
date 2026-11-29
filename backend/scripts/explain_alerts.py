"""Generates an AI explanation for each new alert and stores it on the
alert document, so the dashboard can show it alongside the alert.

explanation_context.build_context() retrieves the reading, threshold,
zone/area, and recent trend so the model has something to ground its
answer in - but none of that is stored here. The alert already has the
triggering reading (`value`/`type`), and the frontend already resolves
zone/area/threshold from those plus the zones list (see
frontend/alert_utils.py's describe_alert()); the recent trend has no
other consumer and isn't shown anywhere, so persisting it would just be
one more unit-locked number nobody reads. Only the AI's causal reasoning,
grounded in that context but not restating it, is worth keeping.

Run on a schedule (see deploy/systemd/greenhouse-explain.*), the same way
notify_alerts.py is: alert creation (app/routes/sensor_data.py) never calls
the AI service directly, so a slow or unavailable provider can't delay or
block alert delivery.

An alert is only ever processed once - explanation_status is set to
"complete", "skipped", or "failed" whether or not the attempt worked, so a
persistently failing provider doesn't retry the same backlog forever. The
exception is when the AI service isn't configured at all: pending alerts
are left untouched so they're picked up once it is.
"""
import logging
from datetime import timedelta

from app import create_app
from app.repositories.alerts import alerts as alert_repository
from app.services.explanation_context import build_context
from app.services.explanation_prompt import build_messages

logger = logging.getLogger(__name__)


def _last_explained_at(sensor_id, alert_type):
    previous = alert_repository.find(
        {"sensor_id": sensor_id, "type": alert_type, "explanation_status": "complete"},
        sort=[("created_at", -1)], limit=1,
    )
    return previous[0]["created_at"] if previous else None


def _explain(ai_service, alert):
    context = build_context(alert)
    if context is None:
        logger.warning("Alert %s: sensor/zone/area no longer exists; skipping", alert["id"])
        return None
    try:
        return ai_service.invoke(build_messages(context))
    except RuntimeError:
        logger.exception("Failed to generate explanation for alert %s", alert["id"])
        return None


def run(app):
    with app.app_context():
        pending_alerts = alert_repository.find(
            {"explanation_status": {"$exists": False}}, sort=[("created_at", 1)]
        )
        if not pending_alerts:
            logger.info("No alerts pending an explanation")
            return

        ai_service = app.extensions.get("ai_service")
        if ai_service is None:
            logger.warning("AI service is not configured; skipping alert explanations")
            return

        cooldown = timedelta(minutes=app.config["ALERT_EXPLANATION_COOLDOWN_MINUTES"])
        last_explained_at = {}
        generated = skipped = failed = 0

        for alert in pending_alerts:
            key = (alert["sensor_id"], alert["type"])
            if key not in last_explained_at:
                last_explained_at[key] = _last_explained_at(*key)
            previous = last_explained_at[key]

            if previous is not None and alert["created_at"] - previous < cooldown:
                alert_repository.update(alert["id"], {"explanation_status": "skipped"})
                skipped += 1
                continue

            causes = _explain(ai_service, alert)
            if causes is None:
                alert_repository.update(alert["id"], {"explanation_status": "failed"})
                failed += 1
                continue

            alert_repository.update(alert["id"], {
                "explanation": causes,
                "explanation_status": "complete",
            })
            last_explained_at[key] = alert["created_at"]
            generated += 1

        logger.info(
            "Explained %d alert(s), skipped %d (cooldown), failed %d",
            generated, skipped, failed,
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run(create_app())
