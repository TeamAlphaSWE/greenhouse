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


New alerts request an explanation immediately using the same bounded
ThreadPoolExecutor pattern as Reports. This scheduled worker remains as a
fallback for timed-out or previously pending alerts.

Successful, skipped, and failed attempts are recorded on the alert. Timed-out
or unconfigured alerts remain pending for a later scheduled attempt.
"""
import logging

from app import create_app
from app.repositories.alerts import alerts as alert_repository
from app.services.alert_explanation import generate_for_alert

logger = logging.getLogger(__name__)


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

        generated = skipped = failed = pending = 0

        for alert in pending_alerts:
            status = generate_for_alert(alert, ai_service)
            if status == "skipped":
                skipped += 1
            elif status == "failed":
                failed += 1
            elif status == "pending":
                pending += 1
            elif status == "complete":
                generated += 1

        logger.info(
            "Explained %d alert(s), skipped %d (cooldown), failed %d, pending %d",
            generated, skipped, failed, pending,
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run(create_app())
